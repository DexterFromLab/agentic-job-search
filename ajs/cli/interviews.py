"""`ajs interviews add|list|update`. Duration and format are stored only when known."""

from __future__ import annotations

import argparse
from typing import Any

from ._common import add_parser, emit, fail, group, session_scope, table


def register(subparsers: Any) -> None:
    actions = group(subparsers, "interviews", "interviews: add, list, update (no guessed defaults)")
    add = add_parser(actions, "add", help="schedule an interview")
    add.add_argument("--app", type=int, required=True, dest="application_id")
    add.add_argument("--at", required=True, dest="scheduled_at", help="ISO date/time (local time if no zone)")
    add.add_argument("--kind", default="other", help="screening, hr, technical, final, other")
    add.add_argument("--format", help="video, phone, onsite (only if stated in the invitation)")
    add.add_argument("--duration", type=int, dest="duration_min", help="minutes (only if stated)")
    add.add_argument("--interviewers")
    add.add_argument("--link", dest="meeting_link")
    add.add_argument("--calendar-event-id")
    add.add_argument("--recruiter", type=int, dest="recruiter_id")
    add.add_argument("--actor", default="agent")
    add.set_defaults(func=run_add)

    lst = add_parser(actions, "list", help="interviews (upcoming by default)")
    lst.add_argument("--all", action="store_true", help="all interviews, also past ones")
    lst.add_argument("--days", type=int, default=30, help="upcoming window in days (default 30)")
    lst.add_argument("--app", type=int, dest="application_id")
    lst.set_defaults(func=run_list)

    update = add_parser(actions, "update", help="change an interview (time, outcome, impressions...)")
    update.add_argument("id", type=int)
    update.add_argument("--at", dest="scheduled_at")
    update.add_argument("--kind")
    update.add_argument("--format")
    update.add_argument("--duration", type=int, dest="duration_min")
    update.add_argument("--interviewers")
    update.add_argument("--link", dest="meeting_link")
    update.add_argument("--impressions")
    update.add_argument("--outcome")
    update.set_defaults(func=run_update)


FIELDS = ("application_id", "scheduled_at", "kind", "format", "duration_min", "interviewers", "meeting_link", "calendar_event_id", "recruiter_id", "impressions", "outcome")


def _data(args: argparse.Namespace) -> dict[str, Any]:
    return {f: getattr(args, f) for f in FIELDS if getattr(args, f, None) is not None}


def run_add(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.interviews import add_interview

    with session_scope() as session:
        row = to_dict(add_interview(session, _data(args), actor=args.actor))
    emit(args, row, f"Interview {row['id']} scheduled for application {args.application_id}.")  # type: ignore[index]
    return 0


def run_list(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.interviews import list_interviews

    with session_scope(commit=False) as session:
        rows = [to_dict(i) for i in list_interviews(session, upcoming_days=None if args.all else args.days, application_id=args.application_id)]
    emit(args, rows, lambda: table(
        [[r["id"], r["application_id"], r["scheduled_at"], r["kind"], r["format"], r["duration_min"]] for r in rows],  # type: ignore[index]
        ["id", "app", "when", "kind", "format", "minutes"],
    ) or "No upcoming interviews.")
    return 0


def run_update(args: argparse.Namespace) -> int:
    from ..models import Interview
    from ..serialize import to_dict
    from ..services.common import get_or_404
    from ..services.interviews import update_interview

    data = _data(args)
    if not data:
        fail("Nothing to change")
    with session_scope() as session:
        row = to_dict(update_interview(session, get_or_404(session, Interview, args.id, "Interview"), data))
    emit(args, row, f"Interview {args.id} updated.")
    return 0
