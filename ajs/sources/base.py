"""Shared types and field mapping for the job-board adapters.

Every adapter returns offers in the input format of ``ajs offers add`` (see
``ajs/services/offers.py``). Mapping rules:

- copy only what the board states; leave a field out when it is not stated;
- vocabulary fields (remote_mode, contract_type, seniority, salary_period) are filled
  only from an explicit, unambiguous value ("Full-time" is not a contract type);
- salary only with an explicit currency AND period; the period is never inferred (R7);
- gross/net is never stated by these APIs, so ``salary_basis`` stays empty.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any
from urllib.parse import unquote

from . import http
from .http import BlockedError, FetchError, NotFoundError, SourceError

LIVE_STATUSES = ("live", "expired", "blocked", "unknown")
MAX_TEXT = 30_000
_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]{0,119}$")
_SUBDOMAIN_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9\-]{0,61}[A-Za-z0-9])?$")


@dataclass(frozen=True)
class AtsRef:
    """A job URL resolved to a public job board: which system, which board, which job."""

    kind: str
    board: str
    job_id: str
    region: str | None = None  # lever: "eu"; personio: "de" | "com"


@dataclass
class LiveResult:
    status: str  # live | expired | blocked | unknown
    evidence: str
    http_status: int | None = None
    method: str = "page"  # "api:<kind>" | "page" | "none"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def check_token(token: str, what: str = "board token") -> str:
    """Board tokens are path parts: letters, digits, dot, dash, underscore only."""
    value = (token or "").strip()
    if not _TOKEN_RE.match(value):
        raise ValueError(f"{what} '{token}' is not valid (letters, digits, '.', '-', '_' only)")
    return value


def check_subdomain(token: str, what: str = "board token") -> str:
    """Boards hosted on ``<token>.<system domain>``: one DNS label."""
    value = (token or "").strip()
    if not _SUBDOMAIN_RE.match(value):
        raise ValueError(f"{what} '{token}' is not valid (one subdomain: letters, digits and '-')")
    return value.lower()


def valid_token(token: str, *, subdomain: bool = False) -> str | None:
    try:
        return check_subdomain(unquote(token)) if subdomain else check_token(unquote(token))
    except ValueError:
        return None


def http_url(value: Any) -> str | None:
    text = str(value or "").strip()
    return text if re.match(r"^https?://[^\s/]+", text, re.I) else None


# --------------------------------------------------------- liveness helpers


def api_check(label: str, kind: str, call: Callable[[], Any], is_live: Callable[[Any], bool]) -> LiveResult:
    """Liveness from a single-job API endpoint: 200 with the job -> live, 404/410 -> expired."""
    method = f"api:{kind}"
    try:
        data = call()
    except NotFoundError as exc:
        return LiveResult("expired", f"{label} API: the job is not published any more (HTTP {exc.status or 404})", exc.status or 404, method)
    except BlockedError as exc:
        return LiveResult("blocked", f"{label} API refused access: {exc.message}", exc.status, method)
    except FetchError as exc:
        return LiveResult("unknown", f"{label} API: {exc.message}", exc.status, method)
    if is_live(data):
        return LiveResult("live", f"{label} API: the job is published", 200, method)
    return LiveResult("unknown", f"{label} API answered, but not with this job", 200, method)


def _cached_keys(cache_key: str | None, load_keys: Callable[[], set[str]]) -> set[str]:
    """Board listing keys, loaded once per run (errors are remembered too)."""
    if cache_key is None:
        return load_keys()
    cached = http.RUN_CACHE.get(cache_key)
    if isinstance(cached, SourceError):
        raise cached
    if cached is None:
        try:
            cached = load_keys()
        except SourceError as exc:
            http.RUN_CACHE[cache_key] = exc
            raise
        http.RUN_CACHE[cache_key] = cached
    return cached


def listing_check(
    label: str, kind: str, load_keys: Callable[[], set[str]], job_keys: Iterable[str], *, cache_key: str | None = None
) -> LiveResult | None:
    """Liveness from a board listing. ``None`` = inconclusive (board missing or empty): check the page."""
    method = f"api:{kind}"
    try:
        keys = _cached_keys(cache_key, load_keys)
    except NotFoundError:
        return None
    except BlockedError as exc:
        return LiveResult("blocked", f"{label} board refused access: {exc.message}", exc.status, method)
    except FetchError as exc:
        return LiveResult("unknown", f"{label} board: {exc.message}", exc.status, method)
    if not keys:
        return None
    if set(job_keys) & keys:
        return LiveResult("live", f"listed on the employer's {label} job board", 200, method)
    return LiveResult(
        "expired",
        f"not listed on the employer's {label} job board any more ({len(keys)} other job(s) listed there)",
        200,
        method,
    )


def clean(value: Any) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", str(value)).strip()
    return text or None


def clip(text: str | None, limit: int = MAX_TEXT) -> str | None:
    if not text:
        return None
    return text if len(text) <= limit else text[:limit].rstrip() + " …"


def build_offer(**fields: Any) -> dict[str, Any]:
    """Offer dict without empty fields (unknown stays absent, never guessed)."""
    return {k: v for k, v in fields.items() if v is not None and v != "" and v != []}


def checked_now(now: datetime | None = None) -> datetime:
    return (now or datetime.now(timezone.utc)).replace(microsecond=0)


def live_fields(kind_label: str, now: datetime) -> dict[str, Any]:
    """The board listed the job during this run: that is the liveness evidence."""
    return {
        "live_status": "live",
        "last_checked_at": now.isoformat(),
        "notes": f"Live check {now.date().isoformat()}: listed on the employer's public {kind_label} job board.",
    }


# ------------------------------------------------------------------ dates


def iso_datetime(value: Any) -> str | None:
    """ISO 8601 text from the formats the boards use; None when it cannot be read."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = value / 1000 if value > 10**11 else value  # epoch milliseconds or seconds
        try:
            return datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=0).isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    text = re.sub(r"\s+UTC$", "+00:00", text)
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text).isoformat()
    except ValueError:
        return None


