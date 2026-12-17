"""`ajs eval export|import|add|list`: offer evaluations.

Typical flow: `ajs eval export --out DIR` writes batch files with the offer texts and a
candidate summary; evaluator subagents write `<batch_id>.result.json`; `ajs eval import`
validates the result (ids, grades, duplicates, coverage of the batch) and stores all
rows or nothing.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from ._common import add_parser, emit, get_paths, group, load_profile_for, parse_list, read_json_input, session_scope, table


def register(subparsers: Any) -> None:
    actions = group(subparsers, "eval", "offer evaluations: export batches, import results, add, list")
    export = add_parser(actions, "export", help="write batch files for evaluator subagents")
    export.add_argument("--status", default="new", help="offer triage status(es), comma-separated (default: new)")
    export.add_argument("--batch-size", type=int, default=10)
    export.add_argument("--out", help="output folder (default: <data home>/drafts/evaluations/<YYYY-MM-DD>)")
    export.add_argument("--limit", type=int, help="at most this many offers")
    export.add_argument("--include-evaluated", action="store_true", help="also offers that already have an evaluation")
    export.add_argument(
        "--stale", action="store_true",
        help="only offers whose current evaluation was made with other profile exclusions than now "
        "(the ones `ajs plan build` lists as needing re-evaluation)",
    )
    export.set_defaults(func=run_export)

    imp = add_parser(actions, "import", help="validate and store an evaluator result file (all or nothing)")
    imp.add_argument("file", help="result JSON (list, or {batch_id, evaluations}); - = standard input")
    imp.add_argument("--batch", help="the exported batch file (found automatically next to the result by batch_id)")
    imp.add_argument(
        "--allow-partial", action="store_true",
        help="store the rows even when some requested offers of the batch have no evaluation (default: refuse)",
    )
    imp.add_argument("--strict", action="store_true", help=argparse.SUPPRESS)  # now the default; kept for old scripts
    imp.add_argument("--evaluator", help="who evaluated (e.g. job-evaluator)")
    imp.set_defaults(func=run_import)

    add = add_parser(actions, "add", help="add one evaluation")
    add.add_argument("--offer", type=int, required=True)
    add.add_argument("--grade", required=True, help="A, B, C or X")
    add.add_argument("--score", type=int)
    add.add_argument("--reasons", required=True)
    add.add_argument("--strengths")
    add.add_argument("--gaps")
    add.add_argument("--blocker", action="append", default=[], help="hard blocker (repeatable)")
    add.add_argument("--cv-track")
    add.add_argument("--evaluator")
    add.set_defaults(func=run_add)

    lst = add_parser(actions, "list", help="current evaluation of each offer")
    lst.add_argument("--grade", help="grades, comma-separated (e.g. A,B)")
    lst.set_defaults(func=run_list)


def _master_cv(paths: Any) -> dict[str, Any] | None:
    import yaml

    try:
        data = yaml.safe_load(paths.master_cv_file.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else None


def run_export(args: argparse.Namespace) -> int:
    from ..services.evaluations import export_batches

    paths = get_paths()
    from ..timeutil import now_local

    out_dir = Path(args.out).expanduser() if args.out else paths.drafts_dir / "evaluations" / f"{now_local():%Y-%m-%d}"
    with session_scope(commit=False) as session:
        result = export_batches(
            session,
            out_dir=out_dir,
            profile=load_profile_for(paths),
            master_cv=_master_cv(paths),
            statuses=parse_list(args.status) or ["new"],
            batch_size=args.batch_size,
            include_evaluated=args.include_evaluated,
            only_stale=args.stale,
            limit=args.limit,
        )

    def text() -> str:
        if not result["batches"]:
            if args.stale:
                return "Nothing to re-evaluate: every evaluation in that status was made with the current exclusions."
            return "Nothing to evaluate: no offers without an evaluation in that status."
        lines = [f"{result['offers']} offer(s) in {len(result['batches'])} batch file(s) in {result['out_dir']}:"]
        lines += [f"  {b['file']} ({len(b['offer_ids'])} offers)" for b in result["batches"]]
        lines.append("Each evaluator writes <batch_id>.result.json next to its batch; then run `ajs eval import FILE`.")
        return "\n".join(lines)

    emit(args, result, text)
    return 0


def run_import(args: argparse.Namespace) -> int:
    import sys

    from ..services.evaluations import (
        exclusions_from_batch,
        find_batch_file,
        import_evaluations,
        parse_import_document,
        requested_ids_from_batch,
    )

    document = read_json_input(args.file)
    requested = None
    batch_file = None
    exclusions = None
    if args.batch:
        batch_file = Path(args.batch).expanduser()
    elif args.file != "-":
        _, batch_id, _ = parse_import_document(document)
        batch_file = find_batch_file(Path(args.file).expanduser(), batch_id)
    if batch_file is not None:
        requested = requested_ids_from_batch(batch_file)
        exclusions = exclusions_from_batch(batch_file)  # what the evaluator saw
    if exclusions is None:
        exclusions = load_profile_for(get_paths()).get("exclusions") or []
    with session_scope() as session:
        report = import_evaluations(
            session, document, requested=requested, evaluator=args.evaluator, allow_partial=args.allow_partial,
            exclusions=exclusions,
        )
        if not report.ok:
            session.rollback()
    data = {**report.as_dict(), "batch_file": str(batch_file) if batch_file else None}
    if not report.ok:
        data["exit_code"] = 1

    def text() -> str:
        if not report.ok:
            return "Nothing stored. Fix these problems and import again:\n" + "\n".join(f"  - {e}" for e in report.errors)
        lines = [f"Stored {len(report.stored)} evaluation(s)."]
        lines += [f"  warning: {w}" for w in report.warnings]
        return "\n".join(lines)

    if not report.ok and not args.json:
        print(text(), file=sys.stderr)
        return 1
    emit(args, data, text)
    return 0 if report.ok else 1


def run_add(args: argparse.Namespace) -> int:
    from ..serialize import to_dict
    from ..services.evaluations import add_evaluation

    data = {
        "offer_id": args.offer,
        "grade": args.grade,
        "score": args.score,
        "reasons": args.reasons,
        "strengths": args.strengths,
        "gaps": args.gaps,
        "hard_blockers": args.blocker,
        "cv_track": args.cv_track,
        "evaluator": args.evaluator,
    }
    exclusions = load_profile_for(get_paths()).get("exclusions") or []
    with session_scope() as session:
        evaluation = to_dict(
            add_evaluation(session, {k: v for k, v in data.items() if v is not None}, exclusions=exclusions)
        )
    emit(args, evaluation, f"Evaluation stored for offer {args.offer}: grade {evaluation['grade']}.")  # type: ignore[index]
    return 0


def run_list(args: argparse.Namespace) -> int:
    from ..services.aggregates import company_name
    from ..services.evaluations import list_current

    grades = [g.upper() for g in parse_list(args.grade)] or None
    with session_scope(commit=False) as session:
        rows = [
            {
                "offer_id": offer.id,
                "title": offer.title,
                "company": company_name(session, offer.company_id) or company_name(session, offer.agency_id),
                "grade": evaluation.grade,
                "score": evaluation.score,
                "reasons": evaluation.reasons,
                "gaps": evaluation.gaps,
                "hard_blockers": evaluation.hard_blockers,
                "evaluation_id": evaluation.id,
                "evaluated_at": evaluation.created_at,
            }
            for evaluation, offer in list_current(session, grades=grades)
        ]
    emit(args, rows, lambda: table(
        [[r["offer_id"], r["grade"], r["score"], r["title"], r["company"], r["reasons"]] for r in rows],
        ["offer", "grade", "score", "title", "company", "reasons"],
    ) or "No evaluations yet.")
    return 0
