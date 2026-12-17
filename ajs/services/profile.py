"""Candidate profile (``profile/profile.yaml``): preferences and policies.

profile.yaml is the authoritative source; the database never stores a copy.
Validation rules: unknown top-level keys are errors, unknown nested keys are
warnings, vocabulary values are checked. ``set`` parses values as YAML scalars or
lists, validates the whole document and only then writes it.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

import yaml

from ..config import PROFILE_SKELETON, DataPaths
from ..timeutil import is_valid_timezone
from .errors import PolicyBlocked, ServiceError

SCHEMA_VERSION = 1

DEFAULT_PROFILE: dict[str, Any] = {
    "schema_version": SCHEMA_VERSION,
    "candidate": {"display_name": "", "conversation_language": "", "document_languages": [], "timezone": ""},
    "market": {"country": "", "cities": [], "work_modes": ["remote", "hybrid", "onsite"], "relocation": False, "sources": []},
    "target": {"roles": [], "seniority": [], "industries": [], "avoid_industries": []},
    "compensation": {"currency": "", "minimum_monthly": None, "contract_types": [], "fx_rates": {}},
    "exclusions": [],
    "policies": {
        "autonomy": "prepare_only",
        "max_open_applications_per_company": 3,
        "followup_after_days": 10,
        "ghosted_after_days": 30,
        "cv_max_pages": None,
        "min_grade_to_apply": "B",
        "reapply_cooldown_days": 90,
        "optional_consents": "ask",
    },
    "standard_answers": {},
    "integrations": {"email": "none", "browser": "disabled", "web_search": "enabled"},
    "onboarding": {"completed": False, "completed_at": None, "steps_done": []},
}

ENUMS: dict[str, tuple[str, ...]] = {
    "policies.autonomy": ("prepare_only", "fill_forms", "submit_with_approval"),
    "policies.min_grade_to_apply": ("A", "B", "C"),
    "policies.optional_consents": ("ask", "accept", "decline"),
    "integrations.email": ("none", "gmail_mcp", "manual"),
    "integrations.browser": ("disabled", "enabled"),
    "integrations.web_search": ("enabled", "disabled"),
}
WORK_MODES = ("remote", "hybrid", "onsite")

# key -> expected type: "str", "bool", "list", "dict", "int+", "int+?", "num?", "any"
TYPES: dict[str, str] = {
    "schema_version": "int+",
    "candidate.display_name": "str",
    "candidate.conversation_language": "str",
    "candidate.document_languages": "list",
    "candidate.timezone": "str",
    "market.country": "str",
    "market.cities": "list",
    "market.work_modes": "list",
    "market.relocation": "bool",
    "market.sources": "list",
    "target.roles": "list",
    "target.seniority": "list",
    "target.industries": "list",
    "target.avoid_industries": "list",
    "compensation.currency": "str",
    "compensation.minimum_monthly": "num?",
    "compensation.contract_types": "list",
    "compensation.fx_rates": "dict",
    "exclusions": "list",
    "policies.autonomy": "str",
    "policies.max_open_applications_per_company": "int+?",
    "policies.followup_after_days": "int+",
    "policies.ghosted_after_days": "int+",
    "policies.cv_max_pages": "int+?",
    "policies.min_grade_to_apply": "str",
    "policies.reapply_cooldown_days": "int0?",
    "policies.optional_consents": "str",
    "standard_answers": "dict",
    "integrations.email": "str",
    "integrations.browser": "str",
    "integrations.web_search": "str",
    "onboarding.completed": "bool",
    "onboarding.completed_at": "any",
    "onboarding.steps_done": "list",
}

KEY_RE = re.compile(r"^[a-z_][a-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$")


class ProfileError(ServiceError):
    pass


# ----------------------------------------------------------------------- reading

_cache: dict[Path, tuple[float, dict[str, Any], list[str]]] = {}


def read_raw(paths: DataPaths) -> dict[str, Any]:
    """The YAML document as written (empty dict when the file is missing)."""
    path = paths.profile_file
    if not path.is_file():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ProfileError(f"{path} is not valid YAML: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ProfileError(f"{path} must contain a mapping at the top level")
    return data


def merge_defaults(data: dict[str, Any]) -> dict[str, Any]:
    merged = copy.deepcopy(DEFAULT_PROFILE)
    for key, value in data.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = {**merged[key], **value}
        else:
            merged[key] = value
    return merged


_strict_reads: ContextVar[bool] = ContextVar("ajs_profile_strict_reads", default=False)
_FIX_HINT = "Fix the file (or use `ajs profile set`), then run `ajs profile validate`."


@contextmanager
def strict_reads() -> Iterator[None]:
    """Within this block :func:`load_profile` raises on a broken profile (the CLI uses it for
    every command, so the user gets one clear message instead of a traceback later)."""
    token = _strict_reads.set(True)
    try:
        yield
    finally:
        _strict_reads.reset(token)


def read_profile(paths: DataPaths | None) -> tuple[dict[str, Any], list[str]]:
    """``(profile, problems)``: the profile merged with defaults, with every invalid value
    replaced by its default, and the problems as ``profile.yaml: <key>: <problem>``.

    A missing file gives the defaults and no problems. Cached until the file changes.
    """
    if paths is None:
        return copy.deepcopy(DEFAULT_PROFILE), []
    path = paths.profile_file
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return copy.deepcopy(DEFAULT_PROFILE), []
    cached = _cache.get(path)
    if cached and cached[0] == mtime:
        return copy.deepcopy(cached[1]), list(cached[2])
    try:
        raw = read_raw(paths)
    except ProfileError as exc:
        profile, problems = copy.deepcopy(DEFAULT_PROFILE), [f"profile.yaml: {exc.message}"]
    else:
        errors, _ = validate_profile(raw)
        profile, problems = _sanitized(raw), [f"profile.yaml: {error}" for error in errors]
    _cache[path] = (mtime, profile, problems)
    return copy.deepcopy(profile), list(problems)


def load_profile(paths: DataPaths | None, *, strict: bool | None = None) -> dict[str, Any]:
    """Profile merged with defaults; a missing file gives the defaults.

    The file may have been edited by hand, so it is validated on every change. A value of
    the wrong type never reaches the callers: it is replaced by its default. With
    ``strict`` (default: inside :func:`strict_reads`, i.e. in CLI commands) a broken file
    raises :class:`ProfileError` (exit 1) naming each problem, e.g.
    ``profile.yaml: policies.followup_after_days: expected a whole number of at least 1``.
    """
    profile, problems = read_profile(paths)
    if problems and (strict if strict is not None else _strict_reads.get()):
        more = f" (and {len(problems) - 1} more problem(s))" if len(problems) > 1 else ""
        raise ProfileError(f"{problems[0]}{more}. {_FIX_HINT}", details=problems)
    return profile


def _set_value(profile: dict[str, Any], key: str, value: Any) -> None:
    node = profile
    parts = key.split(".")
    for part in parts[:-1]:
        node = node[part]
    node[parts[-1]] = value


def _sanitized(raw: dict[str, Any]) -> dict[str, Any]:
    """Merged profile in which every invalid value is replaced by its default (never a wrong type)."""
    merged = merge_defaults({k: v for k, v in raw.items() if k in DEFAULT_PROFILE})
    for section, default in DEFAULT_PROFILE.items():
        if isinstance(default, dict) and not isinstance(merged.get(section), dict):
            merged[section] = copy.deepcopy(default)
    for key, kind in TYPES.items():
        if _check_type(key, get_value(merged, key), kind):
            _set_value(merged, key, copy.deepcopy(get_value(DEFAULT_PROFILE, key)))
    for key, allowed in ENUMS.items():
        if get_value(merged, key) not in allowed:
            _set_value(merged, key, get_value(DEFAULT_PROFILE, key))
    market = merged["market"]
    modes = [m for m in market["work_modes"] if m in WORK_MODES]
    market["work_modes"] = modes or list(DEFAULT_PROFILE["market"]["work_modes"])
    candidate = merged["candidate"]
    if candidate["timezone"] and not is_valid_timezone(candidate["timezone"]):
        candidate["timezone"] = ""
    comp = merged["compensation"]
    if comp["currency"] and not re.fullmatch(r"[A-Z]{3}", comp["currency"].strip().upper()):
        comp["currency"] = ""
    comp["fx_rates"] = {
        code: rate for code, rate in comp["fx_rates"].items() if re.fullmatch(r"[A-Z]{3}", str(code)) and _is_number(rate) and rate > 0
    }
    merged["exclusions"] = [item for item in merged["exclusions"] if isinstance(item, str) and item.strip()]
    return merged


def get_value(profile: dict[str, Any], key: str) -> Any:
    node: Any = profile
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            raise ProfileError(f"Unknown profile key '{key}'")
        node = node[part]
    return node


def policies(profile: dict[str, Any]) -> dict[str, Any]:
    return {**DEFAULT_PROFILE["policies"], **(profile.get("policies") or {})}


def company_limit(profile: dict[str, Any]) -> int | None:
    return policies(profile).get("max_open_applications_per_company")


def min_grade(profile: dict[str, Any]) -> str:
    value = policies(profile).get("min_grade_to_apply") or "B"
    return value if value in ("A", "B", "C") else "B"


def reapply_cooldown_days(profile: dict[str, Any]) -> int | None:
    return policies(profile).get("reapply_cooldown_days")


def compensation(profile: dict[str, Any]) -> tuple[str | None, dict[str, float]]:
    comp = profile.get("compensation") or {}
    currency = (comp.get("currency") or "").strip().upper() or None
    rates = {str(k).upper(): float(v) for k, v in (comp.get("fx_rates") or {}).items() if _is_number(v)}
    return currency, rates


# -------------------------------------------------------------------- validation


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _check_type(key: str, value: Any, kind: str) -> str | None:
    if kind == "any":
        return None
    if kind == "str" and not isinstance(value, str):
        return f"{key}: expected text"
    if kind == "bool" and not isinstance(value, bool):
        return f"{key}: expected true or false"
    if kind == "list" and not isinstance(value, list):
        return f"{key}: expected a list"
    if kind == "dict" and not isinstance(value, dict):
        return f"{key}: expected a mapping"
    if kind.startswith("int+"):
        if value is None and kind.endswith("?"):
            return None
        if not (isinstance(value, int) and not isinstance(value, bool) and value >= 1):
            return f"{key}: expected a whole number of at least 1" + (" (or null)" if kind.endswith("?") else "")
    if kind == "int0?" and value is not None and not (isinstance(value, int) and not isinstance(value, bool) and value >= 0):
        return f"{key}: expected a whole number of at least 0 (or null)"
    if kind == "num?" and value is not None and not (_is_number(value) and value >= 0):
        return f"{key}: expected a non-negative number or null"
    return None


def validate_profile(data: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Return (errors, warnings) for a raw profile document."""
    errors: list[str] = []
    warnings: list[str] = []
    for key in data:
        if key not in DEFAULT_PROFILE:
            errors.append(f"unknown top-level key '{key}' (allowed: {', '.join(DEFAULT_PROFILE)})")
    version = data.get("schema_version", SCHEMA_VERSION)
    if version != SCHEMA_VERSION:
        errors.append(f"schema_version: expected {SCHEMA_VERSION}, found {version!r}")
    for section, default in DEFAULT_PROFILE.items():
        if section not in data or not isinstance(default, dict):
            continue
        if section == "standard_answers":  # free map of user-confirmed answers
            if not isinstance(data[section], dict):
                errors.append("standard_answers: expected a mapping (question key -> answer)")
            continue
        value = data[section]
        if not isinstance(value, dict):
            errors.append(f"{section}: expected a mapping")
            continue
        for sub in value:
            if sub not in default:
                warnings.append(f"{section}.{sub}: unknown key (ignored)")
    merged = merge_defaults({k: v for k, v in data.items() if k in DEFAULT_PROFILE})
    for key, kind in TYPES.items():
        try:
            value = get_value(merged, key)
        except ProfileError:
            continue
        problem = _check_type(key, value, kind)
        if problem:
            errors.append(problem)
    for key, allowed in ENUMS.items():
        value = get_value(merged, key)
        if isinstance(value, str) and value not in allowed:
            errors.append(f"{key}: '{value}' is not allowed (use one of: {', '.join(allowed)})")
    modes = get_value(merged, "market.work_modes")
    if isinstance(modes, list):
        bad = [m for m in modes if m not in WORK_MODES]
        if bad:
            errors.append(f"market.work_modes: unknown value(s) {bad} (use: {', '.join(WORK_MODES)})")
    tz = get_value(merged, "candidate.timezone")
    if isinstance(tz, str) and tz and not is_valid_timezone(tz):
        errors.append(f"candidate.timezone: unknown time zone '{tz}' (use an IANA name such as Europe/Berlin)")
    currency = get_value(merged, "compensation.currency")
    if isinstance(currency, str) and currency and not re.fullmatch(r"[A-Z]{3}", currency.strip().upper()):
        errors.append("compensation.currency: use a 3-letter ISO 4217 code such as EUR or USD")
    rates = get_value(merged, "compensation.fx_rates")
    if isinstance(rates, dict):
        for code, rate in rates.items():
            if not re.fullmatch(r"[A-Z]{3}", str(code)):
                errors.append(f"compensation.fx_rates: '{code}' must be a 3-letter upper-case currency code")
            if not (_is_number(rate) and rate > 0):
                errors.append(f"compensation.fx_rates.{code}: rate must be a positive number")
    exclusions = merged.get("exclusions")
    if isinstance(exclusions, list) and any(not isinstance(item, str) or not item.strip() for item in exclusions):
        errors.append("exclusions: every entry must be non-empty text")
    return errors, warnings