# ---------------------------------------------------------- vocabulary maps


def _key(value: Any) -> str:
    return re.sub(r"[\s_\-]+", "", str(value or "").lower())


_REMOTE = {
    "remote": "remote",
    "fullyremote": "remote",
    "hybrid": "hybrid",
    "onsite": "onsite",
    "inoffice": "onsite",
    "office": "onsite",
}


def remote_mode_from(value: Any) -> str | None:
    return _REMOTE.get(_key(value))


def remote_mode_from_text(text: Any) -> str | None:
    """Work mode stated in a location text such as "Remote (EU)" or "Berlin, hybrid"."""
    low = str(text or "").lower()
    if not low:
        return None
    if re.search(r"\bhybrid\b|\bhybryd", low):
        return "hybrid"
    if re.search(r"\b(?:not|no|non)[\s\-]remote\b", low):
        return None
    if re.search(r"\bremote\b|\bzdaln", low):
        return "remote"
    return None


_CONTRACT = {
    "permanent": "employment",
    "fulltimepermanent": "employment",
    "parttimepermanent": "employment",
    "employee": "employment",
    "contract": "contractor",
    "contractor": "contractor",
    "fulltimecontract": "contractor",
    "freelance": "freelance",
    "freelancer": "freelance",
    "intern": "internship",
    "internship": "internship",
    "fulltimeinternship": "internship",
    "temporary": "fixed_term",
    "temp": "fixed_term",
    "fixedterm": "fixed_term",
    "fulltimetemporary": "fixed_term",
}


def contract_from(value: Any) -> str | None:
    """Contract type from an explicit value; "Full-time"/"Part-time" alone say nothing about it."""
    return _CONTRACT.get(_key(value))


_SENIORITY = {
    "entrylevel": "junior",
    "entry": "junior",
    "junior": "junior",
    "midlevel": "mid",
    "mid": "mid",
    "seniorlevel": "senior",
    "senior": "senior",
    "internship": "intern",
    "intern": "intern",
    "director": "director",
    "manager": "manager",
    "management": "manager",
}


def seniority_from(value: Any) -> str | None:
    """Seniority from an explicit level; vague ones ("Mid-Senior level", "Experienced") stay empty."""
    return _SENIORITY.get(_key(value))


_PERIOD = {
    "hour": "hour",
    "hourly": "hour",
    "perhour": "hour",
    "perhourwage": "hour",
    "1hour": "hour",
    "day": "day",
    "daily": "day",
    "perday": "day",
    "perdaywage": "day",
    "1day": "day",
    "month": "month",
    "monthly": "month",
    "permonth": "month",
    "permonthsalary": "month",
    "1month": "month",
    "year": "year",
    "yearly": "year",
    "annual": "year",
    "annually": "year",
    "peryear": "year",
    "peryearsalary": "year",
    "1year": "year",
}


def period_from(value: Any) -> str | None:
    """Salary period from an explicit unit; anything else (week, one-time, unknown) gives None."""
    return _PERIOD.get(_key(value))


def country_code(value: Any) -> str | None:
    text = str(value or "").strip()
    return text.upper() if re.fullmatch(r"[A-Za-z]{2}", text) else None


def language_code(value: Any) -> str | None:
    text = str(value or "").strip()
    match = re.fullmatch(r"([A-Za-z]{2})(?:[-_][A-Za-z]{2,4})?", text)
    return match.group(1).lower() if match else None


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value).replace(",", "").strip())
    except ValueError:
        return None
    return number if number > 0 else None


def salary_fields(low: Any, high: Any, currency: Any, period: Any) -> dict[str, Any]:
    """Salary fields only when amount, currency and period are all explicit and consistent."""
    code = str(currency or "").strip().upper()
    unit = period_from(period)
    lo, hi = _number(low), _number(high)
    if not re.fullmatch(r"[A-Z]{3}", code) or unit is None or (lo is None and hi is None):
        return {}
    if lo is not None and hi is not None and lo > hi:
        return {}
    return build_offer(salary_min=lo, salary_max=hi, salary_currency=code, salary_period=unit)


def location_text(*parts: Any) -> str | None:
    seen: list[str] = []
    for part in parts:
        text = clean(part)
        if text and text.lower() not in (s.lower() for s in seen):
            seen.append(text)
    return ", ".join(seen) or None
