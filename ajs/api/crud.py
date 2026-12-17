"""Generic CRUD: one entity spec produces the list/create/read/update/delete endpoints.

GET    /api/<path>            list (filters = column names, plus q, tag, order, limit, offset)
POST   /api/<path>            create (through the entity's service function)
GET    /api/<path>/{id}       read
PATCH  /api/<path>/{id}       partial update (through the entity's service function)
DELETE /api/<path>/{id}       delete (only where allowed)

DELETE is off by default. It is allowed only for records whose removal destroys no
history (tags, flags, research notes, recruiters); offers are archived and applications
withdrawn instead, because deleting them would cascade away their history, packages,
approvals and submissions.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy import types as sa_types
from sqlmodel import Session, SQLModel, select

from ..models import Company, CompanyTag, OfferTag, Tag
from ..schemas import build_schemas
from ..serialize import to_dict
from ..services.profile import load_profile
from ..timeutil import to_aware
from .deps import SessionDep

RESERVED_PARAMS = {"limit", "offset", "q", "tag", "order"}
API_ACTORS = ("agent", "user", "automation", "system")


@dataclass
class ApiContext:
    request: Request
    actor: str

    @property
    def profile(self) -> dict[str, Any]:
        return load_profile(getattr(self.request.app.state, "paths", None))


# create(session, data, ctx) -> (obj, extra_response_fields) ; update(session, obj, data, ctx) -> None
CreateFn = Callable[[Session, dict[str, Any], ApiContext], tuple[Any, dict[str, Any]]]
UpdateFn = Callable[[Session, Any, dict[str, Any], ApiContext], None]


@dataclass
class EntitySpec:
    model: type[SQLModel]
    path: str
    name: str
    title: str
    overrides: dict[str, Any] = field(default_factory=dict)
    read_only: tuple[str, ...] = ()
    tagged: bool = False
    search_fields: tuple[str, ...] = ()
    default_order: tuple[str, ...] = ("-id",)
    create: CreateFn | None = None
    update: UpdateFn | None = None
    allow_delete: bool = False  # see the module docstring: only records without history
    extra_create: dict[str, tuple[Any, Any]] = field(default_factory=dict)
    extra_read: dict[str, tuple[Any, Any]] = field(default_factory=dict)


def api_context(request: Request) -> ApiContext:
    actor = request.headers.get("X-AJS-Actor", "agent").strip().lower()
    if actor not in API_ACTORS:
        raise HTTPException(422, f"X-AJS-Actor must be one of: {', '.join(API_ACTORS)}")
    return ApiContext(request=request, actor=actor)


def payload_data(payload: BaseModel) -> dict[str, Any]:
    """Only the fields actually sent (nested models fully dumped)."""
    dumped = payload.model_dump()
    return {key: dumped[key] for key in payload.model_fields_set}


def _coerce(column: Any, raw: str) -> Any:
    col_type = column.type
    base = col_type.impl_instance if isinstance(col_type, sa_types.TypeDecorator) else col_type
    if isinstance(base, sa_types.JSON):
        raise HTTPException(400, f"Cannot filter by {column.name}")
    try:
        if isinstance(base, sa_types.DateTime):
            return to_aware(datetime.fromisoformat(raw))
        if isinstance(base, sa_types.Boolean):
            return raw.lower() in ("1", "true", "yes")
        if isinstance(base, sa_types.Integer):
            return int(raw)
        if isinstance(base, (sa_types.Float, sa_types.Numeric)):
            return float(raw)
        return raw
    except ValueError as exc:
        raise HTTPException(400, f"Bad filter value for {column.name}: {raw}") from exc


def build_router(spec: EntitySpec) -> APIRouter:
    create_schema, update_schema, read_schema = build_schemas(
        spec.model,
        spec.name,
        overrides=spec.overrides,
        read_only=spec.read_only,
        extra_create=spec.extra_create,
        extra_read=spec.extra_read,
    )
    table = spec.model.__table__  # type: ignore[attr-defined]
    columns = {c.name: c for c in table.columns}
    not_null = {c.name for c in table.columns if not c.nullable and not c.primary_key}
    router = APIRouter(prefix=f"/api/{spec.path}", tags=[spec.title])

    def get_or_404(session: Session, item_id: int) -> Any:
        obj = session.get(spec.model, item_id)
        if obj is None:
            raise HTTPException(404, f"{spec.name} {item_id} does not exist")
        return obj

    @router.get(
        "",
        response_model=list[read_schema],  # type: ignore[valid-type]
        summary=f"List: {spec.title}",
        description="Filters: any column (`?status=applied`, repeated = OR, `null` = empty). "
        "`q` = text search, `tag` = tag name, `order` = column (minus = descending).",
    )
    def list_items(
        request: Request,
        session: SessionDep,
        limit: int = Query(200, ge=1, le=2000),
        offset: int = Query(0, ge=0),
        q: str | None = None,
        tag: str | None = None,
        order: str | None = None,
    ) -> list[dict[str, Any]]:
        stmt = select(spec.model)
        filters: dict[str, list[str]] = {}
        for key, value in request.query_params.multi_items():
            if key in RESERVED_PARAMS:
                continue
            if key not in columns:
                raise HTTPException(400, f"Unknown filter '{key}'. Available: {', '.join(sorted(columns))}")
            filters.setdefault(key, []).append(value)
        for key, values in filters.items():
            column = columns[key]
            conditions = [column.is_(None) if v.lower() == "null" else column == _coerce(column, v) for v in values]
            stmt = stmt.where(or_(*conditions))
        if q:
            if not spec.search_fields:
                raise HTTPException(400, "This list does not support q")
            needle = q.strip().lower()
            stmt = stmt.where(or_(*[func.pylower(columns[f]).contains(needle) for f in spec.search_fields]))
        if tag:
            if not spec.tagged:
                raise HTTPException(400, "This list does not support tags")
            link, fk = (CompanyTag, CompanyTag.company_id) if spec.model is Company else (OfferTag, OfferTag.offer_id)
            stmt = (
                stmt.join(link, fk == spec.model.id)  # type: ignore[attr-defined]
                .join(Tag, Tag.id == link.tag_id)
                .where(func.pylower(Tag.name) == tag.strip().lower())
            )
        order_keys = [o.strip() for o in order.split(",")] if order else list(spec.default_order)
        for key in order_keys:
            name = key.lstrip("-")
            if name not in columns:
                raise HTTPException(400, f"Cannot sort by '{name}'")
            stmt = stmt.order_by(columns[name].desc() if key.startswith("-") else columns[name])
        rows = session.exec(stmt.offset(offset).limit(limit)).all()
        return [to_dict(row) for row in rows]  # type: ignore[misc]

    if spec.create is not None:
        create_fn = spec.create

        @router.post("", response_model=read_schema, status_code=201, summary=f"Add: {spec.title}")
        def create_item(payload: create_schema, request: Request, response: Response, session: SessionDep) -> dict[str, Any]:  # type: ignore[valid-type]
            ctx = api_context(request)
            obj, extra = create_fn(session, payload_data(payload), ctx)
            session.commit()
            session.refresh(obj)
            if extra.get("duplicate"):
                response.status_code = 200
            return {**(to_dict(obj) or {}), **extra}

    @router.get("/{item_id}", response_model=read_schema, summary=f"Get: {spec.title}")
    def get_item(item_id: int, session: SessionDep) -> dict[str, Any]:
        return to_dict(get_or_404(session, item_id))  # type: ignore[return-value]

    if spec.update is not None:
        update_fn = spec.update

        @router.patch("/{item_id}", response_model=read_schema, summary=f"Change: {spec.title}")
        def update_item(item_id: int, payload: update_schema, request: Request, session: SessionDep) -> dict[str, Any]:  # type: ignore[valid-type]
            ctx = api_context(request)
            obj = get_or_404(session, item_id)
            data = payload_data(payload)
            for key, value in data.items():
                if value is None and key in not_null:
                    raise HTTPException(422, f"Field '{key}' cannot be empty")
            update_fn(session, obj, data, ctx)
            session.commit()
            session.refresh(obj)
            return to_dict(obj)  # type: ignore[return-value]

    if spec.allow_delete:

        @router.delete("/{item_id}", status_code=204, summary=f"Delete: {spec.title}")
        def delete_item(item_id: int, session: SessionDep) -> Response:
            obj = get_or_404(session, item_id)
            session.delete(obj)
            session.commit()
            return Response(status_code=204)

    return router

