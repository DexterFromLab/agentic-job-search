"""Sorting of the offer list on /offers (publication date, date added, salary, grade)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

SORT_OPTIONS: dict[str, str] = {
    "posted_desc": "Published: newest first",
    "posted_asc": "Published: oldest first",
    "found_desc": "Added: newest first",
    "found_asc": "Added: oldest first",
    "salary_max_desc": "Salary (up to): highest first",
    "salary_max_asc": "Salary (up to): lowest first",
    "salary_min_desc": "Salary (from): highest first",
    "salary_min_asc": "Salary (from): lowest first",
    "grade": "Match: best first",
}
DEFAULT_SORT = "posted_desc"
_LEGACY = {"found": "found_desc", "salary": "salary_max_desc", "score": "grade"}
_SPECS: dict[str, tuple[str, bool]] = {
    "posted_desc": ("posted", True),
    "posted_asc": ("posted", False),
    "found_desc": ("found", True),
    "found_asc": ("found", False),
    "salary_max_desc": ("max", True),
    "salary_max_asc": ("max", False),
    "salary_min_desc": ("min", True),
    "salary_min_asc": ("min", False),
    "grade": ("grade", True),
}
# Higher is better: A > B > C > X.
_GRADE_RANK = {"A": 4, "B": 3, "C": 2, "X": 1}


def normalize_sort(value: str | None) -> str:
    value = _LEGACY.get(value or "", value or "")
    return value if value in SORT_OPTIONS else DEFAULT_SORT


def _timestamp(value: Any) -> float | None:
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.timestamp()


def _value(brief: dict[str, Any], field: str) -> float | None:
    if field == "posted":  # no publication date -> date added
        posted = _timestamp(brief.get("posted_at"))
        return posted if posted is not None else _timestamp(brief.get("found_at"))
    if field == "found":
        return _timestamp(brief.get("found_at"))
    if field == "grade":
        rank = _GRADE_RANK.get(brief.get("latest_grade") or "")
        if rank is None:
            return None
        # Grade first, then score (0-100) as a tie-breaker.
        return rank * 1000 + float(brief.get("latest_score") or 0)
    low, high = brief.get("salary_monthly_min"), brief.get("salary_monthly_max")
    if field == "max":  # "from X" with no upper bound counts with its lower bound
        return high if high is not None else low
    return low if low is not None else high


def sort_briefs(briefs: list[dict[str, Any]], sort: str | None) -> list[dict[str, Any]]:
    """Stable sort; offers without a value (e.g. no salary) always go last."""
    field, descending = _SPECS[normalize_sort(sort)]

    def key(brief: dict[str, Any]) -> tuple[bool, float]:
        value = _value(brief, field)
        if value is None:
            return (True, 0.0)
        return (False, -value if descending else value)

    return sorted(briefs, key=key)


def header_links(filters: dict[str, Any], current: str) -> dict[str, dict[str, str]]:
    """Links in the table header: a click flips the direction, other filters stay."""
    base = {k: v for k, v in filters.items() if v and k != "sort"}

    def link(sort: str) -> str:
        return "/offers?" + urlencode({**base, "sort": sort})

    result: dict[str, dict[str, str]] = {}
    for column, prefix in (("salary", "salary_max"), ("posted", "posted"), ("found", "found")):
        desc, asc = f"{prefix}_desc", f"{prefix}_asc"
        arrow = "▼" if current == desc else "▲" if current == asc else ""
        result[column] = {"url": link(asc if current == desc else desc), "arrow": arrow}
    if current.startswith("salary_min"):
        result["salary"]["arrow"] = "from " + ("▼" if current.endswith("desc") else "▲")
    return result
