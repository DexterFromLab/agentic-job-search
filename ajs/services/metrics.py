"""Search metrics: funnel, replies, ghosting, breakdowns, weekly volume."""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from sqlmodel import Session, select

from ..labels import LABELS, label
from ..models import Application, ApplicationEvent, Company, CvVersion, Interview, Offer
from ..timeutil import now_local, to_aware, to_local
from .applications import FUNNEL_STAGES, RESPONSE_STATUSES, STAGE_RANK
from .evaluations import latest_by_offer
from .profile import policies

WEEKS = 12


def application_facts(
    app: Application,
    events: list[ApplicationEvent],
    interviews: list[Interview],
    now: datetime,
    ghost_after_days: int,
) -> dict[str, Any]:
    reached = {app.status} | {e.to_status for e in events if e.to_status}
    applied_at = to_aware(app.applied_at) if app.applied_at else None
    # A draft was never sent, even if applied_at survived a move back to draft (unconfirmed submission).
    sent = applied_at is not None and app.status != "draft"
    response_times = [to_aware(e.at) for e in events if e.to_status in RESPONSE_STATUSES or e.type == "email_in"]
    if interviews:
        response_times.append(min(to_aware(i.created_at) for i in interviews))
    responded = sent and (bool(reached & RESPONSE_STATUSES) or bool(response_times))
    first_response_at = min(response_times) if response_times else None
    days_to_first_response = None
    if responded and first_response_at is not None and applied_at is not None and first_response_at >= applied_at:
        days_to_first_response = (first_response_at - applied_at).total_seconds() / 86400
    stage = max((STAGE_RANK.get(s, 0) for s in reached), default=0)
    if sent:
        stage = max(stage, STAGE_RANK["applied"])
    if responded:
        stage = max(stage, STAGE_RANK["responded"])
    if sent and interviews:
        # An interview means the application got at least to screening, even when the status
        # was never moved (the same rule as `ajs report`, so both funnels agree).
        stage = max(stage, STAGE_RANK["screening"])
    implicit_ghost = (
        sent
        and not responded
        and app.status not in ("withdrawn", "ghosted")
        and applied_at is not None
        and applied_at <= now - timedelta(days=ghost_after_days)
    )
    return {
        "sent": sent,
        "responded": responded,
        "first_response_at": first_response_at,
        "days_to_first_response": days_to_first_response,
        "stage": stage,
        "implicit_ghost": implicit_ghost,
        "ghosted": app.status == "ghosted" or implicit_ghost,
        "offer_received": bool(reached & {"offer", "accepted"}),
    }


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def _week_start(value: datetime | date) -> date:
    day = to_local(value).date() if isinstance(value, datetime) else value
    return day - timedelta(days=day.weekday())


def load_facts(
    session: Session, now: datetime | None = None, profile: dict[str, Any] | None = None
) -> tuple[list[Application], dict[int, dict[str, Any]]]:
    now = now or now_local()
    ghost_after = int(policies(profile or {}).get("ghosted_after_days") or 30)
    apps = list(session.exec(select(Application)).all())
    events: dict[int, list[ApplicationEvent]] = defaultdict(list)
    for event in session.exec(select(ApplicationEvent)).all():
        events[event.application_id].append(event)
    interviews: dict[int, list[Interview]] = defaultdict(list)
    for interview in session.exec(select(Interview)).all():
        interviews[interview.application_id].append(interview)
    facts = {a.id: application_facts(a, events[a.id], interviews[a.id], now, ghost_after) for a in apps}  # type: ignore[index]
    return apps, facts  # type: ignore[return-value]


