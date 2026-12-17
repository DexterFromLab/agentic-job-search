"""`ajs salary normalize`: monthly equivalent in your currency (period and exchange rate only)."""

from __future__ import annotations

import argparse
from typing import Any

from ._common import add_parser, emit, fail, get_paths, group, load_profile_for


def register(subparsers: Any) -> None:
    actions = group(subparsers, "salary", "salary helpers (no taxes, no network)")
    norm = add_parser(actions, "normalize", help="convert an amount to a monthly amount in your currency")
    norm.add_argument("--amount", type=float, required=True)
    norm.add_argument("--period", default="month", help="hour, day, month or year")
    norm.add_argument("--currency", help="currency of the amount (default: your profile currency)")
    norm.add_argument("--to", help="target currency (default: profile.compensation.currency)")
    norm.set_defaults(func=run_normalize)


def run_normalize(args: argparse.Namespace) -> int:
    from ..services.profile import compensation
    from ..services.salary import PERIOD_FACTORS, normalize

    if args.period not in PERIOD_FACTORS:
        fail(f"--period must be one of: {', '.join(PERIOD_FACTORS)}")
    profile_currency, rates = compensation(load_profile_for(get_paths()))
    target = (args.to or profile_currency or "").upper() or None
    currency = (args.currency or "").upper() or None
    result = normalize(args.amount, args.period, currency, target, rates)
    if result["monthly"] is None:
        fail(result["note"] + ". Add it with e.g. `ajs profile set compensation.fx_rates.%s 1.0`." % (currency or "XXX"))
    emit(args, result, lambda: f"{args.amount:g} {result['currency'] or ''}/{args.period} ≈ {result['monthly']:,.2f} {result['monthly_currency'] or ''}/month"
         f" ({result['yearly']:,.0f} per year; taxes not included)")
    return 0
