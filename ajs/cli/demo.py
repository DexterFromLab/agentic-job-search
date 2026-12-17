"""`ajs demo`: example data for trying the tools (not available yet)."""

from __future__ import annotations

import argparse
from typing import Any

from ._common import add_parser, fail, group


def register(subparsers: Any) -> None:
    actions = group(subparsers, "demo", "load fictional example data into a separate data home (not available yet)")
    load = add_parser(actions, "load", help="not available yet")
    load.add_argument("name", nargs="?")
    load.add_argument("--home")
    load.set_defaults(func=run_load)


def run_load(args: argparse.Namespace) -> int:
    fail("`ajs demo load` is not available yet. See examples/ for fictional candidates and offers.")
