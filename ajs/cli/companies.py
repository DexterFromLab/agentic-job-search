"""`ajs companies add|list|show|update|stop|resume`."""

from __future__ import annotations

import argparse
from typing import Any

from ._common import add_parser, emit, fail, group, parse_sets, read_json_input, session_scope, table


def _parse_sets(pairs: list[str]) -> dict[str, Any]:
    from ..models import Company

    return parse_sets(pairs, Company)


def register(subparsers: Any) -> None:
    actions = group(subparsers, "companies", "companies: add (deduplicated by name), list, show, update, stop, resume")
    add = add_parser(actions, "add", help="add a company (an existing one with the same name is returned)")
    add.add_argument("--name", help="company name")
    add.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="other fields (repeatable)")
    add.add_argument("--data", metavar="FILE|-", help="JSON object or list of objects")
    add.set_defaults(func=run_add)

    lst = add_parser(actions, "list", help="list companies")
    lst.add_argument("--q", help="text search")
    lst.add_argument("--limit", type=int, default=200)
    lst.set_defaults(func=run_list)

    show = add_parser(actions, "show", help="a company with its offers, notes and applications")
    show.add_argument("id", type=int)
    show.set_defaults(func=run_show)

    update = add_parser(actions, "update", help="change fields")
    update.add_argument("id", type=int)
    update.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    update.add_argument("--data", metavar="FILE|-", help="JSON object with fields")
    update.set_defaults(func=run_update)

    stop = add_parser(
        actions,
        "stop",
        help="the user does not want to apply to this company any more: the plan skips it, new applications and "
        "packages are refused, unused approvals of its drafts are withdrawn",
    )
    stop.add_argument("id", type=int)
    stop.add_argument("--reason", required=True, help="the user's reason, in their words")
    stop.add_argument("--actor", default="user", help="who decided: user (default; the user told you) or agent")
    stop.set_defaults(func=run_stop)

    resume = add_parser(actions, "resume", help="lift a stop; only on the user's explicit word (--actor user)")
    resume.add_argument("id", type=int)
    resume.add_argument("--reason", required=True, help="what the user said")
    resume.add_argument("--actor", default="agent", help="must be 'user': lifting a stop is the user's decision")
    resume.set_defaults(func=run_resume)


def run_add(args: argparse.Namespace) -> int:
    from ..services.companies import add_company

    items: list[dict[str, Any]] = []
    if args.data:
        document = read_json_input(args.data)
        items = document if isinstance(document, list) else [document]
    if args.name or args.set:
        items.append({**({"name": args.name} if args.name else {}), **_parse_sets(args.set)})
    if not items:
        fail("Give --name NAME (and optional --set key=value) or --data FILE")
    rows = []
    with session_scope() as session:
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                fail(f"company #{index + 1}: expected a JSON object")
            result = add_company(session, item)
            rows.append({"id": result.company.id, "name": result.company.name, "duplicate": result.duplicate})
    emit(args, {"ok": True, "companies": rows}, lambda: "\n".join(
        f"#{r['id']} {r['name']}" + (" (already known)" if r["duplicate"] else " (added)") for r in rows
    ))
    return 0


def run_list(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.companies import list_companies

    with session_scope(commit=False) as session:
        rows = [to_dict(c) for c in list_companies(session, q=args.q, limit=args.limit)]
    emit(args, rows, lambda: table(
        [[r["id"], r["name"], r["company_type"], r["industry"], ", ".join(filter(None, [r["hq_city"], r["hq_country"]]))] for r in rows],  # type: ignore[index]
        ["id", "name", "type", "industry", "headquarters"],
    ) or "No companies yet.")
    return 0


def run_show(args: argparse.Namespace) -> int:
    from ..services.aggregates import company_full

    with session_scope(commit=False) as session:
        data = company_full(session, args.id)
    if data is None:
        fail(f"Company {args.id} does not exist")
    emit(args, data)
    return 0


def run_update(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.companies import get_company, update_company

    data: dict[str, Any] = {}
    if args.data:
        document = read_json_input(args.data)
        if not isinstance(document, dict):
            fail("--data must be a JSON object")
        data.update(document)
    data.update(_parse_sets(args.set))
    if not data:
        fail("Nothing to change: use --set key=value or --data FILE")
    with session_scope() as session:
        company = update_company(session, get_company(session, args.id), data)
        row = to_dict(company)
    emit(args, row, f"Company {args.id} updated.")
    return 0


def run_stop(args: argparse.Namespace) -> int:
    from ..services.companies import get_company, stop_company

    with session_scope() as session:
        result = stop_company(session, get_company(session, args.id), reason=args.reason, actor=args.actor)
    text = f"Stopped: {result['name']} ({result['stop_reason']})."
    if result["drafts"]:
        text += (
            f" Drafts kept: {', '.join(str(d) for d in result['drafts'])}; approvals withdrawn: "
            f"{result['approvals_withdrawn']}; decisions cancelled: {result['decisions_cancelled']}."
        )
    emit(args, result, text)
    return 0


def run_resume(args: argparse.Namespace) -> int:
    from ..services.companies import get_company, resume_company

    with session_scope() as session:
        result = resume_company(session, get_company(session, args.id), reason=args.reason, actor=args.actor)
    emit(args, result, f"Stop lifted for {result['name']}." if result["resumed"] else f"{result['name']} was not stopped.")
    return 0

