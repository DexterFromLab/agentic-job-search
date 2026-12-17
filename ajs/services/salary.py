"""Salary normalization to a monthly amount in the candidate's currency.

Only the period (hour/day/year -> month) and the currency are converted; net/gross,
social security and taxes stay as published. Exchange rates come from
``profile.compensation.fx_rates`` (units of the profile currency per 1 unit of the
foreign currency). There is no network access: a missing rate gives ``None``.

A missing period is never assumed to be a month. When the posting states no period,
:func:`infer_period` tells an hourly rate from a monthly or a yearly salary by the size
of the amounts, and only when exactly one reading is plausible for the currency (190 PLN
is an hourly rate; 15 000 EUR could be a month or a year, so it stays unknown). The
inferred period is stored in ``offers.salary_period_inferred`` so it can be shown as an
inference; an unknown period leaves the monthly values empty.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from ..models import Offer

HOURS_PER_MONTH = 168.0
DAYS_PER_MONTH = 21.0

PERIOD_FACTORS: dict[str, float] = {
    "hour": HOURS_PER_MONTH,
    "day": DAYS_PER_MONTH,
    "month": 1.0,
    "year": 1.0 / 12.0,
}

# Rough units of each currency per 1 EUR. Used only to judge the size of an amount whose
# period is not stated, never to convert (conversion needs compensation.fx_rates).
# Currencies not listed here get no inference: their period stays unknown.
SIZE_SCALE: dict[str, float] = {
    "EUR": 1.0, "USD": 1.1, "GBP": 0.85, "CHF": 0.95, "PLN": 4.3, "CZK": 25.0, "HUF": 400.0, "RON": 5.0,
    "BGN": 2.0, "SEK": 11.5, "NOK": 11.5, "DKK": 7.5, "ISK": 150.0, "CAD": 1.5, "AUD": 1.65, "NZD": 1.8,
    "JPY": 160.0, "INR": 92.0, "SGD": 1.45, "HKD": 8.5,
}
# Plausible amounts per period, in EUR-equivalent. Days are never inferred (a day rate
# overlaps both an hourly rate and a monthly salary). Overlaps and gaps mean "unknown".
PLAUSIBLE_EUR: dict[str, tuple[float, float]] = {
    "hour": (5.0, 250.0),
    "month": (700.0, 25_000.0),
    "year": (12_000.0, 600_000.0),
}


def infer_period(amounts: Iterable[float | None], currency: str | None) -> str | None:
    """``hour``, ``month`` or ``year`` when the amounts fit exactly one of them, else ``None``."""
    scale = SIZE_SCALE.get((currency or "").strip().upper())
    values = [float(a) for a in amounts if a is not None]
    if scale is None or not values or any(v <= 0 for v in values):
        return None
    candidates = set(PLAUSIBLE_EUR)
    for value in values:
        in_eur = value / scale
        candidates &= {period for period, (low, high) in PLAUSIBLE_EUR.items() if low <= in_eur <= high}
    return candidates.pop() if len(candidates) == 1 else None


def monthly_amount(
    amount: float | None,
    currency: str | None,
    period: str | None,
    target_currency: str | None,
    rates: Mapping[str, float],
) -> float | None:
    """Monthly equivalent of ``amount`` in ``target_currency``.

    ``period`` missing gives ``None`` (unknown, never assumed). ``currency`` missing means
    the target currency. Without a target currency the amount stays in its own currency.
    """
    if amount is None or period is None:
        return None
    factor = PERIOD_FACTORS.get(period)
    if factor is None:
        return None
    target = (target_currency or "").upper() or None
    code = (currency or "").upper() or target
    if target is None or code is None or code == target:
        rate = 1.0
    else:
        found = {k.upper(): v for k, v in rates.items()}.get(code)
        if found is None:
            return None
        rate = float(found)
    return round(float(amount) * factor * rate, 2)


def normalize(amount: float, period: str, currency: str | None, target: str | None, rates: Mapping[str, float]) -> dict[str, Any]:
    monthly = monthly_amount(amount, currency, period, target, rates)
    return {
        "amount": amount,
        "period": period,
        "currency": (currency or target or "").upper() or None,
        "monthly": monthly,
        "monthly_currency": (target or currency or "").upper() or None,
        "yearly": round(monthly * 12, 2) if monthly is not None else None,
        "note": None if monthly is not None else f"No exchange rate for {currency} in profile.compensation.fx_rates",
    }


def apply_salary(offer: Offer, target_currency: str | None, rates: Mapping[str, float]) -> None:
    has_amount = offer.salary_min is not None or offer.salary_max is not None
    inferred = None
    if offer.salary_period is None and has_amount:
        inferred = infer_period((offer.salary_min, offer.salary_max), offer.salary_currency or target_currency)
    offer.salary_period_inferred = inferred
    period = offer.salary_period or inferred
    offer.salary_monthly_min = monthly_amount(offer.salary_min, offer.salary_currency, period, target_currency, rates)
    offer.salary_monthly_max = monthly_amount(offer.salary_max, offer.salary_currency, period, target_currency, rates)
    has_value = offer.salary_monthly_min is not None or offer.salary_monthly_max is not None
    target = (target_currency or "").upper() or None
    offer.salary_monthly_currency = (target or offer.salary_currency) if has_value else None


def salary_period_state(offer: Offer) -> str | None:
    """``stated``, ``inferred`` or ``unknown`` for an offer with an amount; ``None`` without one."""
    if offer.salary_min is None and offer.salary_max is None:
        return None
    if offer.salary_period:
        return "stated"
    return "inferred" if offer.salary_period_inferred else "unknown"


def compare_with_minimum(offer: Offer, profile: Mapping[str, Any]) -> dict[str, Any]:
    """Compare the offer's monthly maximum with ``compensation.minimum_monthly``.

    Compared only in the profile currency, with a stated or inferred period. Otherwise the
    result says why it cannot be compared, and ``below_minimum`` is False.
    """
    comp = profile.get("compensation") or {}
    minimum = comp.get("minimum_monthly")
    currency = (comp.get("currency") or "").strip().upper() or None
    state = salary_period_state(offer)
    result: dict[str, Any] = {"below_minimum": False, "salary_period": state, "salary_note": None}
    if state is None:
        return result
    if state == "unknown":
        result["salary_note"] = "salary period not stated: not compared with your minimum"
        return result
    if state == "inferred":
        result["salary_note"] = f"period not stated; read as per {offer.salary_period_inferred} from the amounts"
    if minimum is None:
        return result
    if currency is None:
        result["salary_note"] = "cannot compare: compensation.currency is not set in the profile"
        return result
    monthly_currency = (offer.salary_monthly_currency or "").upper() or None
    if offer.salary_monthly_max is None or monthly_currency != currency:
        shown = monthly_currency or (offer.salary_currency or "").upper() or "an unnamed currency"
        result["salary_note"] = (
            f"cannot compare: the salary is in {shown}, your minimum in {currency} "
            f"(an exchange rate in compensation.fx_rates is needed)"
        )
        return result
    result["below_minimum"] = offer.salary_monthly_max < float(minimum)
    return result
