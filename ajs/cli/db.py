"""`ajs db query|backup|migrate`. Queries run on a read-only connection."""

from __future__ import annotations

import argparse
from typing import Any

from ._common import add_parser, emit, get_paths, group, require_initialized, table


def register(subparsers: Any) -> None:
    actions = group(subparsers, "db", "database: read-only SQL, backups, schema migration")
    query = add_parser(actions, "query", help="run read-only SQL (writes are refused by SQLite)")
    query.add_argument("sql")
    query.add_argument("--param", action="append", default=[], help="value for a ? placeholder (repeatable)")
    query.add_argument("--limit", type=int, default=1000, help="at most this many rows (default 1000)")
    query.set_defaults(func=run_query)
    backup = add_parser(actions, "backup", help="copy the database into <data home>/backups")
    backup.add_argument("--label", help="short label added to the file name")
    backup.set_defaults(func=run_backup)
    add_parser(actions, "migrate", help="upgrade the database schema (backup first when needed)").set_defaults(func=run_migrate)


def run_query(args: argparse.Namespace) -> int:
    from ..services.maintenance import query_readonly

    paths = get_paths()
    require_initialized(paths)
    result = query_readonly(paths.db_file, args.sql, args.param, limit=args.limit)
    emit(args, result, lambda: (table(result["rows"], result["columns"]) or "(no rows)")
         + ("\n(truncated, use --limit)" if result["truncated"] else ""))
    return 0


def run_backup(args: argparse.Namespace) -> int:
    from ..services.maintenance import backup_database

    paths = get_paths()
    require_initialized(paths)
    target = backup_database(paths, label=args.label)
    emit(args, {"ok": True, "backup": str(target)}, f"Backup written: {target}")
    return 0


def run_migrate(args: argparse.Namespace) -> int:
    from ..config import db_url
    from ..db import current_revision, head_revision, run_migrations
    from ..services.maintenance import backup_database

    paths = get_paths()
    paths.state_dir.mkdir(parents=True, exist_ok=True)
    before = current_revision(paths.db_file)
    head = head_revision()
    backup = None
    if paths.db_file.is_file() and before is not None and before != head:
        backup = str(backup_database(paths, label=f"before-{head}"))
    run_migrations(db_url(paths))
    after = current_revision(paths.db_file)
    data = {"ok": True, "before": before, "after": after, "backup": backup}
    emit(args, data, f"Database schema: {before or 'new'} -> {after}" + (f" (backup: {backup})" if backup else "") if before != after else f"Database schema is up to date ({after}).")
    return 0
