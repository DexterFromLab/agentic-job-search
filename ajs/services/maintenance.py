"""Database maintenance: read-only SQL queries and backups."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

from ..config import DataPaths
from ..db import readonly_connection
from ..timeutil import now_local
from .errors import ServiceError


def query_readonly(db_file: Path, sql: str, params: list[Any] | None = None, *, limit: int = 1000) -> dict[str, Any]:
    """Run SQL on a read-only connection. Any write attempt fails inside SQLite."""
    if not db_file.is_file():
        raise ServiceError(f"Database {db_file} does not exist (run `ajs init`)")
    with readonly_connection(db_file) as conn:
        try:
            cursor = conn.execute(sql, params or [])
        except sqlite3.Error as exc:
            raise ServiceError(f"Query failed: {exc}") from exc
        columns = [d[0] for d in cursor.description] if cursor.description else []
        rows = cursor.fetchmany(limit + 1)
    truncated = len(rows) > limit
    return {
        "columns": columns,
        "rows": [list(r) for r in rows[:limit]],
        "row_count": min(len(rows), limit),
        "truncated": truncated,
    }


def backup_database(paths: DataPaths, *, label: str | None = None) -> Path:
    """Consistent copy of the database (SQLite backup API) into the backups folder."""
    if not paths.db_file.is_file():
        raise ServiceError(f"Database {paths.db_file} does not exist (run `ajs init`)")
    paths.backups_dir.mkdir(parents=True, exist_ok=True)
    suffix = ""
    if label:
        clean = re.sub(r"[^A-Za-z0-9._-]+", "-", label).strip("-.")[:40]
        suffix = f"-{clean}" if clean else ""
    target = paths.backups_dir / f"ajs-{now_local():%Y%m%d-%H%M%S}{suffix}.db"
    counter = 1
    while target.exists():
        target = target.with_name(f"{target.stem}-{counter}.db")
        counter += 1
    source = sqlite3.connect(paths.db_file.resolve().as_uri() + "?mode=ro", uri=True)
    dest = sqlite3.connect(target)
    try:
        source.backup(dest)
    finally:
        dest.close()
        source.close()
    return target
