"""`ajs decisions add|list|resolve|cancel`: questions for the user and their answers."""

from __future__ import annotations

import argparse
from typing import Any

from ._common import add_parser, emit, fail, group, session_scope, table


def register(subparsers: Any) -> None:
    actions = group(subparsers, "decisions", "questions waiting for the user, and their answers")
    add = add_parser(actions, "add", help="ask the user something (shows up in the dashboard and the session brief)")
    add.add_argument("--question", required=True)
    add.add_argument("--context")
    add.add_argument(
        "--option", "--options", action="append", default=[], dest="options",
        help='possible answer (repeatable), or a JSON list: --options \'["Yes", "No"]\'',
    )
    add.add_argument("--recommendation", help="the option you recommend")
    add.add_argument("--rationale", help="why you recommend it")
    add.add_argument("--entity-type", help="what it is about: offer, application, company, plan, package ...")
    add.add_argument("--entity-id", type=int, help="id of that record")
    add.set_defaults(func=run_add)

    lst = add_parser(actions, "list", help="pending decisions (or --status answered|cancelled|all)")
    lst.add_argument("--status", default="pending")
    lst.set_defaults(func=run_list)

    resolve = add_parser(actions, "resolve", help="record the user's answer given in the chat")
    resolve.add_argument("id", type=int)
    resolve.add_argument("--answer", required=True, help="the user's answer, in their words")
    resolve.set_defaults(func=run_resolve)

    cancel = add_parser(actions, "cancel", help="the question is no longer relevant")
    cancel.add_argument("id", type=int)
    cancel.add_argument("--reason")
    cancel.set_defaults(func=run_cancel)


def run_add(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.decisions import add_decision

    options = _options(args.options)
    with session_scope() as session:
        row = to_dict(
            add_decision(
                session,
                question=args.question,
                context=args.context,
                options=options,
                recommendation=args.recommendation,
                rationale=args.rationale,
                entity_type=args.entity_type,
                entity_id=args.entity_id,
            )
        )
    emit(args, row, f"Decision #{row['id']} is waiting for the user.")  # type: ignore[index]
    return 0


def _options(values: list[str]) -> list[str]:
    import json

    options: list[str] = []
    for value in values:
        text = value.strip()
        if text.startswith("["):
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                fail(f"--options: not a valid JSON list: {value}")
            if not isinstance(parsed, list) or not all(isinstance(o, str) for o in parsed):
                fail("--options: the JSON list must contain text values")
            options.extend(parsed)
        else:
            options.append(value)
    return options


def run_list(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.decisions import list_decisions

    status = None if args.status == "all" else args.status
    with session_scope(commit=False) as session:
        rows = [to_dict(d) for d in list_decisions(session, status=status)]
    emit(args, rows, lambda: table(
        [[r["id"], r["status"], r["question"], ", ".join(r["options"]), r["answer"]] for r in rows],  # type: ignore[index]
        ["id", "status", "question", "options", "answer"],
    ) or "No decisions waiting.")
    return 0


def run_resolve(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.decisions import resolve_decision

    with session_scope() as session:
        row = to_dict(resolve_decision(session, args.id, answer=args.answer, via="chat"))
    emit(args, row, f"Decision #{args.id} answered: {args.answer}")
    return 0


def run_cancel(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.decisions import cancel_decision

    with session_scope() as session:
        row = to_dict(cancel_decision(session, args.id, reason=args.reason))
    emit(args, row, f"Decision #{args.id} cancelled.")
    return 0
