"""`ajs privacy scan`: look for secrets and private data before something is committed or shared.

Exit codes follow the CLI convention: 0 nothing blocking, 1 the scan could not run,
2 blocking findings (do not commit or publish until they are fixed).
"""

from __future__ import annotations

import argparse
from typing import Any

from ._common import EXIT_BLOCKED, EXIT_OK, CliError, add_parser, emit, group


def register(subparsers: Any) -> None:
    actions = group(subparsers, "privacy", "check files for secrets and private data")
    from ..privacy.scan import add_arguments

    parser = add_parser(
        actions,
        "scan",
        help="scan the repository, a path, the staged changes or the whole git history",
        description="Scan for secrets, personal data, private paths and denylisted strings. "
        "Exit 0: nothing blocking; 2: blocking findings.",
    )
    add_arguments(parser)
    parser.set_defaults(func=run_scan)


def run_scan(args: argparse.Namespace) -> int:
    from ..privacy.scan import ScanError, collect, summary_line

    try:
        files, findings, deny = collect(staged=args.staged, history=args.history, path=args.path, denylist=args.denylist)
    except ScanError as exc:
        raise CliError(f"privacy scan: {exc}") from exc
    blocking = [f for f in findings if f.blocking]
    data = {
        "items": files,
        "blocking": len(blocking),
        "warnings": len(findings) - len(blocking),
        "denylist": {"block": len(deny.block), "warn": len(deny.warn)},
        # Rule names and locations only: matched values are never printed.
        "findings": [
            {"path": f.path, "line": f.line, "category": f.category, "rule": f.rule, "blocking": f.blocking}
            for f in findings
        ],
    }

    def text() -> str:
        lines = [] if args.quiet else [f.render() for f in findings]
        lines.append(summary_line(files, findings, deny))
        return "\n".join(lines)

    emit(args, data, text)
    return EXIT_BLOCKED if blocking else EXIT_OK
