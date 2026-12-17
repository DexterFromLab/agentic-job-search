"""Application plan: a shortlist that respects the candidate's policies.

The plan is a proposal only. It is stored as a JSON file and as a pending decision
for the user; nothing is applied for until the user answers.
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
from .applications import active_applications_for_company, limit_company
from .companies import normalize_text
from .decisions import add_decision
from .evaluations import GRADES, latest_by_offer
from .profile import company_limit, min_grade

PLAN_GRADES = ("A", "B", "C")
PLANNABLE_TRIAGE = ("new", "shortlisted")


def _offer_text(offer: Offer) -> str:
    return normalize_text(" ".join(filter(None, [offer.title, offer.description, offer.requirements, offer.responsibilities])))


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
    exclusions = [(e, normalize_text(e)) for e in profile.get("exclusions") or [] if isinstance(e, str) and e.strip()]
    minimum = (profile.get("compensation") or {}).get("minimum_monthly")
    current = latest_by_offer(session)
    with_application: dict[int, str] = {}
    for app in session.exec(select(Application).order_by(col(Application.id))).all():
        with_application[app.offer_id] = app.status

    candidates = []
    skipped: list[dict[str, Any]] = []

    def skip(offer: Offer, reason: str) -> None:
        skipped.append({"offer_id": offer.id, "title": offer.title, "reason": reason})

    for offer_id, evaluation in current.items():
        offer = session.get(Offer, offer_id)
        if offer is None or evaluation.grade not in grades:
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
        if evaluation.hard_blockers:
            skip(offer, "hard blocker: " + "; ".join(evaluation.hard_blockers))
            continue
        text = _offer_text(offer)
        hit = next((raw for raw, norm in exclusions if norm and norm in text), None)
        if hit:
            skip(offer, f"mentions your exclusion '{hit}'")
            continue
        if minimum is not None and offer.salary_monthly_max is not None and offer.salary_monthly_max < float(minimum):
            skip(offer, "pays less than your minimum")
            continue
        candidates.append((evaluation, offer))

    order = {g: i for i, g in enumerate(GRADES)}
    candidates.sort(key=lambda r: (order[r[0].grade], -(r[0].score or 0), -(r[1].salary_monthly_max or 0), r[1].id))

    planned: Counter[int] = Counter()
    active_cache: dict[int, int] = {}
    items: list[dict[str, Any]] = []
    for evaluation, offer in candidates:
        company = limit_company(session, offer)
        if company is not None and limit is not None:
            if company.id not in active_cache:
                active_cache[company.id] = len(active_applications_for_company(session, company.id))  # type: ignore[arg-type]
            if active_cache[company.id] + planned[company.id] >= limit:  # type: ignore[index]
                skip(offer, f"company limit ({limit}) reached for {company.name}")
                continue
            planned[company.id] += 1  # type: ignore[index]
        if max_items is not None and len(items) >= max_items:
            skip(offer, "beyond the requested plan size")
            continue
        items.append(
            {
                "offer_id": offer.id,
                "title": offer.title,
                "company": company_name(session, offer.company_id) or company_name(session, offer.agency_id),
                "grade": evaluation.grade,
                "score": evaluation.score,
                "cv_track": evaluation.cv_track,
                "reasons": evaluation.reasons,
                "salary_monthly_max": offer.salary_monthly_max,
                "salary_monthly_currency": offer.salary_monthly_currency,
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
        "decision_id": None,
        "file": None,
    }
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / f"plan-{stamp:%Y%m%d-%H%M%S}.json"
        plan["file"] = str(path)
        path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    if create_decision and items:
        lines = [
            f"- #{i['offer_id']} {i['title']}" + (f" — {i['company']}" if i["company"] else "") + f" (grade {i['grade']})"
            for i in items
        ]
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
            Path(plan["file"]).write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
    return plan
