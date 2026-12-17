"""`ajs offers add|list|show|update|archive`."""

from __future__ import annotations

import argparse
from typing import Any

from ._common import add_parser, emit, fail, get_paths, group, load_profile_for, parse_list, read_json_input, session_scope, table


def register(subparsers: Any) -> None:
    actions = group(subparsers, "offers", "job offers: add (deduplicated), list, show, update, archive")
    add = actions.add_parser(
        "add",
        help="add offers from JSON (one object or a list); duplicates are reported, not inserted",
        description="Add offers: `ajs offers add --json offers.json` or `... --json -` (stdin). "
        "With a file argument the output is JSON too.",
    )
    add.add_argument(
        "--json", nargs="?", const=True, default=argparse.SUPPRESS, metavar="FILE|-",
        help="JSON input file (- = standard input); also switches the output to JSON",
    )
    add.add_argument("--file", dest="source", metavar="FILE|-", help="JSON input file with human-readable output")
    add.add_argument("source_pos", nargs="?", metavar="FILE", help="JSON input file (same as --file)")
    add.set_defaults(func=run_add)

    lst = add_parser(actions, "list", help="list offers")
    lst.add_argument("--status", help="triage status(es), comma-separated: new,shortlisted,applied,skipped,archived")
    lst.add_argument("--company", type=int, help="company id")
    lst.add_argument("--q", help="text search")
    lst.add_argument("--live", help="live status: unknown|live|expired|blocked")
    lst.add_argument("--limit", type=int, default=100)
    lst.set_defaults(func=run_list)

    show = add_parser(actions, "show", help="one offer with everything related")
    show.add_argument("id", type=int)
    show.set_defaults(func=run_show)

    update = add_parser(
        actions,
        "update",
        help="change fields: --set key=value ... or --data FILE|-",
        description=(
            "Change offer fields. Exception the user asked for: --set user_exception='REASON' puts the offer in "
            "`ajs plan build` even below policies.min_grade_to_apply, with grade X or with hard blockers "
            "(limits, cooldown and closed postings still apply); record the user's own reason. "
            "--set user_exception= removes the exception."
        ),
    )
    update.add_argument("id", type=int)
    update.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="field to change (repeatable)")
    update.add_argument("--data", metavar="FILE|-", help="JSON object with fields to change")
    update.set_defaults(func=run_update)

    archive = add_parser(actions, "archive", help="archive offers (e.g. closed or not interesting)")
    archive.add_argument("ids", nargs="+", type=int)
    archive.add_argument("--reason")
    archive.set_defaults(func=run_archive)


def _offer_row(offer: Any) -> dict[str, Any]:
    from ..serialize import to_dict

    return to_dict(offer) or {}


def run_add(args: argparse.Namespace) -> int:
    from ..services.offers import add_many

    json_arg = getattr(args, "json", None)
    source = args.source or args.source_pos or (json_arg if isinstance(json_arg, str) else None)
    if not source:
        fail("Give the offers as JSON: `ajs offers add --json offers.json` or `ajs offers add --json -` for stdin.")
    document = read_json_input(source)
    items = document if isinstance(document, list) else [document]
    profile = load_profile_for(get_paths())
    with session_scope() as session:
        results = add_many(session, items, profile=profile)
        rows = [
            {"id": r.offer.id, "title": r.offer.title, "duplicate": r.duplicate, "duplicate_reason": r.reason}
            for r in results
        ]
    added = [r for r in rows if not r["duplicate"]]
    duplicates = [r for r in rows if r["duplicate"]]
    data = {"ok": True, "added": len(added), "duplicates": len(duplicates), "offers": rows}

    def text() -> str:
        lines = [f"Added {len(added)} offer(s), {len(duplicates)} already known."]
        lines += [f"  #{r['id']} {'(known: ' + r['duplicate_reason'] + ') ' if r['duplicate'] else ''}{r['title']}" for r in rows]
        return "\n".join(lines)

    emit(args, data, text)
    return 0


def run_list(args: argparse.Namespace) -> int:
    from ..services.aggregates import offer_brief
    from ..services.offers import list_offers

    with session_scope(commit=False) as session:
        offers = list_offers(session, status=parse_list(args.status) or None, company_id=args.company, q=args.q, live_status=args.live, limit=args.limit)
        briefs = [offer_brief(session, o) for o in offers]
    emit(
        args,
        briefs,
        lambda: table(
            [
                [b["id"], b["title"], b["company_name"] or b["agency_name"], b["triage_status"], b["latest_grade"], b["salary_monthly_max"], b["found_at"]]
                for b in briefs
            ],
            ["id", "title", "company", "status", "grade", "monthly max", "found"],
        )
        or "No offers yet. Ask Claude: 'find jobs for me'.",
    )
    return 0


def run_show(args: argparse.Namespace) -> int:
    from ..services.aggregates import offer_full

    with session_scope(commit=False) as session:
        data = offer_full(session, args.id)
    if data is None:
        fail(f"Offer {args.id} does not exist")
    emit(args, data)
    return 0


# Free-text fields keep the value exactly as typed (no YAML: "yes" stays "yes", "1.0" stays "1.0").
TEXT_KEYS = {
    "title", "description", "requirements", "responsibilities", "tech_stack", "location", "notes", "user_exception",
    "work_hours_note", "url", "external_id", "category", "name", "industry", "group_name", "website", "careers_url",
}


def _parse_sets(pairs: list[str]) -> dict[str, Any]:
    import yaml

    data: dict[str, Any] = {}
    for pair in pairs:
        if "=" not in pair:
            fail(f"--set expects KEY=VALUE, got '{pair}'")
        key, raw = pair.split("=", 1)
        if key.strip() in TEXT_KEYS:
            data[key.strip()] = raw.strip() or None
            continue
        try:
            value = yaml.safe_load(raw) if raw.strip() else None
        except yaml.YAMLError:
            value = raw
        if isinstance(value, (dict,)):
            value = raw
        data[key.strip()] = value
    return data


def run_update(args: argparse.Namespace) -> int:
    from ..services.offers import get_offer, update_offer

    data: dict[str, Any] = {}
    if args.data:
        document = read_json_input(args.data)
        if not isinstance(document, dict):
            fail("--data must be a JSON object")
        data.update(document)
    data.update(_parse_sets(args.set))
    for key in ("title", "url", "description", "requirements", "notes", "external_id", "location"):
        if key in data and data[key] is not None and not isinstance(data[key], str):
            data[key] = str(data[key])
    if not data:
        fail("Nothing to change: use --set key=value or --data FILE")
    profile = load_profile_for(get_paths())
    with session_scope() as session:
        offer = update_offer(session, get_offer(session, args.id), data, profile=profile)
        row = _offer_row(offer)
    emit(args, row, f"Offer {args.id} updated.")
    return 0


def run_archive(args: argparse.Namespace) -> int:
    from ..services.offers import archive_offer, get_offer

    with session_scope() as session:
        for offer_id in args.ids:
            archive_offer(session, get_offer(session, offer_id), reason=args.reason)
    emit(args, {"ok": True, "archived": args.ids}, f"Archived: {', '.join(map(str, args.ids))}")
    return 0
