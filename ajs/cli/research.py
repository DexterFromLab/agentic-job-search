"""`ajs research add|list`: research notes about employers (public sources only)."""

from __future__ import annotations

import argparse
from typing import Any

from ._common import add_parser, emit, fail, group, read_json_input, session_scope, table


def register(subparsers: Any) -> None:
    actions = group(subparsers, "research", "research notes about employers: store the researcher's file, list")
    add = actions.add_parser(  # its own --json takes an optional input file, so no automatic --json flag
        "add",
        help="store research notes (all or nothing; repeated notes are skipped)",
        description=(
            "Store research notes: `ajs research add --json FILE` or `--json -` (stdin). Accepts a list of notes "
            "{company | company_id, offer_id?, kind, title, content, source_url, source_name, published_at?, "
            "reliability} or the company-researcher document {company_name, company_id?, company_fields?, notes, "
            "flags}. company_fields only fill empty fields. With a file argument the output is JSON too."
        ),
    )
    add.add_argument("--json", nargs="?", const=True, default=argparse.SUPPRESS, metavar="FILE|-", help="JSON input file (- = standard input); also switches the output to JSON")
    add.add_argument("--file", dest="source", metavar="FILE|-", help="JSON input file with human-readable output")
    add.add_argument("source_pos", nargs="?", metavar="FILE", help="JSON input file (same as --file)")
    add.set_defaults(func=run_add)

    lst = add_parser(actions, "list", help="research notes, newest first")
    lst.add_argument("--company", type=int, dest="company_id", help="company id")
    lst.add_argument("--offer", type=int, dest="offer_id", help="offer id")
    lst.add_argument("--limit", type=int, default=200)
    lst.set_defaults(func=run_list)


def run_add(args: argparse.Namespace) -> int:
    from ..services.research import import_research

    json_arg = getattr(args, "json", None)
    source = args.source or args.source_pos or (json_arg if isinstance(json_arg, str) else None)
    if not source:
        fail("Give the research file: `ajs research add --json FILE` (or - for standard input)")
    document = read_json_input(source)
    with session_scope() as session:
        result = import_research(session, document)

    def text() -> str:
        line = f"Stored {len(result['stored_note_ids'])} note(s) and {len(result['stored_flag_ids'])} flag(s)"
        if result["duplicate_notes"]:
            line += f"; {len(result['duplicate_notes'])} note(s) were already known"
        if result["company_fields_filled"]:
            line += f"; filled empty company fields: {', '.join(result['company_fields_filled'])}"
        return line + "."

    emit(args, result, text)
    return 0


def run_list(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.research import list_research

    with session_scope(commit=False) as session:
        rows = [to_dict(n) for n in list_research(session, company_id=args.company_id, offer_id=args.offer_id, limit=args.limit)]
    emit(args, rows, lambda: table(
        [[r["id"], r["company_id"], r["kind"], r["reliability"], r["title"] or r["content"][:60], r["source_name"] or r["source_url"]] for r in rows],  # type: ignore[index]
        ["id", "company", "kind", "reliability", "title", "source"],
    ) or "No research notes yet.")
    return 0
