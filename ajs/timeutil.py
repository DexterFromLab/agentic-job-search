"""Time handling.

Conventions:
- the database stores timezone-aware datetimes in UTC (SQLModel ``UTCDateTime``),
- the API and the dashboard show them in the user's local time zone, with offset,
- a datetime without a zone on input (``2026-11-25T10:00`` or ``2026-11-25``) is
  interpreted as local time.

The local time zone is resolved in this order: ``$AJS_TZ``, the value configured at
start-up from ``profile.candidate.timezone`` (:func:`configure_timezone`), ``$TZ``,
the system zone (``/etc/localtime``), UTC.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timezone, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo

_configured: str | None = None


def is_valid_timezone(name: str | None) -> bool:
    if not name:
        return False
    try:
        ZoneInfo(name)
    except Exception:  # ZoneInfoNotFoundError, ValueError for malformed keys
        return False
    return True


def configure_timezone(name: str | None) -> None:
    """Use ``name`` (IANA, e.g. ``Europe/Berlin``) as the local zone; ignored when invalid."""
    global _configured
    _configured = name if is_valid_timezone(name) else None


def _system_zone_name() -> str | None:
    tz_env = os.environ.get("TZ", "").lstrip(":")
    if is_valid_timezone(tz_env):
        return tz_env
    localtime = Path("/etc/localtime")
    try:
        target = str(localtime.resolve())
    except OSError:
        return None
    marker = "zoneinfo/"
    if marker in target:
        candidate = target.split(marker, 1)[1]
        if is_valid_timezone(candidate):
            return candidate
    return None


def local_tz_name() -> str:
    for candidate in (os.environ.get("AJS_TZ"), _configured, _system_zone_name()):
        if is_valid_timezone(candidate):
            return candidate  # type: ignore[return-value]
    return "UTC"


def local_tz() -> tzinfo:
    return ZoneInfo(local_tz_name())


def now_local() -> datetime:
    return datetime.now(local_tz()).replace(microsecond=0)


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def to_aware(value: datetime) -> datetime:
    """A naive datetime is local time; an aware one is returned unchanged."""
    return value.replace(tzinfo=local_tz()) if value.tzinfo is None else value


def to_local(value: datetime) -> datetime:
    """Any datetime -> local time (aware)."""
    return to_aware(value).astimezone(local_tz())


def parse_datetime(value: str | datetime | date | None) -> datetime | None:
    """Parse ISO text (date or datetime, with or without zone) into an aware datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return to_aware(value)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=local_tz())
    text = str(value).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    return to_aware(parsed)


def tz_diff_hours(name: str | None, at: datetime | None = None) -> float | None:
    """Difference in hours between zone ``name`` and the local zone (positive = later there)."""
    if not name or not is_valid_timezone(name):
        return None
    ref = datetime.now(timezone.utc) if at is None else to_aware(at)
    other = ref.astimezone(ZoneInfo(name)).utcoffset()
    local = ref.astimezone(local_tz()).utcoffset()
    if other is None or local is None:
        return None
    return (other - local).total_seconds() / 3600
