"""Shared CLI helpers: output, errors, data home, sessions, JSON input.

Conventions (see docs/architecture.md): every command accepts ``--json``; exit code
0 = ok, 1 = user error, 2 = blocked by a policy.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NoReturn

EXIT_OK = 0
EXIT_USER_ERROR = 1
EXIT_BLOCKED = 2


class CliError(Exception):
    def __init__(self, message: str, code: int = EXIT_USER_ERROR, details: list[str] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details or []


def fail(message: str, code: int = EXIT_USER_ERROR, details: list[str] | None = None) -> NoReturn:
    raise CliError(message, code, details)


def wants_json(args: argparse.Namespace | None) -> bool:
    return bool(getattr(args, "json", False))


def dumps(data: Any) -> str:
    from ..serialize import json_default

    return json.dumps(data, default=json_default, ensure_ascii=False, indent=2)


def emit(args: argparse.Namespace | None, data: Any, text: str | Callable[[], str] | None = None) -> None:
    """Print ``data`` as JSON with ``--json``, otherwise ``text`` (or a readable dump of data)."""
    if wants_json(args):
        print(dumps(data))
        return
    if callable(text):
        text = text()
    if text is None:
        text = dumps(data)
    if text:
        print(text)


def add_parser(subparsers: Any, name: str, **kwargs: Any) -> argparse.ArgumentParser:
    """``subparsers.add_parser`` plus the ``--json`` flag (other modules may use this too)."""
    parser = subparsers.add_parser(name, **kwargs)
    add_json_flag(parser)
    return parser


def add_json_flag(parser: argparse.ArgumentParser) -> None:
    if "--json" not in parser._option_string_actions:  # noqa: SLF001
        parser.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="machine-readable JSON output")


def get_paths(*, validate: bool = True) -> Any:
    from ..config import UnsafeDataHome, current_paths

    try:
        return current_paths(validate=validate)
    except UnsafeDataHome as exc:
        fail(str(exc))


def require_initialized(paths: Any) -> None:
    if not paths.db_file.is_file():
        fail(f"No database in {paths.home}. Run `ajs init` first (or `ajs init --home PATH`).")


def load_profile_for(paths: Any) -> dict[str, Any]:
    from ..services.profile import load_profile

    return load_profile(paths)


@contextmanager
def session_scope(*, commit: bool = True) -> Iterator[Any]:
    """Session on the data home database; commits on success, rolls back on error."""
    from ..db import open_session

    paths = get_paths()
    require_initialized(paths)
    with open_session(paths) as session:
        try:
            yield session
            if commit:
                session.commit()
        except BaseException:
            session.rollback()
            raise


def read_json_input(source: str) -> Any:
    """JSON from a file path, or from standard input when ``source`` is ``-``."""
    try:
        text = sys.stdin.read() if source == "-" else Path(source).expanduser().read_text(encoding="utf-8")
    except OSError as exc:
        fail(f"Cannot read {source}: {exc.strerror or exc}")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        fail(f"{'Standard input' if source == '-' else source} is not valid JSON: {exc}")


def parse_ids(values: Sequence[str] | str | None) -> list[int]:
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    ids: list[int] = []
    for value in values:
        for part in str(value).replace(",", " ").split():
            if not part.isdigit():
                fail(f"'{part}' is not an id")
            ids.append(int(part))
    return ids


def parse_list(value: str | None) -> list[str]:
    return [part.strip() for part in (value or "").split(",") if part.strip()]


def table(rows: Sequence[Sequence[Any]], headers: Sequence[str]) -> str:
    """Plain-text table for terminal output."""
    if not rows:
        return ""
    cells = [[_cell(v) for v in row] for row in rows]
    widths = [max(len(str(h)), *(len(r[i]) for r in cells)) for i, h in enumerate(headers)]
    widths = [min(w, 60) for w in widths]
    line = "  ".join(str(h).ljust(widths[i]) for i, h in enumerate(headers))
    out = [line, "  ".join("-" * w for w in widths)]
    for row in cells:
        out.append("  ".join(v[: widths[i]].ljust(widths[i]) for i, v in enumerate(row)).rstrip())
    return "\n".join(out)


def _cell(value: Any) -> str:
    from datetime import datetime

    from ..timeutil import to_local

    if value is None:
        return "-"
    if isinstance(value, datetime):
        return to_local(value).strftime("%Y-%m-%d %H:%M")
    if isinstance(value, float):
        return f"{value:,.0f}" if abs(value) >= 100 else f"{value:g}"
    return str(value).replace("\n", " ")


def group(subparsers: Any, name: str, help_text: str) -> Any:
    """Create a command group (``ajs NAME ACTION``) and return its sub-command action."""
    parser = subparsers.add_parser(name, help=help_text, description=help_text)
    parser.set_defaults(_parser=parser)
    return parser.add_subparsers(dest=f"{name}_command", metavar="ACTION")
