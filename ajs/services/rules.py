"""Local rules: preferences, policies and lessons learned in this search.

Rules are never deleted. A correction supersedes a rule (the new rule points to the
old one through ``supersedes_id``); a rule that no longer applies is retired with a
reason. The full history stays readable.
"""

from __future__ import annotations

from typing import Any

from sqlmodel import Session, col, select

from ..models import LocalRule
from ..timeutil import now_utc
from .common import check_choice, coerce_datetime, get_or_404, touch
from .errors import Conflict, ServiceError
from .secret_check import refuse_secrets


def _text(value: str | None, field: str) -> str:
    if not value or not value.strip():
        raise ServiceError(f"rule: {field} is required")
    return value.strip()


def add_rule(
    session: Session, *, kind: str, text: str, reason: str | None = None, origin: str = "other", review_at: Any = None
) -> LocalRule:
    check_choice("rule_kind", kind, "kind")
    check_choice("rule_origin", origin, "origin")
    if kind is None:
        raise ServiceError("rule: kind is required (preference, policy or lesson)")
    refuse_secrets("rule", {"text": text, "reason": reason})
    rule = LocalRule(
        kind=kind,
        text=_text(text, "text"),
        reason=reason,
        origin=origin or "other",
        review_at=coerce_datetime(review_at, "review_at") if review_at else None,
    )
    session.add(rule)
    session.flush()
    return rule


def supersede_rule(
    session: Session,
    rule_id: int,
    *,
    text: str,
    reason: str,
    origin: str = "user_correction",
    kind: str | None = None,
    review_at: Any = None,
) -> LocalRule:
    old = get_or_404(session, LocalRule, rule_id, "Rule")
    if old.status != "active":
        raise Conflict(f"Rule {rule_id} is {old.status}; only active rules can be superseded")
    check_choice("rule_origin", origin, "origin")
    check_choice("rule_kind", kind, "kind")
    refuse_secrets("rule", {"text": text, "reason": reason})
    new = LocalRule(
        kind=kind or old.kind,
        text=_text(text, "text"),
        reason=_text(reason, "reason"),
        origin=origin,
        supersedes_id=old.id,
        review_at=coerce_datetime(review_at, "review_at") if review_at else None,
    )
    old.status = "superseded"
    touch(old)
    session.add(old)
    session.add(new)
    session.flush()
    return new


def retire_rule(session: Session, rule_id: int, *, reason: str) -> LocalRule:
    rule = get_or_404(session, LocalRule, rule_id, "Rule")
    if rule.status != "active":
        raise Conflict(f"Rule {rule_id} is already {rule.status}")
    reason = _text(reason, "reason")
    refuse_secrets("rule", {"reason": reason})
    rule.status = "retired"
    rule.reason = f"{rule.reason}\nRetired: {reason}" if rule.reason else f"Retired: {reason}"
    touch(rule)
    session.add(rule)
    session.flush()
    return rule


def list_rules(session: Session, *, status: str | None = "active", kind: str | None = None) -> list[LocalRule]:
    check_choice("rule_status", status, "status")
    check_choice("rule_kind", kind, "kind")
    stmt = select(LocalRule)
    if status:
        stmt = stmt.where(LocalRule.status == status)
    if kind:
        stmt = stmt.where(LocalRule.kind == kind)
    return list(session.exec(stmt.order_by(col(LocalRule.id))).all())


def rule_history(session: Session, rule_id: int) -> list[LocalRule]:
    """The rule and every rule it replaced, newest first."""
    chain = []
    rule = get_or_404(session, LocalRule, rule_id, "Rule")
    seen: set[int] = set()
    while rule is not None and rule.id not in seen:
        chain.append(rule)
        seen.add(rule.id)  # type: ignore[arg-type]
        rule = session.get(LocalRule, rule.supersedes_id) if rule.supersedes_id else None
    return chain


def rules_due_for_review(session: Session, *, now: Any = None) -> list[LocalRule]:
    """Active rules whose ``review_at`` has passed."""
    now = now or now_utc()
    return list(
        session.exec(
            select(LocalRule)
            .where(LocalRule.status == "active", col(LocalRule.review_at).is_not(None), LocalRule.review_at <= now)  # type: ignore[operator]
            .order_by(col(LocalRule.review_at))
        ).all()
    )
