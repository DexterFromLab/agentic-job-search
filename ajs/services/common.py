"""Small validation and persistence helpers shared by the services."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime
from typing import Any

from sqlalchemy import func
from sqlmodel import Session, SQLModel, select

from ..labels import LABELS
from ..models import Company, Offer, Tag
from ..timeutil import is_valid_timezone, now_utc, parse_datetime
from .errors import NotFound, ServiceError

ACTORS = tuple(LABELS["actor"])
CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


def check_choice(kind: str, value: Any, field: str | None = None) -> Any:
    """Accept ``None`` or one of the allowed values of vocabulary ``kind``."""
    if value is None:
        return None
    if value not in LABELS[kind]:
        allowed = ", ".join(LABELS[kind])
        raise ServiceError(f"{field or kind}: '{value}' is not allowed (use one of: {allowed})")
    return value


def check_actor(actor: str) -> str:
    return check_choice("actor", actor, "actor")


def check_timezone(value: Any, field: str = "timezone") -> Any:
    if value and not is_valid_timezone(value):
        raise ServiceError(f"{field}: unknown time zone '{value}' (use an IANA name such as Europe/Berlin)")
    return value


def normalize_currency(value: Any, field: str = "currency") -> str | None:
    if value is None or value == "":
        return None
    code = str(value).strip().upper()
    if not CURRENCY_RE.match(code):
        raise ServiceError(f"{field}: '{value}' must be a 3-letter ISO 4217 code (e.g. EUR, USD)")
    return code


def coerce_datetime(value: Any, field: str) -> datetime | None:
    try:
        return parse_datetime(value)
    except (TypeError, ValueError) as exc:
        raise ServiceError(f"{field}: '{value}' is not an ISO date or datetime") from exc


def reject_unknown(data: dict[str, Any], allowed: Iterable[str], what: str) -> None:
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        raise ServiceError(f"{what}: unknown field(s): {', '.join(unknown)}")


def text_columns(model: type[SQLModel]) -> set[str]:
    """Names of the model's plain text columns (strings; not dates, numbers, booleans or JSON)."""
    from sqlalchemy import types as sa_types

    names = set()
    for column in model.__table__.columns:  # type: ignore[attr-defined]
        col_type = column.type
        base = col_type.impl_instance if isinstance(col_type, sa_types.TypeDecorator) else col_type
        if isinstance(base, sa_types.String) and not isinstance(base, sa_types.Enum):
            names.add(column.name)
    return names


def clean_text_fields(data: dict[str, Any], model: type[SQLModel], what: str) -> None:
    """Text columns take text: a number becomes its text form, a true/false value is refused.

    (YAML-style coercion once stored ``country: NO`` as ``0``.)
    """
    for key in text_columns(model) & set(data):
        value = data[key]
        if isinstance(value, bool):
            raise ServiceError(f"{what}: {key} must be text, not true/false (quote the value)")
        if isinstance(value, (int, float)):
            data[key] = str(value)


def get_or_404(session: Session, model: type[SQLModel], item_id: Any, what: str) -> Any:
    obj = session.get(model, item_id) if item_id is not None else None
    if obj is None:
        raise NotFound(f"{what} {item_id} does not exist")
    return obj


def touch(obj: Any) -> None:
    if hasattr(obj, "updated_at"):
        obj.updated_at = now_utc()


def set_tags(session: Session, obj: Company | Offer, names: Iterable[str]) -> None:
    """Replace the tags of a company or offer (case-insensitive reuse of existing tags)."""
    seen: set[str] = set()
    tags: list[Tag] = []
    for raw in names:
        name = str(raw).strip()
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        tag = session.exec(select(Tag).where(func.pylower(Tag.name) == name.lower())).first()
        if tag is None:
            tag = Tag(name=name)
            session.add(tag)
            session.flush()
        tags.append(tag)
    obj.tags = tags


def add_tag(session: Session, obj: Company | Offer, name: str, kind: str = "other") -> None:
    tag = session.exec(select(Tag).where(func.pylower(Tag.name) == name.lower())).first()
    if tag is None:
        tag = Tag(name=name, kind=kind)
        session.add(tag)
        session.flush()
    if all(t.id != tag.id for t in obj.tags):
        obj.tags.append(tag)
