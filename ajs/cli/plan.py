"""`ajs plan build`: shortlist that respects your policies, proposed as a pending decision."""

from __future__ import annotations

import argparse
from typing import Any

from ._common import add_parser, emit, get_paths, group, load_profile_for, parse_list, session_scope, table


def register(subparsers: Any) -> None:
    actions = group(subparsers, "plan", "application plan built from evaluations and policies")
    build = add_parser(
        actions,
        "build",
        help="build a shortlist and ask the user (pending decision)",
        description=(
            "Shortlist from the latest evaluations: grade at least policies.min_grade_to_apply (never X), no hard "
            "blockers, offer still open, no application yet, within the per-company (or group) limit and the "
            "reapply cooldown. Offers the user marked as an exception (`ajs offers update ID --set "
            "user_exception='REASON'`) are included regardless of grade and blockers. Profile exclusions are "
            "judged by the evaluator, not by text matching here: offers graded X because of an exclusion are "
            "listed as skipped, and offers graded with other exclusions than the profile has now are listed as "
            "needing re-evaluation (`ajs eval export --stale`). Pay is compared with "
            "compensation.minimum_monthly only in the profile currency and when the salary period is known."
        ),
    )
    build.add_argument("--grades", help="grades to include, e.g. A,B (default: up to policies.min_grade_to_apply)")
    build.add_argument("--max", type=int, dest="max_items", help="at most this many offers")
    build.add_argument("--no-decision", action="store_true", help="only show the plan, do not ask the user")
    build.set_defaults(func=run_build)


def run_build(args: argparse.Namespace) -> int:
    from ..services.plan import build_plan

    paths = get_paths()
    grades = [g.upper() for g in parse_list(args.grades)] or None
    with session_scope() as session:
        plan = build_plan(
            session,
            profile=load_profile_for(paths),
            grades=grades,
            max_items=args.max_items,
            out_dir=paths.artifacts_dir / "plans",
            create_decision=not args.no_decision,
        )

    def text() -> str:
        if not plan["items"]:
            lines = ["Nothing to plan: no evaluated offers pass the policies."]
        else:
            lines = [f"Plan: {len(plan['items'])} offer(s) (grades {', '.join(plan['grades'])})"]
            lines.append(table(
                [
                    [i["offer_id"], i["grade"], i["score"], i["title"], i["company"],
                     "; ".join(filter(None, [f"exception: {i['user_exception']}" if i["user_exception"] else None,
                                             "below your minimum" if i["below_minimum"] else None,
                                             i["salary_note"],
                                             "re-evaluate" if i["needs_reevaluation"] else None]))]
                    for i in plan["items"]
                ],
                ["offer", "grade", "score", "title", "company", "note"],
            ))
        if plan["skipped"]:
            lines.append(f"Left out: {len(plan['skipped'])}")
            lines += [f"  #{s['offer_id']} {s['title']}: {s['reason']}" for s in plan["skipped"][:30]]
        stale = plan["needs_reevaluation"]
        if stale:
            lines.append(
                f"Need to be re-evaluated (graded with other exclusions than your profile has now): {len(stale)}. "
                "Export them with `ajs eval export --status new,shortlisted --stale`."
            )
            lines += [f"  #{s['offer_id']} {s['title']} (grade {s['grade']}): {s['reason']}" for s in stale[:30]]
        if plan["decision_id"]:
            lines.append(f"Waiting for the user's answer: decision #{plan['decision_id']} (dashboard or chat).")
        if plan["file"]:
            lines.append(f"Plan file: {plan['file']}")
        return "\n".join(lines)

    emit(args, plan, text)
    return 0
