"""Interviews. Duration and format are never guessed: unknown stays empty."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlmodel import Session, col, select

from ..labels import label
from ..models import Application, Interview, Recruiter
from ..timeutil import now_utc, to_local
from .applications import add_event
from .common import check_actor, check_choice, coerce_datetime, get_or_404, reject_unknown, touch
from .errors import ServiceError

INTERVIEW_FIELDS = {
    "application_id", "scheduled_at", "duration_min", "kind", "format", "interviewers", "recruiter_id",
    "meeting_link", "calendar_event_id", "impressions", "outcome",
}


def _clean(session: Session, data: dict[str, Any], *, creating: bool) -> dict[str, Any]:
    reject_unknown(data, INTERVIEW_FIELDS, "interview")
    cleaned = dict(data)
    if creating:
        get_or_404(session, Application, cleaned.get("application_id"), "Application")
        if not cleaned.get("scheduled_at"):
            raise ServiceError("interview: scheduled_at is required")
    elif "application_id" in cleaned:
        raise ServiceError("interview: application_id cannot be changed")
    if "scheduled_at" in cleaned:
        cleaned["scheduled_at"] = coerce_datetime(cleaned["scheduled_at"], "scheduled_at")
        if cleaned["scheduled_at"] is None:
            raise ServiceError("interview: scheduled_at cannot be empty")
    if "kind" in cleaned:
        check_choice("interview_kind", cleaned["kind"], "kind")
        if cleaned["kind"] is None:
            cleaned["kind"] = "other"
    check_choice("interview_format", cleaned.get("format"), "format")
    duration = cleaned.get("duration_min")
    if duration is not None and (not isinstance(duration, int) or isinstance(duration, bool) or duration <= 0):
        raise ServiceError("interview: duration_min must be a positive whole number of minutes")
    if cleaned.get("recruiter_id") is not None:
        get_or_404(session, Recruiter, cleaned["recruiter_id"], "Recruiter")
    return cleaned


def add_interview(session: Session, data: dict[str, Any], *, actor: str) -> Interview:
    check_actor(actor)
    cleaned = _clean(session, data, creating=True)
    interview = Interview(**cleaned)
    session.add(interview)
    session.flush()
    app = session.get(Application, interview.application_id)
    add_event(
        session,
        app,  # type: ignore[arg-type]
        type="interview",
        summary=f"Interview scheduled ({label('interview_kind', interview.kind)}) for {to_local(interview.scheduled_at):%Y-%m-%d %H:%M}",
        actor=actor,
        recruiter_id=interview.recruiter_id,
        calendar_event_id=interview.calendar_event_id,
    )
    return interview


def update_interview(session: Session, interview: Interview, data: dict[str, Any]) -> Interview:
    cleaned = _clean(session, data, creating=False)
    for key, value in cleaned.items():
        setattr(interview, key, value)
    touch(interview)
    session.add(interview)
    session.flush()
    return interview


def list_interviews(session: Session, *, upcoming_days: int | None = None, application_id: int | None = None) -> list[Interview]:
    stmt = select(Interview)
    if upcoming_days is not None:
        now = now_utc()
        stmt = stmt.where(Interview.scheduled_at >= now - timedelta(hours=2), Interview.scheduled_at <= now + timedelta(days=upcoming_days))
    if application_id is not None:
        stmt = stmt.where(Interview.application_id == application_id)
    return list(session.exec(stmt.order_by(col(Interview.scheduled_at))).all())
