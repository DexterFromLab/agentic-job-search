"""Decisions: questions waiting for the user, and the answers with where they were given."""

from __future__ import annotations

from typing import Any

from sqlmodel import Session, col, select

from ..models import Decision
from ..timeutil import now_utc
from .common import check_choice, get_or_404
from .errors import Conflict, ServiceError
from .secret_check import refuse_secrets


def add_decision(
    session: Session,
    *,
    question: str,
    context: str | None = None,
    options: list[str] | None = None,
    recommendation: str | None = None,
    rationale: str | None = None,
    entity_type: str | None = None,
    entity_id: int | None = None,
) -> Decision:
    if not question or not question.strip():
        raise ServiceError("decision: question is required")
    if options is not None and (not isinstance(options, list) or any(not isinstance(o, str) for o in options)):
        raise ServiceError("decision: options must be a list of texts")
    refuse_secrets(
        "decision",
        {"question": question, "context": context, "options": list(options or []), "recommendation": recommendation,
         "rationale": rationale},
    )
    decision = Decision(
        question=question.strip(),
        context=context,
        options=[o.strip() for o in options or [] if o.strip()],
        recommendation=recommendation,
        rationale=rationale,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    session.add(decision)
    session.flush()
    return decision


def resolve_decision(session: Session, decision_id: int, *, answer: str, via: str) -> Decision:
    """Record the user's answer. ``via`` is where the user gave it: chat or dashboard."""
    check_choice("answered_via", via, "answered_via")
    if via is None:
        raise ServiceError("answered_via is required (chat or dashboard)")
    decision = get_or_404(session, Decision, decision_id, "Decision")
    if decision.status != "pending":
        raise Conflict(f"Decision {decision_id} is already {decision.status}")
    if not answer or not answer.strip():
        raise ServiceError("decision: answer is required")
    refuse_secrets("decision", {"answer": answer})
    decision.status = "answered"
    decision.answer = answer.strip()
    decision.answered_at = now_utc()
    decision.answered_via = via
    session.add(decision)
    session.flush()
    return decision


def cancel_decision(session: Session, decision_id: int, *, reason: str | None = None) -> Decision:
    decision = get_or_404(session, Decision, decision_id, "Decision")
    if decision.status != "pending":
        raise Conflict(f"Decision {decision_id} is already {decision.status}")
    refuse_secrets("decision", {"reason": reason})
    decision.status = "cancelled"
    decision.answer = reason
    decision.answered_at = now_utc()
    session.add(decision)
    session.flush()
    return decision


def list_decisions(session: Session, *, status: str | None = "pending", limit: int = 200) -> list[Decision]:
    check_choice("decision_status", status, "status")
    stmt = select(Decision)
    if status:
        stmt = stmt.where(Decision.status == status)
    order = col(Decision.created_at) if status == "pending" else col(Decision.created_at).desc()
    return list(session.exec(stmt.order_by(order, col(Decision.id)).limit(limit)).all())


def decision_payload(decision: Decision) -> dict[str, Any]:
    from ..serialize import to_dict

    return to_dict(decision) or {}
