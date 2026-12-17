"""Upcoming dates: interviews, application deadlines, planned actions and due follow-ups."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlmodel import Session, col, select

from ..labels import label
from ..models import Application, Company, Interview, Offer
from ..timeutil import now_local, to_aware, to_local
from .applications import TERMINAL_STATUSES
from .followups import followups_due


def _offer_line(session: Session, offer: Offer | None) -> str:
    if offer is None:
        return "—"
    company = session.get(Company, offer.company_id) if offer.company_id else None
    return f"{offer.title} · {company.name}" if company else offer.title


def deadline_end(deadline: datetime) -> datetime:
    """When a deadline really ends. A date-only deadline is stored as local midnight at the
    start of that day; the posting means the whole day, so it ends at the end of the day."""
    local = to_local(deadline)
    if (local.hour, local.minute, local.second, local.microsecond) == (0, 0, 0, 0):
        return local + timedelta(days=1) - timedelta(seconds=1)
    return local


def upcoming(
    session: Session, days: int = 14, now: datetime | None = None, profile: dict[str, Any] | None = None
) -> dict[str, Any]:
    now = now or now_local()
    horizon = now + timedelta(days=days)
    items: list[dict[str, Any]] = []

    interviews = session.exec(
        select(Interview).where(
            Interview.scheduled_at >= now - timedelta(hours=2),
            Interview.scheduled_at <= horizon,
        )
    ).all()
    for interview in interviews:
        app = session.get(Application, interview.application_id)
        offer = session.get(Offer, app.offer_id) if app else None
        items.append(
            {
                "type": "interview",
                "at": interview.scheduled_at,
                "title": f"Interview: {label('interview_kind', interview.kind)}",
                "subtitle": _offer_line(session, offer),
                "application_id": app.id if app else None,
                "offer_id": offer.id if offer else None,
                "interview_id": interview.id,
                "link": f"/applications/{app.id}" if app else None,
                "overdue": False,
            }
        )

    start_of_today = to_local(now).replace(hour=0, minute=0, second=0, microsecond=0)
    offers = session.exec(
        select(Offer).where(
            col(Offer.deadline_at).is_not(None),
            Offer.deadline_at >= start_of_today,  # type: ignore[operator]
            Offer.deadline_at <= horizon,  # type: ignore[operator]
            col(Offer.triage_status).not_in(["skipped", "archived"]),
        )
    ).all()
    for offer in offers:
        if deadline_end(offer.deadline_at) < to_aware(now):  # type: ignore[arg-type]
            continue  # a deadline with a time of day that has passed today
        items.append(
            {
                "type": "deadline",
                "at": offer.deadline_at,
                "title": "Application deadline",
                "subtitle": _offer_line(session, offer),
                "application_id": None,
                "offer_id": offer.id,
                "interview_id": None,
                "link": f"/offers/{offer.id}",
                "overdue": False,
            }
        )

    apps = session.exec(
        select(Application).where(
            col(Application.next_action_at).is_not(None),
            Application.next_action_at <= horizon,  # type: ignore[operator]
            col(Application.status).not_in(sorted(TERMINAL_STATUSES)),
        )
    ).all()
    for app in apps:
        offer = session.get(Offer, app.offer_id)
        items.append(
            {
                "type": "next_action",
                "at": app.next_action_at,
                "title": app.next_action or "Planned action",
                "subtitle": _offer_line(session, offer),
                "application_id": app.id,
                "offer_id": app.offer_id,
                "interview_id": None,
                "link": f"/applications/{app.id}",
                "overdue": to_aware(app.next_action_at) < now,  # type: ignore[arg-type]
            }
        )

    for due in followups_due(session, profile, now=now, include_upcoming_days=days):
        items.append(
            {
                "type": "follow_up",
                "at": due["due_at"],
                "title": "Follow up" + (" (probably no reply coming)" if due["likely_ghosted"] else ""),
                "subtitle": " · ".join(x for x in (due["title"], due["company"]) if x),
                "application_id": due["application_id"],
                "offer_id": due["offer_id"],
                "interview_id": None,
                "link": f"/applications/{due['application_id']}",
                "overdue": due["overdue"],
            }
        )

    items.sort(key=lambda item: to_aware(item["at"]))
    return {
        "now": now,
        "days": days,
        "items": items,
        "overdue_count": sum(1 for item in items if item["overdue"]),
    }
