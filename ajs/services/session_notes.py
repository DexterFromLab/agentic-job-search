"""Session notes: what happened in a working session and what comes next."""

from __future__ import annotations

from sqlmodel import Session, col, select

from ..models import SessionNote
from .errors import ServiceError
from .secret_check import refuse_secrets


def add_note(session: Session, *, summary: str, next_steps: str | None = None, open_items: list[str] | None = None) -> SessionNote:
    if not summary or not summary.strip():
        raise ServiceError("session note: summary is required")
    refuse_secrets("session note", {"summary": summary, "next_steps": next_steps, "open_items": list(open_items or [])})
    note = SessionNote(summary=summary.strip(), next_steps=next_steps, open_items=list(open_items or []))
    session.add(note)
    session.flush()
    return note


def latest_note(session: Session) -> SessionNote | None:
    return session.exec(select(SessionNote).order_by(col(SessionNote.created_at).desc(), col(SessionNote.id).desc())).first()


def list_notes(session: Session, limit: int = 20) -> list[SessionNote]:
    return list(
        session.exec(select(SessionNote).order_by(col(SessionNote.created_at).desc(), col(SessionNote.id).desc()).limit(limit)).all()
    )
