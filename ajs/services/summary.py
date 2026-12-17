"""Compact state summary (used by `ajs status` when the session brief module is absent)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func
from sqlmodel import Session, col, select

from ..models import Application, Company, Decision, Interview, LocalRule, Offer
from ..timeutil import now_utc
from .evaluations import latest_by_offer
from .followups import followups_due
from .session_notes import latest_note


def state_summary(session: Session, profile: dict[str, Any] | None = None) -> dict[str, Any]:
    by_status = dict(session.exec(select(Application.status, func.count()).group_by(Application.status)).all())
    by_triage = dict(session.exec(select(Offer.triage_status, func.count()).group_by(Offer.triage_status)).all())
    pending = session.exec(
        select(Decision).where(Decision.status == "pending").order_by(col(Decision.created_at), col(Decision.id))
    ).all()
    now = now_utc()
    upcoming_interviews = session.exec(
        select(func.count()).select_from(Interview).where(Interview.scheduled_at >= now)
    ).one()
    note = latest_note(session)
    grades: dict[str, int] = {}
    for evaluation in latest_by_offer(session).values():
        grades[evaluation.grade] = grades.get(evaluation.grade, 0) + 1
    due = [f for f in followups_due(session, profile) if f["overdue"]]
    return {
        "companies": session.exec(select(func.count()).select_from(Company)).one(),
        "offers": sum(by_triage.values()),
        "offers_by_triage": by_triage,
        "evaluations_by_grade": grades,
        "applications_by_status": by_status,
        "pending_decisions": [{"id": d.id, "question": d.question} for d in pending[:5]],
        "pending_decisions_count": len(pending),
        "followups_due": len(due),
        "upcoming_interviews": upcoming_interviews,
        "active_rules": session.exec(select(func.count()).select_from(LocalRule).where(LocalRule.status == "active")).one(),
        "last_session_note": {"summary": note.summary, "next_steps": note.next_steps} if note else None,
    }
