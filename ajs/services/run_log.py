"""Run log: when routine checks last ran (search scans, mailbox checks, liveness checks).

A check is recorded also when nothing new was found, so "nothing new since Monday"
and "not checked since Monday" can be told apart.
"""

from __future__ import annotations

from typing import Any

from sqlmodel import Session, col, select

from ..models import RunLog
from ..timeutil import now_utc
from .common import check_choice, coerce_datetime
from .errors import ServiceError


def _count(value: Any, field: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ServiceError(f"{field} must be a whole number of at least 0")
    return value


def add_run(
    session: Session,
    *,
    kind: str,
    source: str | None = None,
    started_at: Any = None,
    finished_at: Any = None,
    items_seen: int | None = None,
    items_new: int | None = None,
    note: str | None = None,
) -> RunLog:
    check_choice("run_kind", kind, "kind")
    if kind is None:
        raise ServiceError("kind is required")
    finished = coerce_datetime(finished_at, "finished_at") if finished_at else now_utc()
    started = coerce_datetime(started_at, "started_at") if started_at else finished
    if started > finished:
        raise ServiceError("started_at cannot be after finished_at")
    seen, new = _count(items_seen, "items_seen"), _count(items_new, "items_new")
    if seen is not None and new is not None and new > seen:
        raise ServiceError("items_new cannot be greater than items_seen")
    run = RunLog(
        kind=kind,
        source=(source or "").strip() or None,
        started_at=started,
        finished_at=finished,
        items_seen=seen,
        items_new=new,
        note=(note or "").strip() or None,
    )
    session.add(run)
    session.flush()
    return run


def list_runs(session: Session, *, kind: str | None = None, source: str | None = None, limit: int = 50) -> list[RunLog]:
    query = select(RunLog)
    if kind:
        query = query.where(RunLog.kind == kind)
    if source:
        query = query.where(RunLog.source == source)
    return list(session.exec(query.order_by(col(RunLog.finished_at).desc(), col(RunLog.id).desc()).limit(limit)).all())


def last_runs(session: Session) -> dict[str, RunLog]:
    """The latest run of each kind."""
    latest: dict[str, RunLog] = {}
    for run in session.exec(select(RunLog).order_by(col(RunLog.finished_at), col(RunLog.id))).all():
        latest[run.kind] = run
    return latest
