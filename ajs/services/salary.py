"""Salary normalization to a monthly amount in the candidate's currency.

Only the period (hour/day/year -> month) and the currency are converted; net/gross,
social security and taxes stay as published. Exchange rates come from
``profile.compensation.fx_rates`` (units of the profile currency per 1 unit of the
foreign currency). There is no network access: a missing rate gives ``None``.
"""

from __future__ import annotations

from collections.abc import Mapping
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


def monthly_amount(
    amount: float | None,
    currency: str | None,
    period: str | None,
    target_currency: str | None,
    rates: Mapping[str, float],
) -> float | None:
    """Monthly equivalent of ``amount`` in ``target_currency``.

    ``currency`` missing means the target currency; ``period`` missing means month.
    """
    if amount is None:
        return None
    factor = PERIOD_FACTORS.get(period or "month")
    if factor is None:
        return None
    target = (target_currency or "").upper() or None
    code = (currency or "").upper() or target
    if code is None:
        rate = 1.0  # neither the offer nor the profile names a currency: amounts are taken as-is
    elif code == target or target is None and not rates:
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
    offer.salary_monthly_min = monthly_amount(offer.salary_min, offer.salary_currency, offer.salary_period, target_currency, rates)
    offer.salary_monthly_max = monthly_amount(offer.salary_max, offer.salary_currency, offer.salary_period, target_currency, rates)
    has_value = offer.salary_monthly_min is not None or offer.salary_monthly_max is not None
    offer.salary_monthly_currency = (target_currency or offer.salary_currency) if has_value else None
