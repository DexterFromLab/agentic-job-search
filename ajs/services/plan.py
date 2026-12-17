"""Application plan: a shortlist that respects the candidate's policies.

The plan is a proposal only. It is stored as a JSON file and as a pending decision
for the user; nothing is applied for until the user answers.

Fit is judged by the evaluator (an LLM reading the whole posting against the profile,
including ``exclusions``); the plan does not second-guess it with text matching. It
takes the latest evaluation of each offer and keeps offers that:

* have a grade at least ``policies.min_grade_to_apply`` (never X) and no hard blockers,
  or that the user explicitly marked as an exception (``offers.user_exception``);
* are still open: not archived, rejected, expired or a repost of another offer;
* have no application yet;
* fit the per-company (or corporate group) limit and the reapply cooldown.

Exclusions in the plan's output:

* an open offer whose latest evaluation is X because of an exclusion (a hard blocker
  that names it) is listed in ``skipped`` with that blocker;
* ``needs_reevaluation`` lists open offers whose latest evaluation was made with other
  exclusions than the profile has now (or before exclusions were recorded). Their grades
  may be out of date: re-evaluate them (``ajs eval export --stale``) and build the plan
  again. Planned items carry the same flag.

Pay: ``below_minimum`` compares the monthly maximum with ``compensation.minimum_monthly``
only in the profile currency and with a stated or inferred period; otherwise
``salary_note`` says why it cannot be compared.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from sqlmodel import Session, col, select

from ..models import Application, Offer
from ..timeutil import now_local
from .aggregates import company_name
from .applications import active_applications_for_company, check_company_process, check_reapply_cooldown, limit_company
from .companies import company_key, stopped_company
from .decisions import add_decision
from .errors import PolicyBlocked
from .evaluations import GRADES, exclusions_fingerprint, is_stale, latest_by_offer
from .profile import company_limit, min_grade
from .salary import compare_with_minimum
from .text import fold

PLAN_GRADES = ("A", "B", "C")
PLANNABLE_TRIAGE = ("new", "shortlisted")


def build_plan(
    session: Session,
    *,
    profile: dict[str, Any],
    grades: tuple[str, ...] | list[str] | None = None,
    max_items: int | None = None,
    out_dir: Path | None = None,
    create_decision: bool = True,
) -> dict[str, Any]:
    if grades is None:  # default: every grade at least as good as policies.min_grade_to_apply
        floor = min_grade(profile)
        grades = PLAN_GRADES[: PLAN_GRADES.index(floor) + 1]
    grades = tuple(g for g in grades if g in GRADES and g != "X") or PLAN_GRADES
    limit = company_limit(profile)
    exclusions = [e for e in profile.get("exclusions") or [] if isinstance(e, str) and e.strip()]
    fingerprint = exclusions_fingerprint(exclusions)
    current = latest_by_offer(session)
    with_application: dict[int, str] = {}
    for app in session.exec(select(Application).order_by(col(Application.id))).all():
        with_application[app.offer_id] = app.status
    exceptions = {o.id: o for o in session.exec(select(Offer).where(col(Offer.user_exception).is_not(None))).all()}

    candidates = []
    skipped: list[dict[str, Any]] = []
    stale: list[dict[str, Any]] = []

    def skip(offer: Offer, reason: str) -> None:
        skipped.append({"offer_id": offer.id, "title": offer.title, "reason": reason})

    def still_open(offer: Offer) -> bool:
        return (
            offer.triage_status in PLANNABLE_TRIAGE
            and not offer.duplicate_of_id
            and offer.live_status != "expired"
            and offer.id not in with_application
        )

    for offer_id in list(current) + [i for i in exceptions if i not in current]:
        evaluation = current.get(offer_id)
        offer = exceptions.get(offer_id) or session.get(Offer, offer_id)
        if offer is None:
            continue
        exception = offer.user_exception
        if evaluation is not None and still_open(offer) and is_stale(evaluation, fingerprint):
            stale.append(
                {
                    "offer_id": offer.id,
                    "title": offer.title,
                    "grade": evaluation.grade,
                    "evaluated_at": evaluation.created_at,
                    "reason": "evaluated before exclusions were recorded"
                    if evaluation.exclusions_sha256 is None
                    else "evaluated with other exclusions than your profile has now",
                }
            )
        if not exception:
            if evaluation is None or evaluation.grade not in grades:
                if evaluation is not None and evaluation.grade == "X" and still_open(offer):
                    named = _exclusion_blockers(evaluation.hard_blockers, exclusions)
                    if named:
                        skip(offer, "your exclusion: " + "; ".join(named))
                continue
        if offer.triage_status not in PLANNABLE_TRIAGE:
            skip(offer, f"offer is {offer.triage_status}")
            continue
        if offer.duplicate_of_id:
            skip(offer, f"repost of offer {offer.duplicate_of_id}")
            continue
        if offer.live_status == "expired":
            skip(offer, "posting is closed")
            continue
        if offer_id in with_application:
            status = with_application[offer_id]
            skip(offer, "you withdrew from it before" if status == "withdrawn" else f"already has an application ({status})")
            continue
        if not exception and evaluation is not None and evaluation.hard_blockers:
            skip(offer, "hard blocker: " + "; ".join(evaluation.hard_blockers))
            continue
        stopped = stopped_company(session, offer)
        if stopped is not None:
            skip(offer, f"you stopped applying to {stopped.name}: {stopped.stop_reason}")
            continue
        try:
            check_reapply_cooldown(session, offer, profile)
        except PolicyBlocked:
            skip(offer, "you applied for the same role at this company recently (policies.reapply_cooldown_days)")
            continue
        try:
            check_company_process(session, offer, profile)
        except PolicyBlocked as exc:
            skip(offer, exc.message.split(" Nothing was created.")[0])
            continue
        candidates.append((evaluation, offer))

    order = {g: i for i, g in enumerate(GRADES)}

    def rank(row: tuple[Any, Offer]) -> tuple:
        evaluation, offer = row
        grade_rank = order[evaluation.grade] if evaluation is not None else len(GRADES)
        return (grade_rank, -((evaluation.score if evaluation else None) or 0), -(offer.salary_monthly_max or 0), offer.id)

    candidates.sort(key=rank)

    stale_ids = {row["offer_id"] for row in stale}
    planned: Counter[Any] = Counter()
    active_cache: dict[Any, int] = {}
    items: list[dict[str, Any]] = []
    for evaluation, offer in candidates:
        if max_items is not None and len(items) >= max_items:
            skip(offer, "beyond the requested plan size")
            continue
        company = limit_company(session, offer)
        if company is not None and limit is not None:
            # The limit counts the whole corporate group when one is set.
            key: Any = ("group", company_key(company.group_name)) if company.group_name else company.id
            if key not in active_cache:
                active_cache[key] = len(active_applications_for_company(session, company.id))  # type: ignore[arg-type]
            if active_cache[key] + planned[key] >= limit:
                who = f"group {company.group_name}" if company.group_name else company.name
                skip(offer, f"company limit ({limit}) reached for {who}")
                continue
            planned[key] += 1
        pay = compare_with_minimum(offer, profile)
        items.append(
            {
                "offer_id": offer.id,
                "title": offer.title,
                "company": company_name(session, offer.company_id) or company_name(session, offer.agency_id),
                "grade": evaluation.grade if evaluation else None,
                "score": evaluation.score if evaluation else None,
                "cv_track": evaluation.cv_track if evaluation else None,
                "reasons": evaluation.reasons if evaluation else None,
                "user_exception": offer.user_exception,
                "below_minimum": pay["below_minimum"],
                "salary_period": pay["salary_period"],
                "salary_note": pay["salary_note"],
                "salary_monthly_max": offer.salary_monthly_max,
                "salary_monthly_currency": offer.salary_monthly_currency,
                "needs_reevaluation": offer.id in stale_ids,
                "url": offer.url,
            }
        )

    stamp = now_local()
    plan: dict[str, Any] = {
        "created_at": stamp.isoformat(),
        "grades": list(grades),
        "company_limit": limit,
        "items": items,
        "skipped": skipped,
        "needs_reevaluation": stale,
        "decision_id": None,
        "file": None,
    }
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"plan-{stamp:%Y%m%d-%H%M%S}.json"
        plan["file"] = str(path)
        path.write_text(json.dumps(plan, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    if create_decision and items:
        lines = [
            f"- #{i['offer_id']} {i['title']}"
            + (f" — {i['company']}" if i["company"] else "")
            + (f" (grade {i['grade']})" if i["grade"] else "")
            + (f" [your exception: {i['user_exception']}]" if i["user_exception"] else "")
            + (" [pays less than your minimum: check the salary basis]" if i["below_minimum"] else "")
            + (f" [{i['salary_note']}]" if i["salary_note"] else "")
            + (" [graded before your latest exclusions: re-check]" if i["needs_reevaluation"] else "")
            for i in items
        ]
        if stale:
            lines.append(
                f"\n{len(stale)} open offer(s) were graded with other exclusions than your profile has now; "
                "their grades may be out of date."
            )
        decision = add_decision(
            session,
            question=f"Shall I prepare applications for these {len(items)} offers?",
            context="\n".join(lines) + (f"\n\nPlan file: {plan['file']}" if plan["file"] else ""),
            options=["Yes, prepare all of them", "Change the list first", "Not now"],
            recommendation="Change the list first" if len(items) > 15 else "Yes, prepare all of them",
            rationale=f"Ordered by grade and score; at most {limit} active applications per company." if limit else "Ordered by grade and score.",
            entity_type="plan",
        )
        plan["decision_id"] = decision.id
        if plan["file"]:
            Path(plan["file"]).write_text(json.dumps(plan, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    return plan


def _exclusion_blockers(blockers: list[str], exclusions: list[str]) -> list[str]:
    """The hard blockers that come from a profile exclusion (they name it, or start with "exclusion")."""
    keys = [fold(e) for e in exclusions if fold(e)]
    named = []
    for blocker in blockers or []:
        text = fold(blocker)
        if text.startswith("exclusion") or any(key in text for key in keys):
            named.append(blocker)
    return named
