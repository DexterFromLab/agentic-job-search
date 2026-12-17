"""`ajs sources list|detect|fetch|check-live`: public job boards and offer liveness.

Only documented public job-board APIs of applicant tracking systems are used. A refusal
(HTTP 401/403, persistent 429, a bot challenge, a login wall) is reported and never
worked around; exit code 2 tells the agent to hand the source to the user.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from ._common import EXIT_BLOCKED, add_parser, dumps, emit, fail, get_paths, group, load_profile_for, parse_ids, session_scope, table, wants_json

OPEN_TRIAGE = ("new", "shortlisted", "applied")


def register(subparsers: Any) -> None:
    actions = group(subparsers, "sources", "public job boards (applicant tracking systems): list, detect, fetch offers, check liveness")

    lst = add_parser(actions, "list", help="supported job-board systems, their public endpoints and where to find the board token")
    lst.set_defaults(func=run_list)

    detect = add_parser(actions, "detect", help="which supported job board a job URL belongs to (system, board token, job id)")
    detect.add_argument("url")
    detect.set_defaults(func=run_detect)

    fetch = add_parser(
        actions,
        "fetch",
        help="fetch the open jobs of one employer's public board",
        description="Fetch one employer's public job board. Without --add the offers are printed as JSON "
        "(the input format of `ajs offers add`) or written to --out; with --add they are added "
        "(deduplicated) and the new and already known ones are reported.",
    )
    fetch.add_argument("kind", metavar="KIND", help="greenhouse | lever | ashby | workable | smartrecruiters | recruitee | personio")
    fetch.add_argument("--board", required=True, metavar="TOKEN", help="board token (see `ajs sources list`)")
    fetch.add_argument("--company", metavar="NAME", help="employer name (needed when the board does not publish it)")
    fetch.add_argument("--region", choices=["us", "eu", "de", "com"], help="lever: us|eu; personio: de|com (default: try both)")
    fetch.add_argument("--match", metavar="REGEX", help="keep only offers whose title matches (case-insensitive)")
    fetch.add_argument("--add", action="store_true", help="add the offers to the database (duplicates are reported, not inserted)")
    fetch.add_argument("--out", metavar="FILE", help="also write the offers JSON to FILE (outside this repository)")
    fetch.add_argument("--timeout", type=float, default=20.0, help="seconds per request (default 20)")
    fetch.set_defaults(func=run_fetch)

    live = add_parser(
        actions,
        "check-live",
        help="check whether offers are still open and record live_status (never archives)",
        description="Check offers: the job's own board API when the URL is on a supported system, otherwise the page "
        "(404/410 = expired; 403/429/bot challenge/login = blocked; closed notices only when prominent). "
        "Updates live_status and last_checked_at. Expired offers are listed for archiving; nothing is archived "
        "or deleted automatically.",
    )
    add_check_live_arguments(live)
    live.set_defaults(func=run_check_live)


def add_check_live_arguments(parser: argparse.ArgumentParser) -> None:
    """Shared with an `ajs offers check-live` alias, should core add one."""
    parser.add_argument("ids", nargs="*", metavar="OFFER_ID", help="offer ids (space- or comma-separated)")
    parser.add_argument("--all-open", action="store_true", help="every offer that is new, shortlisted or applied and not already expired")
    parser.add_argument("--limit", type=int, default=100, help="check at most N offers, least recently checked first (default 100)")
    parser.add_argument("--timeout", type=float, default=20.0, help="seconds per request (default 20)")


# ------------------------------------------------------------------- helpers


def _refuse_inside_repo(path: Path) -> Path:
    from ..config import REPO_ROOT

    resolved = path.expanduser().resolve()
    if resolved == REPO_ROOT or REPO_ROOT in resolved.parents:
        fail(f"Refusing to write {resolved}: it is inside the product repository. Use the data home, e.g. its drafts/ folder.")
    return resolved


def _write_json(path_text: str, data: Any) -> Path:
    path = _refuse_inside_repo(Path(path_text))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _blocked_message(what: str, exc: Exception) -> str:
    return (
        f"{what} refused access ({getattr(exc, 'message', exc)}). This is not worked around: no retries with "
        "another identity or endpoint. Ask the user to open the employer's careers page and paste the links or text."
    )


# ---------------------------------------------------------------------- list


def run_list(args: argparse.Namespace) -> int:
    from ..sources import describe

    rows = describe()

    def text() -> str:
        lines = ["Supported public job boards (`ajs sources fetch KIND --board TOKEN`):", ""]
        for row in rows:
            lines.append(f"{row['kind']} ({row['label']})")
            lines.append(f"  board token: {row['board_token']}")
            lines.append(f"  endpoint:    {row['endpoint']}")
            lines.append(f"  regions: {row['regions']}; salary: {row['salary']}; description: {row['description']}")
            if row.get("note"):
                lines.append(f"  note: {row['note']}")
        lines += [
            "",
            "Other sources (employer pages, national boards, alerts, networks): see sources/README.md.",
            "Respect each site's terms: where automated access is not allowed, the user opens the page and pastes the link.",
        ]
        return "\n".join(lines)

    emit(args, rows, text)
    return 0


def run_detect(args: argparse.Namespace) -> int:
    from ..sources import match_url

    ref = match_url(args.url)
    if ref is None:
        data = {"supported": False, "url": args.url}
        emit(args, data, "Not a supported job-board URL. Check the employer's careers page for links to a job board "
             "(`ajs sources list`), or treat it as an ordinary page.")
        return 0
    data = {"supported": True, "kind": ref.kind, "board": ref.board, "job_id": ref.job_id, "region": ref.region}
    region = f" --region {ref.region}" if ref.region else ""
    emit(args, data, f"{ref.kind}: board '{ref.board}', job {ref.job_id}. Fetch the whole board with "
         f"`ajs sources fetch {ref.kind} --board {ref.board}{region}`.")
    return 0


# --------------------------------------------------------------------- fetch


def run_fetch(args: argparse.Namespace) -> int:
    from ..sources import BlockedError, FetchError, NotFoundError, get_adapter
    from ..sources.http import reset_run_state

    try:
        adapter = get_adapter(args.kind)
    except ValueError as exc:
        fail(str(exc))
    reset_run_state()
    try:
        offers = adapter.fetch(args.board, company_name=args.company, timeout=args.timeout, region=args.region)
    except ValueError as exc:
        fail(str(exc))
    except BlockedError as exc:
        fail(_blocked_message(f"The {adapter.LABEL} board", exc), EXIT_BLOCKED)
    except NotFoundError:
        fail(f"No {adapter.LABEL} board '{args.board}' was found (HTTP 404). Check the token in the employer's job links "
             "(`ajs sources list`, `ajs sources detect URL`).")
    except FetchError as exc:
        fail(f"Could not read the {adapter.LABEL} board '{args.board}': {exc.message}")
    if args.match:
        try:
            pattern = re.compile(args.match, re.I)
        except re.error as exc:
            fail(f"--match is not a valid regular expression: {exc}")
        offers = [o for o in offers if pattern.search(o.get("title", ""))]

    out = _write_json(args.out, offers) if args.out else None
    nameless = sum(1 for o in offers if not o.get("company"))
    if args.add:
        return _add(args, adapter, offers, out, nameless)
    if nameless and not wants_json(args):
        print(f"note: the {adapter.LABEL} board does not publish the employer's name; add --company NAME before adding.", file=sys.stderr)
    if out is not None:
        emit(args, {"ok": True, "kind": adapter.KIND, "board": args.board, "fetched": len(offers), "out": str(out)},
             f"Wrote {len(offers)} offer(s) to {out}. Add them with `ajs offers add --json {out}`.")
        return 0
    print(dumps(offers))
    return 0


def _add(args: argparse.Namespace, adapter: Any, offers: list[dict[str, Any]], out: Path | None, nameless: int) -> int:
    from ..services.offers import add_many

    if nameless:
        fail(f"The {adapter.LABEL} board does not publish the employer's name. Run again with --company NAME so the "
             "offers are linked to the right company (and the per-company limits work).")
    profile = load_profile_for(get_paths())
    with session_scope() as session:
        results = add_many(session, offers, profile=profile)
        rows = [{"id": r.offer.id, "title": r.offer.title, "duplicate": r.duplicate, "duplicate_reason": r.reason} for r in results]
    added = sum(1 for r in rows if not r["duplicate"])
    data = {
        "ok": True,
        "kind": adapter.KIND,
        "board": args.board,
        "fetched": len(offers),
        "added": added,
        "duplicates": len(rows) - added,
        "offers": rows,
        "out": str(out) if out else None,
    }

    def text() -> str:
        lines = [f"{adapter.LABEL} board '{args.board}': {len(offers)} open job(s); added {added}, already known {len(rows) - added}."]
        lines += [f"  #{r['id']} {'(known: ' + str(r['duplicate_reason']) + ') ' if r['duplicate'] else ''}{r['title']}" for r in rows]
        return "\n".join(lines)

    emit(args, data, text)
    return 0


# ---------------------------------------------------------------- check-live


def _select_offers(session: Any, ids: list[int], all_open: bool, limit: int) -> list[Any]:
    from datetime import datetime, timezone

    from ..services.offers import get_offer, list_offers
    from ..timeutil import to_aware

    if ids:
        return [get_offer(session, offer_id) for offer_id in dict.fromkeys(ids)][:limit]
    offers = [o for o in list_offers(session, status=list(OPEN_TRIAGE), limit=1_000_000) if o.live_status != "expired"]
    oldest = datetime.min.replace(tzinfo=timezone.utc)
    offers.sort(key=lambda o: (to_aware(o.last_checked_at) if o.last_checked_at else oldest, o.id))
    return offers[:limit]


def run_check_live(args: argparse.Namespace) -> int:
    from ..services.offers import update_offer
    from ..sources.http import reset_run_state
    from ..sources.liveness import check, summarize
    from ..timeutil import now_utc

    ids = parse_ids(args.ids)
    if not ids and not args.all_open:
        fail("Give offer ids or --all-open.")
    if args.limit < 1:
        fail("--limit must be at least 1")
    reset_run_state()
    profile = load_profile_for(get_paths())
    results: list[dict[str, Any]] = []
    with session_scope() as session:
        offers = _select_offers(session, ids, args.all_open, args.limit)
        for index, offer in enumerate(offers, start=1):
            row = {"id": offer.id, "title": offer.title, "url": offer.url, "before": offer.live_status}
            if not offer.url:
                results.append({**row, "status": "skipped", "after": offer.live_status, "http_status": None, "method": "none",
                                "evidence": "no URL recorded"})
                continue
            result = check(offer.url, offer.source, title=offer.title, timeout=args.timeout)
            update_offer(session, offer, {"live_status": result.status, "last_checked_at": now_utc()}, profile=profile)
            session.commit()  # keep progress if a long run is interrupted
            results.append({**row, "status": result.status, "after": result.status, "http_status": result.http_status,
                            "method": result.method, "evidence": result.evidence})
            if not wants_json(args):
                print(f"[{index}/{len(offers)}] #{offer.id} {result.status}", file=sys.stderr)

    counts = summarize(results)
    expired = [r["id"] for r in results if r["status"] == "expired"]
    blocked = [r["id"] for r in results if r["status"] == "blocked"]
    data = {
        "ok": True,
        "checked": sum(1 for r in results if r["status"] != "skipped"),
        "counts": counts,
        "expired_ids": expired,
        "blocked_ids": blocked,
        "results": results,
        "next_step": (
            f"Archive the expired offers after reviewing the evidence: ajs offers archive {' '.join(map(str, expired))} "
            "--reason \"closed: <evidence>\"" if expired else None
        ),
    }

    def text() -> str:
        if not results:
            return "No offers to check."
        lines = [
            table(
                [[r["id"], r["title"][:40], f"{r['before']} -> {r['after']}", r["http_status"], r["evidence"][:70]] for r in results],
                ["id", "title", "status", "http", "evidence"],
            ),
            "",
            f"Checked {data['checked']}: {counts['live']} live, {counts['expired']} expired, {counts['blocked']} blocked, {counts['unknown']} unknown.",
        ]
        if expired:
            lines.append(f"Expired (nothing archived automatically): {data['next_step']}")
        if blocked:
            lines.append("Blocked = could not check (never 'live'); the user can open those pages: " + ", ".join(map(str, blocked)))
        return "\n".join(lines)

    emit(args, data, text)
    return 0
