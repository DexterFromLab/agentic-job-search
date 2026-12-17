"""`ajs log add|list`: when routine checks last ran (also when nothing new was found)."""

from __future__ import annotations

import argparse
from typing import Any

from ._common import add_parser, emit, group, session_scope, table

KIND_HELP = "search_scan, mail_check, liveness_check or other"


def register(subparsers: Any) -> None:
    actions = group(subparsers, "log", "run log: record and list routine checks (search scans, mail checks)")
    add = add_parser(actions, "add", help="record a finished check, also when nothing new was found")
    add.add_argument("--kind", required=True, help=KIND_HELP)
    add.add_argument("--source", required=True, help="what was checked, e.g. a job board, 'gmail', 'careers pages'")
    add.add_argument("--seen", type=int, dest="items_seen", help="items looked at")
    add.add_argument("--new", type=int, dest="items_new", help="items that were new")
    add.add_argument("--note", help="anything worth knowing next time (blocked source, errors)")
    add.add_argument("--started-at", help="ISO date/time (default: same as finished)")
    add.add_argument("--finished-at", help="ISO date/time (default: now)")
    add.set_defaults(func=run_add)

    lst = add_parser(actions, "list", help="recent checks, newest first")
    lst.add_argument("--kind", help=KIND_HELP)
    lst.add_argument("--source")
    lst.add_argument("--limit", type=int, default=50)
    lst.set_defaults(func=run_list)


def record(args: argparse.Namespace, **fields: Any) -> int:
    from ..serialize import to_dict
    from ..services.run_log import add_run

    with session_scope() as session:
        row = to_dict(add_run(session, **fields))
    counts = ", ".join(f"{label} {row[key]}" for key, label in (("items_seen", "seen"), ("items_new", "new")) if row[key] is not None)  # type: ignore[index]
    emit(args, row, f"Recorded {row['kind']} of {row['source'] or 'unknown source'}" + (f" ({counts})" if counts else "") + ".")  # type: ignore[index]
    return 0


def run_add(args: argparse.Namespace) -> int:
    return record(
        args,
        kind=args.kind,
        source=args.source,
        items_seen=args.items_seen,
        items_new=args.items_new,
        note=args.note,
        started_at=args.started_at,
        finished_at=args.finished_at,
    )


def run_list(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.run_log import list_runs

    with session_scope(commit=False) as session:
        rows = [to_dict(r) for r in list_runs(session, kind=args.kind, source=args.source, limit=args.limit)]
    emit(args, rows, lambda: table(
        [[r["id"], r["kind"], r["source"], r["finished_at"], r["items_seen"], r["items_new"], r["note"]] for r in rows],  # type: ignore[index]
        ["id", "kind", "source", "finished", "seen", "new", "note"],
    ) or "No checks recorded yet.")
    return 0
