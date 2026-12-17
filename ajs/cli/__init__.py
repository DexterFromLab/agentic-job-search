"""The ``ajs`` command: one entry point for every repeatable operation.

Command modules live in this package; each exposes ``register(subparsers)`` and
handlers ``fn(args) -> int``. Modules listed in :data:`COMMAND_MODULES` that do not
exist yet are skipped, so components can be added independently.
"""

from __future__ import annotations

import argparse
import importlib
import os
import sys
from typing import Any

from .. import __version__
from ._common import EXIT_OK, EXIT_USER_ERROR, CliError, add_json_flag, dumps, wants_json

COMMAND_MODULES = [
    "doctor",
    "init",
    "status",
    "dashboard",
    "profile",
    "offers",
    "companies",
    "research",
    "eval",
    "plan",
    "apps",
    "inbox",
    "log",
    "interviews",
    "decisions",
    "rules",
    "session",
    "db",
    "validate",
    "salary",
    "demo",
    "cv",
    "apply",
    "report",
    "sources",
    "privacy",
]


def _add_json_everywhere(parser: argparse.ArgumentParser) -> None:
    for action in parser._actions:  # noqa: SLF001
        if isinstance(action, argparse._SubParsersAction):  # noqa: SLF001
            for child in action.choices.values():
                add_json_flag(child)
                _add_json_everywhere(child)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ajs",
        description="Agentic Job Search: local state, documents and dashboard for an AI-led job search.",
    )
    parser.add_argument("--json", action="store_true", default=False, help="machine-readable JSON output")
    parser.add_argument("--version", action="version", version=f"ajs {__version__}")
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")
    for name in COMMAND_MODULES:
        module_name = f"{__name__}.{name}"
        try:
            module = importlib.import_module(module_name)
        except ModuleNotFoundError as exc:
            if exc.name == module_name:
                continue
            print(f"warning: `ajs {name}` is unavailable: {exc}", file=sys.stderr)
            continue
        except Exception as exc:  # a broken optional module must not take the whole CLI down
            print(f"warning: `ajs {name}` is unavailable: {exc}", file=sys.stderr)
            continue
        module.register(subparsers)
    _add_json_everywhere(parser)
    return parser


def _report(args: Any, message: str, code: int, details: list[str] | None = None) -> int:
    if wants_json(args):
        print(dumps({"ok": False, "error": message, "details": details or [], "exit_code": code}))
    else:
        print(f"error: {message}", file=sys.stderr)
        for line in details or []:
            print(f"  - {line}", file=sys.stderr)
    return code


def main(argv: list[str] | None = None) -> int:
    from ..config import UnsafeDataHome
    from ..services.errors import ServiceError

    if os.name == "nt":
        # Process handling, file locks and the hooks assume a POSIX system.
        print("Agentic Job Search does not run on native Windows. Use Windows Subsystem for Linux (WSL 2): "
              "see docs/platforms.md.", file=sys.stderr)
        return EXIT_USER_ERROR
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        # argparse exits 2 on usage errors; exit code 2 is reserved for "blocked by policy".
        return EXIT_OK if exc.code in (0, None) else EXIT_USER_ERROR
    func = getattr(args, "func", None)
    if func is None:
        # A command group without a sub-command prints its own help.
        target = getattr(args, "_parser", parser)
        target.print_help()
        return 0 if args.command is None else EXIT_USER_ERROR
    from ..services.profile import strict_reads

    try:
        with strict_reads():  # a broken profile.yaml stops the command with one clear message
            return int(func(args) or 0)
    except CliError as exc:
        return _report(args, exc.message, exc.code, exc.details)
    except ServiceError as exc:
        return _report(args, exc.message, exc.exit_code, exc.details)
    except UnsafeDataHome as exc:
        return _report(args, str(exc), EXIT_USER_ERROR)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001 - last resort: a short message (and the JSON envelope), never a traceback
        return _report(args, *_unexpected(exc))


def _unexpected(exc: Exception) -> tuple[str, int, list[str]]:
    """Message for an error no service anticipated. The traceback is printed only with AJS_DEBUG=1."""
    import traceback

    if os.environ.get("AJS_DEBUG") == "1":
        traceback.print_exception(exc, file=sys.stderr)
        hint = []
    else:
        hint = ["Run the command again with AJS_DEBUG=1 to see the technical details."]
    text = " ".join(str(exc).split())[:300] or "(no message)"
    return f"unexpected {type(exc).__name__}: {text}", EXIT_USER_ERROR, hint

