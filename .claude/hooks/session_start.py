#!/usr/bin/env python3
"""Claude Code SessionStart hook: prints the Agentic Job Search session brief.

Registered in .claude/settings.json for startup, resume, clear and compact. Claude
Code adds whatever this script prints to the agent's context, so the brief is
written as plain facts (state of the data home, pending decisions, approvals
waiting, overdue follow-ups, interviews, active local rules, last session note).

What it does and does not do:
- reads the private data home read-only (SQLite `mode=ro`, profile via regex),
- standard library only (runs before the virtual environment exists), no network,
  no subprocesses, finishes well under a second,
- never fails the session: on any error it prints a one-line fallback.

Durable session state lives in the local database (decisions, local rules,
session notes), not in Claude Code's auto memory; auto memory is left at the
user's own setting.

Runs as `python3 -I …` (isolated mode: no PYTHONPATH, no user site-packages).
Linux, macOS and WSL provide `python3`; native Windows may only have `python`
there, and WSL is the supported way to run this project on Windows.
"""

import os
import sys
from pathlib import Path

FALLBACK = (
    "Agentic Job Search: the session brief is unavailable ({error}); "
    "`uv run ajs status` shows the current state."
)


def main() -> int:
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
    if os.name == "nt":
        print(
            "Agentic Job Search does not run on native Windows: the ajs tool refuses to start and the guard "
            "hook is not reliable here. Tell the user to open this folder in WSL 2 (see docs/platforms.md) "
            "and do not start the job search until then."
        )
        return 0
    sys.path.insert(0, str(project))
    try:
        from ajs.brief import build_brief, render_brief

        print(render_brief(build_brief(repo_root=project)))
    except Exception as exc:  # the brief is a convenience; never break the session
        print(FALLBACK.format(error=type(exc).__name__))
    return 0


if __name__ == "__main__":
    sys.exit(main())