def compute_metrics(session: Session, now: datetime | None = None, profile: dict[str, Any] | None = None) -> dict[str, Any]:
    now = now or now_local()
    ghost_after = int(policies(profile or {}).get("ghosted_after_days") or 30)
    apps, facts = load_facts(session, now, profile)
    offers = {o.id: o for o in session.exec(select(Offer)).all()}
    cvs = {c.id: c for c in session.exec(select(CvVersion)).all()}
    interviews_total = len(session.exec(select(Interview)).all())
    companies_total = len(session.exec(select(Company)).all())
    current = latest_by_offer(session)

    sent = [a for a in apps if facts[a.id]["sent"]]  # type: ignore[index]
    responded = [a for a in sent if facts[a.id]["responded"]]  # type: ignore[index]
    response_days = [
        facts[a.id]["days_to_first_response"] for a in responded if facts[a.id]["days_to_first_response"] is not None  # type: ignore[index]
    ]

    by_status = {status: 0 for status in LABELS["status"]}
    for app in apps:
        by_status[app.status] = by_status.get(app.status, 0) + 1

    offers_by_triage = {status: 0 for status in LABELS["triage_status"]}
    for offer in offers.values():
        offers_by_triage[offer.triage_status] = offers_by_triage.get(offer.triage_status, 0) + 1

    evaluations_by_grade = {grade: 0 for grade in LABELS["grade"]}
    for evaluation in current.values():
        evaluations_by_grade[evaluation.grade] = evaluations_by_grade.get(evaluation.grade, 0) + 1

    funnel = [
        {
            "stage": key,
            "label": stage_label,
            "count": sum(1 for a in sent if facts[a.id]["stage"] >= STAGE_RANK[key]),  # type: ignore[index]
        }
        for key, stage_label in FUNNEL_STAGES
    ]

    def breakdown(key_fn: Callable[[Application], str | None], kind: str | None) -> list[dict[str, Any]]:
        groups: dict[str | None, dict[str, int]] = defaultdict(lambda: {"sent": 0, "responded": 0})
        for app in sent:
            group = groups[key_fn(app)]
            group["sent"] += 1
            group["responded"] += int(facts[app.id]["responded"])  # type: ignore[index]
        rows = []
        for key, group in sorted(groups.items(), key=lambda kv: (-kv[1]["sent"], str(kv[0]))):
            rows.append(
                {
                    "key": key,
                    "label": "not given" if key is None else (label(kind, key) if kind else key),
                    "sent": group["sent"],
                    "responded": group["responded"],
                    "response_rate": _rate(group["responded"], group["sent"]),
                }
            )
        return rows

    def offer_attr(attr: str) -> Callable[[Application], str | None]:
        return lambda app: getattr(offers[app.offer_id], attr) if app.offer_id in offers else None

    def grade_of(app: Application) -> str | None:
        evaluation = current.get(app.offer_id)
        return evaluation.grade if evaluation else None

    current_week = _week_start(now)
    weeks = [current_week - timedelta(weeks=i) for i in range(WEEKS - 1, -1, -1)]
    per_week_counter: Counter[date] = Counter(_week_start(a.applied_at) for a in sent if a.applied_at is not None)
    per_week = [
        {
            "week": f"{w.isocalendar().year}-W{w.isocalendar().week:02d}",
            "start": w.isoformat(),
            "count": per_week_counter.get(w, 0),
        }
        for w in weeks
    ]

    return {
        "generated_at": now,
        "companies_total": companies_total,
        "offers_total": len(offers),
        "offers_by_triage": offers_by_triage,
        "offers_evaluated": len(current),
        "evaluations_by_grade": evaluations_by_grade,
        "applications_total": len(apps),
        "by_status": by_status,
        "sent": len(sent),
        "responded": len(responded),
        "response_rate": _rate(len(responded), len(sent)),
        "interviews": interviews_total,
        "applications_with_interview": sum(1 for a in sent if facts[a.id]["stage"] >= STAGE_RANK["screening"]),  # type: ignore[index]
        "offers_received": sum(1 for a in apps if facts[a.id]["offer_received"]),  # type: ignore[index]
        "ghosted": sum(1 for a in apps if facts[a.id]["ghosted"]),  # type: ignore[index]
        "ghosted_implicit": sum(1 for a in apps if facts[a.id]["implicit_ghost"]),  # type: ignore[index]
        "ghost_after_days": ghost_after,
        "median_days_to_first_response": round(statistics.median(response_days), 1) if response_days else None,
        "funnel": funnel,
        "breakdowns": {
            "source": breakdown(offer_attr("source"), "source"),
            "channel": breakdown(lambda a: a.channel, "channel"),
            "cv_version": breakdown(lambda a: cvs[a.cv_version_id].label if a.cv_version_id in cvs else None, None),
            "category": breakdown(offer_attr("category"), None),
            "grade": breakdown(grade_of, "grade"),
        },
        "applications_per_week": per_week,
    }
