"""Small statistics helpers: rates, Wilson score intervals, medians, readable percentages."""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable
from typing import Any

Z95 = 1.959963984540054


def rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def wilson_interval(successes: int, n: int, z: float = Z95) -> tuple[float, float] | None:
    """Wilson score interval for a proportion (95 % by default). ``None`` when n == 0.

    Better than the normal approximation for small n and for rates near 0 or 1, which is
    exactly the situation of a job search (tens of applications, few replies).
    """
    if n <= 0:
        return None
    if not 0 <= successes <= n:
        raise ValueError("successes must be between 0 and n")
    p = successes / n
    z2 = z * z
    denominator = 1 + z2 / n
    centre = (p + z2 / (2 * n)) / denominator
    half = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denominator
    return round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)


def share(part: int, whole: int) -> dict[str, Any]:
    ci = wilson_interval(part, whole)
    return {"count": part, "rate": rate(part, whole), "ci95": list(ci) if ci else None}


def median(values: Iterable[float]) -> float | None:
    data = [v for v in values if v is not None]
    return round(statistics.median(data), 1) if data else None


def pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.0f}%"


def interval_text(ci: list[float] | tuple[float, float] | None) -> str:
    return "-" if not ci else f"{ci[0] * 100:.0f}-{ci[1] * 100:.0f}%"
