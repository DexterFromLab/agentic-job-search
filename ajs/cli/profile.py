"""`ajs profile show|get|set|unset|validate`: the candidate profile (profile.yaml)."""

from __future__ import annotations

import argparse
from typing import Any

import yaml

from ._common import add_parser, emit, fail, get_paths, group


def register(subparsers: Any) -> None:
    actions = group(subparsers, "profile", "show or change preferences and policies (profile.yaml)")
    add_parser(actions, "show", help="the whole profile (with defaults filled in)").set_defaults(func=run_show)
    get = add_parser(actions, "get", help="one value, e.g. policies.followup_after_days")
    get.add_argument("key")
    get.set_defaults(func=run_get)
    set_ = add_parser(actions, "set", help="set a value (parsed as YAML: 3, true, [a, b], {EUR: 1.0})")
    set_.add_argument("key")
    set_.add_argument("value")
    set_.set_defaults(func=run_set)
    unset = add_parser(actions, "unset", help="remove a value (the default applies again)")
    unset.add_argument("key")
    unset.set_defaults(func=run_unset)
    add_parser(actions, "validate", help="check profile.yaml").set_defaults(func=run_validate)


def _require_file(paths: Any) -> None:
    if not paths.profile_file.is_file():
        fail(f"{paths.profile_file} does not exist. Run `ajs init` first.")


def run_show(args: argparse.Namespace) -> int:
    from ..services.profile import load_profile

    paths = get_paths()
    profile = load_profile(paths)
    emit(args, profile, lambda: f"# {paths.profile_file}\n" + yaml.safe_dump(profile, sort_keys=False, allow_unicode=True).rstrip())
    return 0


def run_get(args: argparse.Namespace) -> int:
    from ..services.profile import get_value, load_profile

    value = get_value(load_profile(get_paths()), args.key)
    emit(args, {"key": args.key, "value": value}, lambda: value if isinstance(value, str) else yaml.safe_dump(value, default_flow_style=True).strip())
    return 0


def _after_change(paths: Any, key: str) -> dict[str, Any]:
    """Side effects of a profile change: derived salaries depend on currency and fx rates."""
    effects: dict[str, Any] = {}
    if key.startswith("compensation") and paths.db_file.is_file():
        from ..db import open_session
        from ..services.offers import recompute_all
        from ..services.profile import load_profile

        with open_session(paths) as session:
            effects["offers_recomputed"] = recompute_all(session, load_profile(paths))
            session.commit()
    if key.startswith("candidate.timezone"):
        effects["note"] = "Restart the dashboard to show times in the new time zone."
    return effects


def run_set(args: argparse.Namespace) -> int:
    from ..services.profile import set_value

    paths = get_paths()
    _require_file(paths)
    value = set_value(paths, args.key, args.value)
    effects = _after_change(paths, args.key)
    emit(args, {"ok": True, "key": args.key, "value": value, **effects}, f"{args.key} = {value!r}")
    return 0


def run_unset(args: argparse.Namespace) -> int:
    from ..services.profile import unset_value

    paths = get_paths()
    _require_file(paths)
    unset_value(paths, args.key)
    effects = _after_change(paths, args.key)
    emit(args, {"ok": True, "key": args.key, **effects}, f"{args.key} removed (the default applies)")
    return 0


def run_validate(args: argparse.Namespace) -> int:
    from ..services.profile import validate_file

    paths = get_paths()
    errors, warnings = validate_file(paths)
    data = {"ok": not errors, "file": str(paths.profile_file), "errors": errors, "warnings": warnings}
    if not errors:
        # After a hand edit: derived salaries follow compensation.currency and fx_rates again.
        data.update(_after_change(paths, "compensation"))

    def text() -> str:
        lines = [f"{paths.profile_file}: " + ("OK" if not errors else f"{len(errors)} problem(s)")]
        lines += [f"  error: {e}" for e in errors]
        lines += [f"  warning: {w}" for w in warnings]
        return "\n".join(lines)

    emit(args, data, text)
    return 0 if not errors else 1
