"""API input/output schemas.

CRUD schemas (Create / Update / Read) are generated from the table models, with
vocabulary fields narrowed to ``Literal`` values from :mod:`ajs.labels`. Unknown
fields are rejected (422): a typo in a field name never passes silently.
"""

from __future__ import annotations

import types
from datetime import datetime
from typing import Any, Literal, Optional, Union, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field, create_model
from pydantic_core import PydanticUndefined
from sqlmodel import SQLModel

from .labels import LABELS


def lit(kind: str) -> Any:
    """``Literal`` of the allowed values of vocabulary ``kind``."""
    return Literal[tuple(LABELS[kind].keys())]  # type: ignore[valid-type]


def _allows_none(annotation: Any) -> bool:
    return get_origin(annotation) in (Union, types.UnionType) and type(None) in get_args(annotation)


def build_schemas(
    model: type[SQLModel],
    name: str,
    *,
    overrides: dict[str, Any] | None = None,
    read_only: tuple[str, ...] = (),
    extra_create: dict[str, tuple[Any, Any]] | None = None,
    extra_read: dict[str, tuple[Any, Any]] | None = None,
) -> tuple[type[BaseModel], type[BaseModel], type[BaseModel]]:
    overrides = overrides or {}
    excluded = {"id", "created_at", "updated_at", *read_only}
    create_fields: dict[str, Any] = {}
    update_fields: dict[str, Any] = {}
    read_fields: dict[str, Any] = {}

    for field_name, info in model.model_fields.items():
        read_fields[field_name] = (Optional[info.annotation], None)
        if field_name in excluded:
            continue
        annotation = info.annotation
        if field_name in overrides:
            annotation = overrides[field_name]
            if _allows_none(info.annotation):
                annotation = Optional[annotation]
        if info.default_factory is not None:
            create_fields[field_name] = (annotation, Field(default_factory=info.default_factory))
        elif info.default is PydanticUndefined:
            create_fields[field_name] = (annotation, ...)
        else:
            create_fields[field_name] = (annotation, info.default)
        update_fields[field_name] = (Optional[annotation], None)

    for field_name, (annotation, default) in (extra_create or {}).items():
        create_fields[field_name] = (annotation, default)
        update_fields[field_name] = (Optional[annotation], None)
    for field_name, (annotation, default) in (extra_read or {}).items():
        read_fields[field_name] = (annotation, default)

    strict = ConfigDict(extra="forbid")
    create = create_model(f"{name}Create", __config__=strict, **create_fields)
    update = create_model(f"{name}Update", __config__=strict, **update_fields)
    read = create_model(f"{name}Read", **read_fields)
    return create, update, read


# ------------------------------------------------------------------- special


class StatusChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    to_status: lit("status")  # type: ignore[valid-type]
    summary: Optional[str] = None
    at: Optional[datetime] = None
    recruiter_id: Optional[int] = None
    message_id: Optional[str] = None
    calendar_event_id: Optional[str] = None


class MailRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message_id: str
    kind: lit("mail_kind")  # type: ignore[valid-type]
    provider: lit("mail_provider") = "manual"  # type: ignore[valid-type]
    thread_id: Optional[str] = None
    application_id: Optional[int] = None
    sender: Optional[str] = None
    subject: Optional[str] = None
    summary: Optional[str] = None
    received_at: Optional[datetime] = None
