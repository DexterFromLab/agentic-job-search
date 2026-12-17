"""Simple records: research notes, flags, recruiters, tags (validation for create/update)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func
from sqlmodel import Session, SQLModel, select

from ..models import Company, Flag, Offer, Recruiter, ResearchNote, Tag
from .common import check_choice, coerce_datetime, get_or_404, touch
from .errors import Conflict, ServiceError
from .secret_check import refuse_secrets


def _owner(session: Session, data: dict[str, Any], what: str, *, creating: bool) -> None:
    if creating and not data.get("offer_id") and not data.get("company_id"):
        raise ServiceError(f"{what} must belong to an offer (offer_id) or a company (company_id)")
    if data.get("offer_id") is not None:
        get_or_404(session, Offer, data["offer_id"], "Offer")
    if data.get("company_id") is not None:
        get_or_404(session, Company, data["company_id"], "Company")


def _apply(session: Session, obj: SQLModel, data: dict[str, Any]) -> SQLModel:
    for key, value in data.items():
        setattr(obj, key, value)
    touch(obj)
    session.add(obj)
    session.flush()
    return obj


def save_note(session: Session, data: dict[str, Any], obj: ResearchNote | None = None) -> ResearchNote:
    data = dict(data)
    _owner(session, data, "A research note", creating=obj is None)
    check_choice("note_kind", data.get("kind"), "kind")
    check_choice("reliability", data.get("reliability"), "reliability")
    if (obj is None or "content" in data) and not (data.get("content") or "").strip():
        raise ServiceError("A research note needs content")
    refuse_secrets("research note", {k: data.get(k) for k in ("title", "content", "source_url", "source_name")})
    if "collected_at" in data:
        data["collected_at"] = coerce_datetime(data["collected_at"], "collected_at")
    return _apply(session, obj or ResearchNote(content=data["content"]), data)  # type: ignore[return-value]


def save_flag(session: Session, data: dict[str, Any], obj: Flag | None = None) -> Flag:
    data = dict(data)
    _owner(session, data, "A flag", creating=obj is None)
    if obj is None or "kind" in data:
        check_choice("flag_kind", data.get("kind"), "kind")
        if data.get("kind") is None:
            raise ServiceError("A flag needs a kind (green or red)")
    if obj is None or "text" in data:
        text = (data.get("text") or "").strip()
        if not text:
            raise ServiceError("A flag needs text")
        data["text"] = text
    return _apply(session, obj or Flag(kind=data["kind"], text=data["text"]), data)  # type: ignore[return-value]


def save_recruiter(session: Session, data: dict[str, Any], obj: Recruiter | None = None) -> Recruiter:
    data = dict(data)
    if obj is None or "name" in data:
        name = (data.get("name") or "").strip()
        if not name:
            raise ServiceError("A recruiter needs a name")
        data["name"] = name
    if data.get("company_id") is not None:
        get_or_404(session, Company, data["company_id"], "Company")
    if "first_contact_at" in data:
        data["first_contact_at"] = coerce_datetime(data["first_contact_at"], "first_contact_at")
    return _apply(session, obj or Recruiter(name=data["name"]), data)  # type: ignore[return-value]


def save_tag(session: Session, data: dict[str, Any], obj: Tag | None = None) -> Tag:
    data = dict(data)
    if obj is None or "name" in data:
        name = (data.get("name") or "").strip()
        if not name:
            raise ServiceError("A tag needs a name")
        data["name"] = name
        clash = session.exec(select(Tag).where(func.pylower(Tag.name) == name.lower())).first()
        if clash is not None and (obj is None or clash.id != obj.id):
            raise Conflict(f"Tag '{name}' already exists (id {clash.id})")
    check_choice("tag_kind", data.get("kind"), "kind")
    return _apply(session, obj or Tag(name=data["name"]), data)  # type: ignore[return-value]
