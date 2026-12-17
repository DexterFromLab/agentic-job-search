"""Reply rates by segment (country, work mode, source, grade, CV version ...), with uncertainty.

Every row carries its count, rate and a 95 % Wilson interval. Rows with fewer than
``small_n`` applications are marked "too small to compare". A segment with at least
``downgrade_n`` applications and no reply at all (in mature cohorts) gets a note that it
may deserve lower priority: a signal, not proof (methodology R17).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from ..labels import label
from .data import AppRecord
from .stats import rate, wilson_interval

SMALL_N = 10
DOWNGRADE_N = 15

# name -> (description, vocabulary kind for labels or None)
DIMENSIONS: dict[str, tuple[str, str | None]] = {
    "country": ("Country of the job (or of the employer's headquarters)", None),
    "remote_mode": ("Work mode stated in the offer", "remote_mode"),
    "seniority": ("Seniority stated in the offer", "seniority"),
    "title_level": ("Level words in the job title", None),
    "source": ("Where the offer was found", "source"),
    "company_size": ("Company size", "size_bucket"),
    "company_type": ("Company type", "company_type"),
    "grade": ("Fit grade from the evaluation", "grade"),
    "cv_variant": ("CV version sent", None),
    "cv_track": ("CV track chosen in the evaluation", None),
    "language": ("Language of the posting", None),
    "channel": ("How the application was sent", "channel"),
}
DEFAULT_DIMENSIONS = (
    "country", "remote_mode", "seniority", "title_level", "source", "company_size", "company_type", "grade",
    "cv_variant", "language",
)


def check_dimensions(names: Iterable[str]) -> list[str]:
    chosen = [n.strip() for n in names if n and n.strip()]
    unknown = [n for n in chosen if n not in DIMENSIONS]
    if unknown:
        raise ValueError(f"unknown segment(s): {', '.join(unknown)} (available: {', '.join(DIMENSIONS)})")
    return chosen


def segment_table(
    records: list[AppRecord], dimension: str, *, small_n: int = SMALL_N, downgrade_n: int = DOWNGRADE_N
) -> dict[str, Any]:
    description, kind = DIMENSIONS[dimension]
    groups: dict[str | None, list[AppRecord]] = defaultdict(list)
    for record in records:
        groups[record.attrs.get(dimension)].append(record)
    rows = []
    for key, items in groups.items():
        n = len(items)
        responded = sum(r.responded for r in items)
        positive = sum(r.outcome == "positive" for r in items)
        response_ci = wilson_interval(responded, n)
        positive_ci = wilson_interval(positive, n)
        note = None
        if n < small_n:
            note = "too small to compare"
        elif n >= downgrade_n and responded == 0:
            note = f"no reply from {n} mature applications: consider lowering its priority (a signal, not proof)"
        rows.append(
            {
                "key": key,
                "label": "not given" if key is None else (label(kind, key) if kind else str(key)),
                "n": n,
                "responded": responded,
                "response_rate": rate(responded, n),
                "response_ci95": list(response_ci) if response_ci else None,
                "positive": positive,
                "positive_rate": rate(positive, n),
                "positive_ci95": list(positive_ci) if positive_ci else None,
                "rejected": sum(r.outcome == "rejected" for r in items),
                "silent": sum(r.outcome == "silent" for r in items),
                "too_small": n < small_n,
                "note": note,
            }
        )
    rows.sort(key=lambda r: (-r["n"], r["label"]))
    comparable = [r for r in rows if not r["too_small"]]
    return {
        "dimension": dimension,
        "description": description,
        "rows": rows,
        "comparable_segments": len(comparable),
        "comparison_possible": len(comparable) >= 2,
    }


def segment_report(
    records: list[AppRecord],
    dimensions: Iterable[str] = DEFAULT_DIMENSIONS,
    *,
    small_n: int = SMALL_N,
    downgrade_n: int = DOWNGRADE_N,
) -> dict[str, Any]:
    names = check_dimensions(dimensions)
    return {
        "population": len(records),
        "small_n": small_n,
        "downgrade_n": downgrade_n,
        "tables": [segment_table(records, name, small_n=small_n, downgrade_n=downgrade_n) for name in names],
    }
