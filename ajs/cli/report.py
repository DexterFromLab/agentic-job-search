"""`ajs report metrics|segments|export`: how the search is going, with caveats (read-only)."""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path
from typing import Any

from ._common import add_parser, emit, fail, get_paths, group, load_profile_for, parse_list, session_scope


def _common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--cohort-days", type=int, default=7, help="cohort width in days (default 7 = calendar weeks)")
    parser.add_argument("--min-age-days", type=int, default=14, help="only cohorts sent at least this many days ago count toward rates (default 14)")
    parser.add_argument("--within-days", type=int, default=7, help="window for 'answered within N days' (default 7)")


def register(subparsers: Any) -> None:
    actions = group(subparsers, "report", "search analytics: funnel, cohorts, segments (read-only)")

    metrics = add_parser(actions, "metrics", help="funnel: replies, positive outcomes, rejections, silence, time to reply, cohorts")
    _common_args(metrics)
    metrics.set_defaults(func=run_metrics)

    segments = add_parser(actions, "segments", help="reply rates by segment with 95%% ranges (mature cohorts only)")
    _common_args(segments)
    segments.add_argument("--by", metavar="LIST", help="comma-separated segments (default: country,remote_mode,seniority,"
                          "title_level,source,company_size,company_type,grade,cv_variant,language; also cv_track, channel)")
    segments.set_defaults(func=run_segments)

    export = add_parser(actions, "export", help="write the full report as Markdown (or JSON for a .json file)")
    _common_args(export)
    export.add_argument("--by", metavar="LIST", help="segments to include (see `ajs report segments --help`)")
    export.add_argument("--out", metavar="FILE", help="output file (default: <data home>/drafts/report-<date>.md)")
    export.set_defaults(func=run_export)


def _build(args: argparse.Namespace) -> dict[str, Any]:
    from ..analytics.report import build_report
    from ..analytics.segments import DEFAULT_DIMENSIONS, check_dimensions

    if args.cohort_days < 1 or args.within_days < 1 or args.min_age_days < 0:
        fail("--cohort-days and --within-days must be at least 1, --min-age-days at least 0")
    by = getattr(args, "by", None)
    try:
        dimensions = check_dimensions(parse_list(by)) if by else list(DEFAULT_DIMENSIONS)
    except ValueError as exc:
        fail(str(exc))
    profile = load_profile_for(get_paths())
    with session_scope(commit=False) as session:
        return build_report(
            session,
            profile=profile,
            cohort_days=args.cohort_days,
            min_age_days=args.min_age_days,
            within_days=args.within_days,
            dimensions=dimensions,
        )


def run_metrics(args: argparse.Namespace) -> int:
    from ..analytics.report import render_metrics_text

    report = _build(args)
    report.pop("segments", None)
    emit(args, report, lambda: render_metrics_text(report))
    return 0


def run_segments(args: argparse.Namespace) -> int:
    from ..analytics.report import render_segments_text

    report = _build(args)
    data = {k: report[k] for k in ("generated_at", "parameters", "totals", "segments", "warnings", "caveats")}
    emit(args, data, lambda: render_segments_text(report))
    return 0


def run_export(args: argparse.Namespace) -> int:
    from ..analytics.report import render_markdown
    from ..config import REPO_ROOT
    from ..serialize import json_default

    report = _build(args)
    path = Path(args.out).expanduser() if args.out else get_paths().drafts_dir / f"report-{date.today().isoformat()}.md"
    resolved = path.resolve()
    if resolved == REPO_ROOT or REPO_ROOT in resolved.parents:
        fail(f"Refusing to write {resolved}: it is inside the product repository and the report is private. "
             "Write it to the data home (the default) or another private folder.")
    resolved.parent.mkdir(parents=True, exist_ok=True)
    if resolved.suffix.lower() == ".json":
        resolved.write_text(json.dumps(report, default=json_default, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        resolved.write_text(render_markdown(report), encoding="utf-8")
    emit(args, {"ok": True, "out": str(resolved), "sent": report["totals"]["sent"]},
         f"Report written to {resolved} ({report['totals']['sent']} sent applications).")
    return 0
