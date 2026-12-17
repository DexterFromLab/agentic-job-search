"""Detached helper that keeps the filled form open for the user (`ajs apply fill`).

``ajs apply fill APP`` starts ``python -m ajs.automation.worker fill APP --result FILE``
in its own session, waits for FILE (the fill report), prints it and returns. The
worker keeps the browser window open until the user closes it (or the time is up)
and never touches the page again: the user checks the form and sends it.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ajs.automation.worker")
    parser.add_argument("action", choices=["fill"])
    parser.add_argument("application_id", type=int)
    parser.add_argument("--result", required=True)
    parser.add_argument("--keep-open-minutes", type=int, default=120)
    args = parser.parse_args(argv)
    from ..config import current_paths
    from ..services.errors import ServiceError
    from .runner import run_fill

    result_file = Path(args.result)
    try:
        run_fill(current_paths(), args.application_id, keep_open=True, result_file=result_file,
                 keep_open_minutes=args.keep_open_minutes)
    except ServiceError as exc:
        result_file.write_text(json.dumps({"error": exc.message, "details": exc.details, "exit_code": exc.exit_code}), encoding="utf-8")
        return exc.exit_code
    except Exception as exc:  # noqa: BLE001 - reported to the waiting CLI
        result_file.write_text(json.dumps({"error": f"{type(exc).__name__}: {exc}", "exit_code": 1}), encoding="utf-8")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
