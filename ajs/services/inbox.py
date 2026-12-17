"""Recruitment e-mail register: idempotent by ``message_id``.

Recording a message that belongs to an application updates the application through
:func:`ajs.services.applications.change_status` (the event keeps the message id):

=================  =============================================================
kind               effect on the linked application
=================  =============================================================
rejection          -> rejected (unless already closed)
invitation         -> screening (when not past screening yet)
offer              -> offer (unless already closed)
question           -> responded (when it was only sent or marked as no reply)
acknowledgement    draft -> applied (the confirmation proves it was sent); else a note
security, other    stored only
=================  =============================================================
"""

from __future__ import annotations

import hashlib

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlmodel import Session, col, select

from ..labels import label
from ..models import Application, ApplicationEvent, MailMessage
from ..timeutil import now_utc
from .applications import STAGE_RANK, TERMINAL_STATUSES, add_event, change_status
from .common import check_actor, check_choice, coerce_datetime, get_or_404
from .errors import ServiceError
from .secret_check import refuse_secrets


@dataclass
class RecordResult:
    message: MailMessage
    created: bool
    event: ApplicationEvent | None = None
    status_from: str | None = None
    status_to: str | None = None

    def as_dict(self) -> dict[str, Any]:
        from ..serialize import to_dict

        return {
            "created": self.created,
            "message": to_dict(self.message),
            "event_id": self.event.id if self.event else None,
            "status_change": {"from": self.status_from, "to": self.status_to} if self.status_to else None,
        }


def _target_status(kind: str, current: str) -> str | None:
    if kind == "rejection":
        return None if current in TERMINAL_STATUSES else "rejected"
    if kind == "offer":
        return None if current in TERMINAL_STATUSES or current == "offer" else "offer"
    if kind == "invitation":
        if current in TERMINAL_STATUSES:
            return None
        return "screening" if STAGE_RANK.get(current, 0) < STAGE_RANK["screening"] else None
    if kind == "question":
        return "responded" if current in ("applied", "ghosted") else None
    if kind == "acknowledgement":
        return "applied" if current == "draft" else None
    return None


def _application_for_thread(session: Session, thread_id: str | None) -> Application | None:
    if not thread_id:
        return None
    app = session.exec(select(Application).where(Application.mail_thread_id == thread_id)).first()
    if app is not None:
        return app
    earlier = session.exec(
        select(MailMessage).where(MailMessage.thread_id == thread_id, col(MailMessage.application_id).is_not(None))
    ).first()
    return session.get(Application, earlier.application_id) if earlier else None


def record_message(
    session: Session,
    *,
    message_id: str | None,
    kind: str,
    actor: str = "agent",
    provider: str = "manual",
    thread_id: str | None = None,
    application_id: int | None = None,
    sender: str | None = None,
    subject: str | None = None,
    summary: str | None = None,
    received_at: Any = None,
) -> RecordResult:
    message_id = (message_id or "").strip()
    if not message_id and provider == "manual":
        # A pasted e-mail has no provider id: derive a stable one from its content, so pasting
        # the same message twice is still recognised as a duplicate.
        basis = "|".join(str(v or "") for v in (application_id, kind, sender, subject, summary, received_at))
        message_id = "manual-" + hashlib.sha256(basis.encode("utf-8")).hexdigest()[:16]
    if not message_id:
        raise ServiceError("inbox: message_id is required for e-mails from a mail provider")
    check_choice("mail_kind", kind, "kind")
    check_choice("mail_provider", provider, "provider")
    check_actor(actor)
    if kind is None:
        raise ServiceError("inbox: kind is required")
    refuse_secrets("inbox", {"subject": subject, "summary": summary})
    existing = session.exec(select(MailMessage).where(MailMessage.message_id == message_id)).first()
    if existing is not None:
        return RecordResult(existing, False)

    app = get_or_404(session, Application, application_id, "Application") if application_id is not None else _application_for_thread(session, thread_id)
    received: datetime | None = coerce_datetime(received_at, "received_at") if received_at else None
    message = MailMessage(
        provider=provider,
        thread_id=thread_id,
        message_id=message_id,
        received_at=received,
        sender=sender,
        subject=subject,
        kind=kind,
        application_id=app.id if app else None,
        summary=summary,
    )
    session.add(message)
    session.flush()
    result = RecordResult(message, True)
    if app is None:
        return result
    if thread_id and not app.mail_thread_id:
        app.mail_thread_id = thread_id
        session.add(app)
    text = f"{label('mail_kind', kind)}: {subject or summary or 'e-mail'}"
    target = _target_status(kind, app.status)
    if target is not None:
        result.status_from = app.status
        result.status_to = target
        result.event = change_status(
            session, app, target, actor=actor, summary=text, at=received or now_utc(), message_id=message_id
        )
    elif kind in ("rejection", "invitation", "offer", "question"):
        result.event = add_event(session, app, type="email_in", summary=text, actor=actor, at=received, message_id=message_id)
    elif kind == "acknowledgement":
        result.event = add_event(session, app, type="note", summary=text, actor=actor, at=received, message_id=message_id)
    session.flush()
    return result


def list_messages(
    session: Session, *, since: Any = None, kind: str | None = None, application_id: int | None = None, limit: int = 200
) -> list[MailMessage]:
    check_choice("mail_kind", kind, "kind")
    stmt = select(MailMessage)
    if since:
        stmt = stmt.where(MailMessage.recorded_at >= coerce_datetime(since, "since"))
    if kind:
        stmt = stmt.where(MailMessage.kind == kind)
    if application_id is not None:
        stmt = stmt.where(MailMessage.application_id == application_id)
    return list(session.exec(stmt.order_by(col(MailMessage.recorded_at).desc(), col(MailMessage.id).desc()).limit(limit)).all())


def seen_message_ids(session: Session, *, since: Any = None) -> dict[str, Any]:
    """Message and thread ids already recorded, so the agent can skip them when reading mail."""
    stmt = select(MailMessage.message_id, MailMessage.thread_id, MailMessage.received_at)
    if since:
        stmt = stmt.where(MailMessage.recorded_at >= coerce_datetime(since, "since"))
    rows = session.exec(stmt).all()
    received = [r[2] for r in rows if r[2] is not None]
    return {
        "message_ids": sorted(r[0] for r in rows),
        "thread_ids": sorted({r[1] for r in rows if r[1]}),
        "count": len(rows),
        "latest_received_at": max(received) if received else None,
    }
