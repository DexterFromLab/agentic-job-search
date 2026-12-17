"""Funnel of sent applications: replies, positive outcomes, rejections, silence, timing."""

from __future__ import annotations

from collections import Counter
from typing import Any

from ..services.applications import FUNNEL_STAGES, STAGE_RANK
from .data import OUTCOMES, AppRecord
from .stats import median, share


def summarize(records: list[AppRecord], *, within_days: int = 7) -> dict[str, Any]:
    """Funnel numbers for ``records`` (already filtered: sent applications of one population).

    ``answered_within`` counts only applications at least ``within_days`` old: a younger
    one could still be answered within the window, so it is not in the denominator.
    """
    n = len(records)
    outcomes = Counter(r.outcome for r in records)
    timings = [r.days_to_first_response for r in records if r.days_to_first_response is not None]
    eligible = [r for r in records if r.age_days >= within_days]
    answered = sum(
        1 for r in eligible if r.days_to_first_response is not None and r.days_to_first_response <= within_days
    )
    return {
        "sent": n,
        "responded": share(sum(r.responded for r in records), n),
        "outcomes": {name: share(outcomes.get(name, 0), n) for name in OUTCOMES},
        "rejected_any_stage": sum(r.rejected for r in records),
        "withdrawn": sum(r.status == "withdrawn" for r in records),
        "ghosted_status": sum(r.status == "ghosted" for r in records),
        "median_days_to_first_response": median(timings),
        "responses_with_timing": len(timings),
        "answered_within": {"days": within_days, "eligible": len(eligible), **share(answered, len(eligible))},
        "stages": [
            {"stage": key, "label": label, "count": sum(1 for r in records if r.stage >= STAGE_RANK[key])}
            for key, label in FUNNEL_STAGES
        ],
    }
