"""Turn database objects into JSON-ready dictionaries (datetimes in local time, with offset)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlmodel import SQLModel

from .models import Company, Offer
from .timeutil import to_local


def _value(value: Any) -> Any:
    if isinstance(value, datetime):
        return to_local(value)
    return value


def to_dict(obj: SQLModel | None) -> dict[str, Any] | None:
    if obj is None:
        return None
    data = {key: _value(value) for key, value in obj.model_dump().items()}
    if isinstance(obj, (Company, Offer)):
        data["tags"] = sorted(tag.name for tag in obj.tags)
    return data


def to_dicts(objs: list[Any]) -> list[dict[str, Any]]:
    return [to_dict(o) for o in objs]  # type: ignore[misc]


def json_default(value: Any) -> Any:
    """``json.dumps(default=...)`` helper for CLI output."""
    if isinstance(value, datetime):
        return to_local(value).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, SQLModel):
        return to_dict(value)
    if isinstance(value, (set, frozenset, tuple)):
        return list(value)
    return str(value)
