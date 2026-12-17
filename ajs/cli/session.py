"""`ajs session brief|note|notes`: session continuity."""

from __future__ import annotations

import argparse
from typing import Any

from ._common import add_parser, emit, group, session_scope, table


def register(subparsers: Any) -> None:
    actions = group(subparsers, "session", "session brief and end-of-session notes")
    brief = add_parser(actions, "brief", help="what matters at the start of a session")
    brief.set_defaults(func=run_brief)
    note = add_parser(actions, "note", help="record what was done and what comes next")
    note.add_argument("--summary", required=True, help="what was done in this session")
    note.add_argument("--next", dest="next_steps", help="what the next session should start with")
    note.add_argument("--open", action="append", default=[], dest="open_items", metavar="ITEM", help="open item, e.g. a question for the user (repeatable)")
    note.set_defaults(func=run_note)
    notes = add_parser(actions, "notes", help="recent session notes")
    notes.add_argument("--limit", type=int, default=10)
    notes.set_defaults(func=run_notes)


def run_brief(args: argparse.Namespace) -> int:
    from .status import run as status_run

    args.brief = True
    return status_run(args)


def run_note(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.session_notes import add_note

    with session_scope() as session:
        row = to_dict(add_note(session, summary=args.summary, next_steps=args.next_steps, open_items=args.open_items))
    emit(args, row, "Session note saved.")
    return 0


def run_notes(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.session_notes import list_notes

    with session_scope(commit=False) as session:
        rows = [to_dict(n) for n in list_notes(session, args.limit)]
    emit(args, rows, lambda: table([[r["created_at"], r["summary"], r["next_steps"]] for r in rows], ["when", "summary", "next"]) or "No session notes yet.")  # type: ignore[index]
    return 0