def validate_file(paths: DataPaths) -> tuple[list[str], list[str]]:
    if not paths.profile_file.is_file():
        return [f"{paths.profile_file} does not exist (run `ajs init`)"], []
    try:
        data = read_raw(paths)
    except ProfileError as exc:
        return [exc.message], []
    return validate_profile(data)


# ---------------------------------------------------------------------- autonomy

AUTONOMY_LEVELS = ("prepare_only", "fill_forms", "submit_with_approval")
AUTONOMY_CHANGE_VIA = ("cli", "api", "agent", "dashboard")


def _autonomy_rank(value: Any) -> int:
    return AUTONOMY_LEVELS.index(value) if value in AUTONOMY_LEVELS else 0


def _autonomy_of(data: dict[str, Any]) -> Any:
    return merge_defaults({k: v for k, v in data.items() if k in DEFAULT_PROFILE})["policies"].get("autonomy")


def guard_autonomy(before: dict[str, Any], after: dict[str, Any], *, via: str) -> None:
    """Autonomy may be raised only by the user in the dashboard settings; anything may lower it."""
    old, new = _autonomy_of(before), _autonomy_of(after)
    if _autonomy_rank(new) > _autonomy_rank(old) and via != "dashboard":
        raise PolicyBlocked(
            f"policies.autonomy can only be lowered here ({old} -> {new} is a raise). "
            "Raising how much the assistant may do is your decision: change it yourself in the dashboard settings. "
            "Nothing was written."
        )


