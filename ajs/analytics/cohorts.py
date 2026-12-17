"""Cohorts of applications by send date, and which of them are old enough to judge.

A cohort is every application sent within one window of ``cohort_days`` days (7 = ISO
weeks, Monday to Sunday, in the user's time zone). A cohort is *mature* when even its
newest possible application is at least ``min_age_days`` old; only mature cohorts count
toward rates, because silence from a recent application is not an answer yet.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any

from ..timeutil import local_tz, to_local
from .data import AppRecord
from .stats import median, rate

ANCHOR = date(2000, 1, 3)  # a Monday: 7-day cohorts are ISO weeks


def cohort_bounds(day: date, cohort_days: int = 7) -> tuple[date, date]:
    """(first day, day after the last day) of the cohort containing ``day``."""
    if cohort_days < 1:
        raise ValueError("cohort_days must be at least 1")
    index = (day - ANCHOR).days // cohort_days
    start = ANCHOR + timedelta(days=index * cohort_days)
    return start, start + timedelta(days=cohort_days)


def cohort_label(start: date, cohort_days: int = 7) -> str:
    if cohort_days == 7:
        iso = start.isocalendar()
        return f"{iso.year}-W{iso.week:02d}"
    last = start + timedelta(days=cohort_days - 1)
    return start.isoformat() if cohort_days == 1 else f"{start.isoformat()}..{last.isoformat()}"


def is_mature(end: date, now: datetime, min_age_days: int) -> bool:
    cohort_end = datetime.combine(end, time(0), tzinfo=local_tz())
    return cohort_end <= to_local(now) - timedelta(days=min_age_days)


def split_mature(
    records: list[AppRecord], *, now: datetime, cohort_days: int = 7, min_age_days: int = 14
) -> tuple[list[AppRecord], list[AppRecord]]:
    """(records in mature cohorts, records in cohorts that are still too young)."""
    mature, young = [], []
    for record in records:
        _, end = cohort_bounds(record.applied_at.date(), cohort_days)
        (mature if is_mature(end, now, min_age_days) else young).append(record)
    return mature, young


def build_cohorts(
    records: list[AppRecord], *, now: datetime, cohort_days: int = 7, min_age_days: int = 14
) -> list[dict[str, Any]]:
    groups: dict[date, list[AppRecord]] = defaultdict(list)
    for record in records:
        groups[cohort_bounds(record.applied_at.date(), cohort_days)[0]].append(record)
    rows = []
    for start in sorted(groups):
        items = groups[start]
        end = start + timedelta(days=cohort_days)
        n = len(items)
        responded = sum(r.responded for r in items)
        positive = sum(r.outcome == "positive" for r in items)
        rows.append(
            {
                "cohort": cohort_label(start, cohort_days),
                "start": start.isoformat(),
                "end": (end - timedelta(days=1)).isoformat(),
                "mature": is_mature(end, now, min_age_days),
                "sent": n,
                "responded": responded,
                "positive": positive,
                "rejected": sum(r.outcome == "rejected" for r in items),
                "silent": sum(r.outcome == "silent" for r in items),
                "response_rate": rate(responded, n),
                "positive_rate": rate(positive, n),
                "median_days_to_first_response": median(
                    r.days_to_first_response for r in items if r.days_to_first_response is not None
                ),
            }
        )
    return rows
