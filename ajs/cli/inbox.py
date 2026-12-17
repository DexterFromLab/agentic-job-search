"""`ajs inbox record|list|seen`: the register of recruitment e-mails (idempotent)."""

from __future__ import annotations

import argparse
from typing import Any

from ._common import add_parser, emit, group, session_scope, table


def register(subparsers: Any) -> None:
    actions = group(subparsers, "inbox", "recruitment e-mails: record (once per message id), checked, list, seen ids")
    record = add_parser(actions, "record", help="record a classified e-mail; updates the linked application")
    record.add_argument(
        "--message-id",
        help="provider message id; optional with --provider manual (pasted e-mails get a stable id from their content)",
    )
    record.add_argument("--kind", required=True, help="rejection, invitation, acknowledgement, question, offer, security, other")
    record.add_argument("--thread-id")
    record.add_argument("--provider", default="manual", help="gmail, manual, other")
    record.add_argument("--app", type=int, dest="application_id", help="application id (found by thread id when omitted)")
    record.add_argument("--from", dest="sender", help="sender")
    record.add_argument("--subject")
    record.add_argument("--summary")
    record.add_argument("--received-at", help="ISO date/time")
    record.add_argument("--actor", default="agent")
    record.set_defaults(func=run_record)

    lst = add_parser(actions, "list", help="recorded e-mails")
    lst.add_argument("--since", help="recorded since (ISO date)")
    lst.add_argument("--kind")
    lst.add_argument("--app", type=int, dest="application_id")
    lst.set_defaults(func=run_list)

    checked = add_parser(actions, "checked", help="record that the mailbox was checked (also when nothing new arrived)")
    checked.add_argument("--provider", required=True, help="gmail, manual, other")
    checked.add_argument("--seen", type=int, dest="items_seen", help="messages looked at")
    checked.add_argument("--new", type=int, dest="items_new", help="recruitment messages recorded")
    checked.add_argument("--note")
    checked.set_defaults(func=run_checked)

    seen = add_parser(actions, "seen", help="message and thread ids already recorded (skip them when reading mail)")
    seen.add_argument("--since", help="recorded since (ISO date)")
    seen.set_defaults(func=run_seen)


def run_record(args: argparse.Namespace) -> int:
    from ..services.inbox import record_message

    with session_scope() as session:
        result = record_message(
            session,
            message_id=args.message_id,
            kind=args.kind,
            actor=args.actor,
            provider=args.provider,
            thread_id=args.thread_id,
            application_id=args.application_id,
            sender=args.sender,
            subject=args.subject,
            summary=args.summary,
            received_at=args.received_at,
        )
        data = result.as_dict()

    def text() -> str:
        if not data["created"]:
            return f"Already recorded: {data['message']['message_id']} (nothing changed)."
        line = f"Recorded {args.kind} e-mail {data['message']['message_id']}"
        if data["message"]["application_id"]:
            line += f" for application {data['message']['application_id']}"
        if data["status_change"]:
            line += f"; status {data['status_change']['from']} -> {data['status_change']['to']}"
        return line + "."

    emit(args, data, text)
    return 0


def run_checked(args: argparse.Namespace) -> int:
    from .log import record

    return record(args, kind="mail_check", source=args.provider, items_seen=args.items_seen, items_new=args.items_new, note=args.note)


def run_list(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.inbox import list_messages

    with session_scope(commit=False) as session:
        rows = [to_dict(m) for m in list_messages(session, since=args.since, kind=args.kind, application_id=args.application_id)]
    emit(args, rows, lambda: table(
        [[r["id"], r["kind"], r["application_id"], r["subject"], r["received_at"], r["message_id"]] for r in rows],  # type: ignore[index]
        ["id", "kind", "app", "subject", "received", "message id"],
    ) or "No e-mails recorded yet.")
    return 0


def run_seen(args: argparse.Namespace) -> int:
    from ..services.inbox import seen_message_ids

    with session_scope(commit=False) as session:
        data = seen_message_ids(session, since=args.since)
    emit(args, data, lambda: f"{data['count']} message(s) recorded, {len(data['thread_ids'])} thread(s)."
         + (f" Latest received: {data['latest_received_at']}" if data["latest_received_at"] else ""))
    return 0
