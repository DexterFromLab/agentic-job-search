"""`ajs rules add|supersede|retire|list|history`: local preferences, policies and lessons.

Rules are never deleted; superseded and retired rules stay in the history.
"""

from __future__ import annotations

import argparse
from typing import Any

from ._common import add_parser, emit, group, session_scope, table


def register(subparsers: Any) -> None:
    actions = group(subparsers, "rules", "local rules learned in this search (never deleted)")
    add = add_parser(actions, "add", help="add a rule")
    add.add_argument("--kind", required=True, help="preference, policy or lesson")
    add.add_argument("--text", required=True, help="the rule, in plain words")
    add.add_argument("--reason", required=True, help="why (usually the user's words)")
    add.add_argument("--origin", default="user_correction", help="user_correction, onboarding, review, other")
    add.add_argument("--review-at", help="review the rule on this date (ISO), e.g. for rules valid until a date")
    add.set_defaults(func=run_add)

    sup = add_parser(actions, "supersede", help="replace a rule with a corrected one (old one kept)")
    sup.add_argument("id", type=int)
    sup.add_argument("--text", required=True, help="the corrected rule")
    sup.add_argument("--reason", required=True, help="why it changed")
    sup.add_argument("--origin", default="user_correction", help="user_correction, onboarding, review, other")
    sup.add_argument("--review-at", help="review the new rule on this date (ISO)")
    sup.set_defaults(func=run_supersede)

    retire = add_parser(actions, "retire", help="a rule no longer applies (kept in the history)")
    retire.add_argument("id", type=int)
    retire.add_argument("--reason", required=True)
    retire.set_defaults(func=run_retire)

    lst = add_parser(actions, "list", help="active rules (or --status superseded|retired|all)")
    lst.add_argument("--status", default="active")
    lst.add_argument("--kind")
    lst.add_argument("--due", action="store_true", help="only active rules whose review date has passed")
    lst.set_defaults(func=run_list)

    history = add_parser(actions, "history", help="a rule and the rules it replaced")
    history.add_argument("id", type=int)
    history.set_defaults(func=run_history)


def run_add(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.rules import add_rule

    with session_scope() as session:
        row = to_dict(add_rule(session, kind=args.kind, text=args.text, reason=args.reason, origin=args.origin, review_at=args.review_at))
    emit(args, row, f"Rule #{row['id']} added.")  # type: ignore[index]
    return 0


def run_supersede(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.rules import supersede_rule

    with session_scope() as session:
        row = to_dict(supersede_rule(session, args.id, text=args.text, reason=args.reason, origin=args.origin, review_at=args.review_at))
    emit(args, row, f"Rule #{args.id} replaced by #{row['id']}.")  # type: ignore[index]
    return 0


def run_retire(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.rules import retire_rule

    with session_scope() as session:
        row = to_dict(retire_rule(session, args.id, reason=args.reason))
    emit(args, row, f"Rule #{args.id} retired.")
    return 0


def run_list(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.rules import list_rules, rules_due_for_review

    with session_scope(commit=False) as session:
        if args.due:
            found = rules_due_for_review(session)
        else:
            found = list_rules(session, status=None if args.status == "all" else args.status, kind=args.kind)
        rows = [to_dict(r) for r in found]
    emit(args, rows, lambda: table(
        [[r["id"], r["kind"], r["status"], r["text"], r["supersedes_id"], r["review_at"]] for r in rows],  # type: ignore[index]
        ["id", "kind", "status", "text", "replaces", "review"],
    ) or "No rules.")
    return 0


def run_history(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.rules import rule_history

    with session_scope(commit=False) as session:
        rows = [to_dict(r) for r in rule_history(session, args.id)]
    emit(args, rows, lambda: "\n".join(f"#{r['id']} [{r['status']}] {r['text']}" + (f" (reason: {r['reason']})" if r["reason"] else "") for r in rows))  # type: ignore[index]
    return 0
