"""Follow-ups that are due, computed from the history (never stored as copies).

An open application is due for a follow-up when nothing happened for
``policies.followup_after_days`` days: no e-mail, call, note, status change or
interview. Applications with an interview still ahead are skipped. When an
application has had no reply at all for ``policies.ghosted_after_days`` days it is
also marked ``likely_ghosted`` (a suggestion; the status changes only when someone
records it).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlmodel import Session, col, select

from ..models import Application, ApplicationEvent, Company, Interview, Offer
from ..timeutil import now_utc, to_aware
from .applications import OPEN_STATUSES, RESPONSE_STATUSES
from .profile import policies


def followups_due(
    session: Session, profile: dict[str, Any] | None = None, *, now: datetime | None = None, include_upcoming_days: int = 0
) -> list[dict[str, Any]]:
    """Due follow-ups (and, with ``include_upcoming_days``, the ones due within that many days)."""
    rules = policies(profile or {})
    after = timedelta(days=int(rules.get("followup_after_days") or 10))
    ghost_after = timedelta(days=int(rules.get("ghosted_after_days") or 30))
    now = now or now_utc()
    horizon = now + timedelta(days=include_upcoming_days)
    apps = session.exec(select(Application).where(col(Application.status).in_(OPEN_STATUSES))).all()
    if not apps:
        return []
    ids = [a.id for a in apps]
    events: dict[int, list[ApplicationEvent]] = defaultdict(list)
    for event in session.exec(select(ApplicationEvent).where(col(ApplicationEvent.application_id).in_(ids))).all():
        events[event.application_id].append(event)
    interviews: dict[int, list[Interview]] = defaultdict(list)
    for interview in session.exec(select(Interview).where(col(Interview.application_id).in_(ids))).all():
        interviews[interview.application_id].append(interview)

    items = []
    for app in apps:
        ahead = [i for i in interviews[app.id] if to_aware(i.scheduled_at) >= now - timedelta(hours=2)]
        if ahead:
            continue
        # Preparing a draft is not contact with the employer, so it does not reset the clock.
        moments = [to_aware(e.at) for e in events[app.id] if not (e.type == "status_change" and e.to_status == "draft")]
        moments += [to_aware(i.scheduled_at) for i in interviews[app.id]]
        if app.applied_at:
            moments.append(to_aware(app.applied_at))
        if not moments:
            continue
        last = max(moments)
        due = last + after
        if due > horizon:
            continue
        responded = any(e.to_status in RESPONSE_STATUSES or e.type == "email_in" for e in events[app.id]) or bool(interviews[app.id])
        applied_at = to_aware(app.applied_at) if app.applied_at else None
        offer = session.get(Offer, app.offer_id)
        company = session.get(Company, (offer.company_id or offer.agency_id)) if offer and (offer.company_id or offer.agency_id) else None
        items.append(
            {
                "application_id": app.id,
                "offer_id": app.offer_id,
                "title": offer.title if offer else None,
                "company": company.name if company else None,
                "status": app.status,
                "last_activity_at": last,
                "due_at": due,
                "overdue": due <= now,
                "days_quiet": (now - last).days,
                "likely_ghosted": not responded and applied_at is not None and now - applied_at >= ghost_after,
            }
        )
    items.sort(key=lambda item: item["due_at"])
    return items
