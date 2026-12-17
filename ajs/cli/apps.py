"""`ajs apps create|list|show|status|update|event`: applications and their history."""

from __future__ import annotations

import argparse
from typing import Any

from ._common import add_parser, emit, fail, get_paths, group, load_profile_for, parse_list, session_scope, table

ACTOR_HELP = "who caused the change: agent (default), user (the user told you), automation, system"


def register(subparsers: Any) -> None:
    actions = group(subparsers, "apps", "applications: create, list, show, change status, add history entries")
    create = add_parser(actions, "create", help="create an application (draft by default); checks the company limit")
    create.add_argument("--offer", type=int, required=True)
    create.add_argument("--status", default="draft")
    create.add_argument("--channel")
    create.add_argument("--cv-version", type=int)
    create.add_argument("--note")
    create.add_argument("--actor", default="agent", help=ACTOR_HELP)
    create.set_defaults(func=run_create)

    lst = add_parser(actions, "list", help="list applications")
    lst.add_argument("--status", help="statuses, comma-separated (or 'open')")
    lst.set_defaults(func=run_list)

    show = add_parser(actions, "show", help="an application with history, interviews and e-mails")
    show.add_argument("id", type=int)
    show.set_defaults(func=run_show)

    status = add_parser(actions, "status", help="change the status (recorded in the history)")
    status.add_argument("id", type=int)
    status.add_argument("status")
    status.add_argument("--note", help="what happened")
    status.add_argument("--message-id", help="e-mail message id that caused the change")
    status.add_argument("--at", help="when it happened (ISO date/time, default now)")
    status.add_argument("--actor", default="agent", help=ACTOR_HELP)
    status.set_defaults(func=run_status)

    update = add_parser(actions, "update", help="change fields (next action, notes, channel...)")
    update.add_argument("id", type=int)
    update.add_argument("--next-action", help="what happens next, e.g. 'Follow up with the recruiter'")
    update.add_argument("--next-action-at", help="when (ISO date/time; local time when no zone is given)")
    update.add_argument("--notes", help="free notes (replaces the current notes)")
    update.add_argument("--channel", help="form, email, recruiter, referral, other")
    update.add_argument("--cv-version", type=int, help="id of the CV version sent")
    update.add_argument("--expected-salary", help="salary expectation as stated to the employer")
    update.add_argument("--actor", default="agent", help=ACTOR_HELP)
    update.set_defaults(func=run_update)

    event = add_parser(actions, "event", help="add a history entry (note, call, e-mail, follow-up)")
    event.add_argument("id", type=int)
    event.add_argument("--type", default="note", help="note, call, email_in, email_out, follow_up, interview")
    event.add_argument("--summary", required=True)
    event.add_argument("--message-id")
    event.add_argument("--actor", default="agent", help=ACTOR_HELP)
    event.set_defaults(func=run_event)


def run_create(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.applications import create_application

    data: dict[str, Any] = {"offer_id": args.offer, "status": args.status}
    if args.channel:
        data["channel"] = args.channel
    if args.cv_version:
        data["cv_version_id"] = args.cv_version
    if args.note:
        data["notes"] = args.note
    profile = load_profile_for(get_paths())
    with session_scope() as session:
        app = to_dict(create_application(session, data, actor=args.actor, profile=profile))
    emit(args, app, f"Application {app['id']} created for offer {args.offer} (status {app['status']}).")  # type: ignore[index]
    return 0


def run_list(args: argparse.Namespace) -> int:
    from ..services.aggregates import company_name
    from ..services.applications import OPEN_STATUSES, list_applications
    from ..models import Offer

    statuses = parse_list(args.status)
    if statuses == ["open"]:
        statuses = list(OPEN_STATUSES)
    with session_scope(commit=False) as session:
        rows = []
        for app in list_applications(session, status=statuses or None):
            offer = session.get(Offer, app.offer_id)
            rows.append(
                {
                    "id": app.id,
                    "offer_id": app.offer_id,
                    "title": offer.title if offer else None,
                    "company": (company_name(session, offer.company_id) or company_name(session, offer.agency_id)) if offer else None,
                    "status": app.status,
                    "applied_at": app.applied_at,
                    "next_action": app.next_action,
                    "next_action_at": app.next_action_at,
                    "updated_at": app.updated_at,
                }
            )
    emit(args, rows, lambda: table(
        [[r["id"], r["status"], r["title"], r["company"], r["applied_at"], r["next_action"]] for r in rows],
        ["id", "status", "title", "company", "sent", "next action"],
    ) or "No applications yet.")
    return 0


def run_show(args: argparse.Namespace) -> int:
    from ..services.aggregates import application_full

    with session_scope(commit=False) as session:
        data = application_full(session, args.id)
    if data is None:
        fail(f"Application {args.id} does not exist")
    emit(args, data)
    return 0


def run_status(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.applications import change_status, get_application
    from ..services.common import coerce_datetime

    with session_scope() as session:
        app = get_application(session, args.id)
        previous = app.status
        event = change_status(
            session,
            app,
            args.status,
            actor=args.actor,
            summary=args.note,
            message_id=args.message_id,
            at=coerce_datetime(args.at, "--at") if args.at else None,
        )
        data = {"application": to_dict(app), "event": to_dict(event)}
    emit(args, data, f"Application {args.id}: {previous} -> {args.status}")
    return 0


def run_update(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.applications import get_application, update_application

    fields = {
        "next_action": args.next_action,
        "next_action_at": args.next_action_at,
        "notes": args.notes,
        "channel": args.channel,
        "cv_version_id": args.cv_version,
        "expected_salary_text": args.expected_salary,
    }
    data = {k: v for k, v in fields.items() if v is not None}
    if not data:
        fail("Nothing to change")
    with session_scope() as session:
        app = update_application(session, get_application(session, args.id), data, actor=args.actor)
        row = to_dict(app)
    emit(args, row, f"Application {args.id} updated.")
    return 0


def run_event(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.applications import add_event, get_application

    with session_scope() as session:
        event = add_event(session, get_application(session, args.id), type=args.type, summary=args.summary, actor=args.actor, message_id=args.message_id)
        row = to_dict(event)
    emit(args, row, f"Added to the history of application {args.id}.")
    return 0