def set_autonomy(paths: DataPaths, level: str, *, via: str) -> str:
    """Change ``policies.autonomy``. Raising it is allowed only when ``via == "dashboard"``."""
    if via not in AUTONOMY_CHANGE_VIA:
        raise ProfileError(f"via must be one of: {', '.join(AUTONOMY_CHANGE_VIA)}")
    if level not in AUTONOMY_LEVELS:
        raise ProfileError(f"policies.autonomy: '{level}' is not allowed (use one of: {', '.join(AUTONOMY_LEVELS)})")
    before = read_raw(paths)
    after = copy.deepcopy(before)
    policies_node = after.setdefault("policies", {})
    if not isinstance(policies_node, dict):
        raise ProfileError("policies: expected a mapping")
    policies_node["autonomy"] = level
    guard_autonomy(before, after, via=via)
    _write(paths, after)
    return level


# ----------------------------------------------------------------------- writing


def _write(paths: DataPaths, data: dict[str, Any]) -> None:
    errors, _ = validate_profile(data)
    if errors:
        raise ProfileError("The profile would become invalid; nothing was written.", details=errors)
    paths.profile_dir.mkdir(parents=True, exist_ok=True)
    tmp = paths.profile_file.with_suffix(".yaml.tmp")
    tmp.write_text(
        "# Candidate profile: preferences and policies. Edit with `ajs profile set KEY VALUE`\n"
        "# or by hand, then run `ajs profile validate`.\n"
        + yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False),
        encoding="utf-8",
    )
    tmp.replace(paths.profile_file)
    _cache.pop(paths.profile_file, None)


