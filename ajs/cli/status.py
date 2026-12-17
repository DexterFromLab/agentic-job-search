"""`ajs status [--brief]`: compact state. Works before the data home is initialized."""

from __future__ import annotations

import argparse
import importlib
from typing import Any

from ._common import add_parser, emit, get_paths


def register(subparsers: Any) -> None:
    parser = add_parser(subparsers, "status", help="compact state of the job search")
    parser.add_argument("--brief", action="store_true", help="short session brief (what the session hook prints)")
    parser.set_defaults(func=run)


def _brief_module() -> Any:
    try:
        return importlib.import_module("ajs.brief")
    except ModuleNotFoundError as exc:
        if exc.name == "ajs.brief":
            return None
        raise


def run(args: argparse.Namespace) -> int:
    paths = get_paths()
    brief = _brief_module()
    if brief is not None and (args.brief or not paths.is_initialized()):
        data = brief.build_brief(paths)
        emit(args, brief.brief_json(data), lambda: brief.render_brief(data))
        return 0
    if not paths.db_file.is_file():
        data = {"state": "not_initialized", "home": str(paths.home)}
        emit(args, data, f"No job search data yet in {paths.home}. Run `ajs init`, then ask Claude: 'help me set up my job search'.")
        return 0
    from ..db import open_session
    from ..services.profile import load_profile
    from ..services.summary import state_summary

    with open_session(paths) as session:
        summary = state_summary(session, load_profile(paths))
    data = {"state": "ready" if paths.is_initialized() else "not_initialized", "home": str(paths.home), **summary}

    def text() -> str:
        lines = [f"Data home: {paths.home}"]
        lines.append(f"Offers: {summary['offers']} " + _counts(summary["offers_by_triage"]))
        lines.append("Evaluations: " + (_counts(summary["evaluations_by_grade"]) or "none"))
        lines.append("Applications: " + (_counts(summary["applications_by_status"]) or "none"))
        lines.append(f"Waiting for you: {summary['pending_decisions_count']} decision(s)")
        for item in summary["pending_decisions"]:
            lines.append(f"  #{item['id']} {item['question']}")
        lines.append(f"Follow-ups due: {summary['followups_due']} · upcoming interviews: {summary['upcoming_interviews']}")
        lines.append(f"Active local rules: {summary['active_rules']}")
        if summary["last_session_note"]:
            note = summary["last_session_note"]
            lines.append(f"Last session: {note['summary']}" + (f" | next: {note['next_steps']}" if note["next_steps"] else ""))
        return "\n".join(lines)

    emit(args, data, text)
    return 0


def _counts(counts: dict[str, int]) -> str:
    return ", ".join(f"{key}: {value}" for key, value in sorted(counts.items()) if value)
