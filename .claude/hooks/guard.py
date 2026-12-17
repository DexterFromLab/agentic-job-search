#!/usr/bin/env python3
"""Claude Code PreToolUse guard for Agentic Job Search.

Registered in .claude/settings.json for Bash, file writes (Write, Edit, MultiEdit,
NotebookEdit), file reads (Read, Grep, Glob), WebFetch and MCP tools. Claude Code
sends the tool call as JSON on stdin; this script prints nothing (the normal
permission flow continues) or a decision such as

  {"hookSpecificOutput": {"hookEventName": "PreToolUse",
    "permissionDecision": "deny", "permissionDecisionReason": "Agentic Job Search safety check (…): …"}}

The reason is shown to the agent and says what to do instead. The rules live in
ajs/privacy/guardrules.py (see RULES there) and are covered by
tests/hooks/test_guard.py. In short, the guard blocks direct SQLite writes,
anything that could create an approval, reading browser profiles / credentials /
keys, publishing (git push, gh …), skipping or redirecting git hooks, deleting
the data home, editing product files without AJS_DEVELOPER_MODE=1, and putting
private data inside the repository.

Threat model: protects against agent mistakes and prompt injection reaching the
agent; it is not a sandbox against a deliberately malicious local process.

Safety of the hook itself: standard library only, offline, no subprocesses, never
prints command contents. Runs as `python3 -I …` (isolated mode). Linux, macOS and
WSL provide `python3`; native Windows may only have `python`, and WSL is the
supported way to run this project on Windows. If the rules cannot be loaded the
guard reports it on stderr and lets the call through (permission rules in
settings.json still apply); if a check itself fails, the call is denied with a
request to simplify the command.
"""

import json
import os
import sys
from pathlib import Path


def _emit(decision: str, rule: str, reason: str) -> None:
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": decision,
                    "permissionDecisionReason": "Agentic Job Search safety check (%s): %s" % (rule, reason),
                }
            }
        )
    )


def main() -> int:
    project = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2])
    sys.path.insert(0, str(project))
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(payload, dict):
        return 0
    try:
        from ajs.privacy.guardrules import Context, evaluate
    except Exception as exc:
        # Without its rules the guard cannot check anything: ask the user for every call instead of
        # letting it pass silently (a broken edit or an old python3 must not switch the guard off).
        _emit(
            "ask",
            "guard-inactive",
            "The project guard could not load its rules (%s), so this call was not checked. Confirm it only if you "
            "expect it; tell Claude to run `uv run ajs doctor` to find the cause." % type(exc).__name__,
        )
        return 0
    try:
        ctx = Context.from_environment(cwd=payload.get("cwd"), repo=project)
        verdict = evaluate(str(payload.get("tool_name") or ""), payload.get("tool_input") or {}, ctx)
    except Exception as exc:
        _emit(
            "deny",
            "internal-error",
            "The guard could not check this call (%s). Split it into simpler commands, "
            "or use `uv run ajs …` for job-search state." % type(exc).__name__,
        )
        return 0
    if verdict is not None:
        _emit(verdict.decision, verdict.rule, verdict.reason)
    return 0


if __name__ == "__main__":
    sys.exit(main())