def parse_value(raw: str) -> Any:
    try:
        return yaml.safe_load(raw) if raw.strip() else ""
    except yaml.YAMLError as exc:
        raise ProfileError(f"Cannot parse value {raw!r}: {exc}") from exc


def set_value(paths: DataPaths, key: str, raw: str | Any, *, parse: bool = True, via: str = "cli") -> Any:
    """Set a dotted key. ``policies.autonomy`` can only be lowered unless ``via == "dashboard"``."""
    if not KEY_RE.match(key):
        raise ProfileError(f"Invalid key '{key}' (use dotted names such as policies.followup_after_days)")
    value = parse_value(raw) if parse and isinstance(raw, str) else raw
    before = read_raw(paths)
    data = copy.deepcopy(before)
    parts = key.split(".")
    if parts[0] not in DEFAULT_PROFILE:
        raise ProfileError(f"Unknown profile section '{parts[0]}' (allowed: {', '.join(DEFAULT_PROFILE)})")
    node = data
    for part in parts[:-1]:
        child = node.get(part)
        if child is None:
            child = {}
            node[part] = child
        if not isinstance(child, dict):
            raise ProfileError(f"'{part}' in '{key}' is not a mapping")
        node = child
    node[parts[-1]] = value
    guard_autonomy(before, data, via=via)
    _write(paths, data)
    return value


def unset_value(paths: DataPaths, key: str, *, via: str = "cli") -> None:
    before = read_raw(paths)
    data = copy.deepcopy(before)
    parts = key.split(".")
    node: Any = data
    for part in parts[:-1]:
        node = node.get(part) if isinstance(node, dict) else None
    if not isinstance(node, dict) or parts[-1] not in node:
        raise ProfileError(f"'{key}' is not set in the profile")
    del node[parts[-1]]
    guard_autonomy(before, data, via=via)
    _write(paths, data)


def skeleton_text() -> str:
    if PROFILE_SKELETON.is_file():
        return PROFILE_SKELETON.read_text(encoding="utf-8")
    return yaml.safe_dump(DEFAULT_PROFILE, sort_keys=False)


def write_skeleton(paths: DataPaths) -> bool:
    """Create profile.yaml from the skeleton. Never overwrites. Returns True when created."""
    if paths.profile_file.exists():
        return False
    paths.profile_dir.mkdir(parents=True, exist_ok=True)
    paths.profile_file.write_text(skeleton_text(), encoding="utf-8")
    return True
