"""Recruitee public careers site API (``<company>.recruitee.com/api/offers/``, read-only, no key).

Recruitee announced that from 10 February 2027 this endpoint needs a token generated in the employer's
account (header ``X-Careers-Sites-Token``); without it the API answers 401. ``ajs`` never asks for or
stores such tokens: after that date a 401 is reported as "refused" and the offer page is checked instead.

Board token (company subdomain): ``<company>`` in ``<company>.recruitee.com/o/<offer slug>``.
Career sites on the employer's own domain are checked on the page instead.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from . import http
from .base import (
    AtsRef,
    LiveResult,
    build_offer,
    check_subdomain,
    checked_now,
    clean,
    clip,
    contract_from,
    country_code,
    http_url,
    iso_datetime,
    language_code,
    listing_check,
    live_fields,
    location_text,
    salary_fields,
    seniority_from,
)
from .http import FetchError
from .pagetext import html_to_text

KIND = "recruitee"
LABEL = "Recruitee"
NOTES = {
    "endpoint": "GET https://<company>.recruitee.com/api/offers/",
    "board_token": "<company>.recruitee.com/o/<offer slug>",
    "regions": "-",
    "salary": "when the employer publishes it with an explicit period",
    "description": "yes",
    "note": "Recruitee requires an employer token for this API from 10 February 2027; after that, use the offer page.",
}
_SKIP_STATUSES = {"closed", "archived", "draft", "internal"}


def board_url(token: str, region: str | None = None) -> str:
    return f"https://{check_subdomain(token)}.recruitee.com/api/offers/"


def _remote_mode(offer: dict[str, Any]) -> str | None:
    flags = {mode for mode, key in (("remote", "remote"), ("hybrid", "hybrid"), ("onsite", "on_site")) if offer.get(key) is True}
    if len(flags) == 1:
        return flags.pop()
    return "hybrid" if "hybrid" in flags else None


def parse(data: Any, *, board_token: str, company_name: str | None = None, region: str | None = None, now: datetime | None = None) -> list[dict[str, Any]]:
    items = data.get("offers") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise FetchError("unexpected Recruitee response (no 'offers' list)")
    checked = checked_now(now)
    subdomain = check_subdomain(board_token)
    offers = []
    for item in items:
        if not isinstance(item, dict) or str(item.get("status") or "published").lower() in _SKIP_STATUSES:
            continue
        title = clean(item.get("title"))
        slug = clean(item.get("slug"))
        url = http_url(item.get("careers_url")) or (f"https://{subdomain}.recruitee.com/o/{slug}" if slug else None)
        if not title or not url:
            continue
        salary = item.get("salary") if isinstance(item.get("salary"), dict) else {}
        offers.append(
            build_offer(
                title=title,
                company=clean(company_name) or clean(item.get("company_name")),
                url=url,
                source=KIND,
                external_id=str(item["id"]) if item.get("id") is not None else None,
                location=clean(item.get("location")) or location_text(item.get("city"), item.get("country")),
                country=country_code(item.get("country_code")),
                remote_mode=_remote_mode(item),
                category=clean(item.get("department")),
                contract_type=contract_from(item.get("employment_type_code")),
                seniority=seniority_from(item.get("experience_code")),
                language=language_code(item.get("language")),
                posted_at=iso_datetime(item.get("published_at") or item.get("created_at")),
                description=clip(html_to_text(item.get("description"))),
                requirements=clip(html_to_text(item.get("requirements"))),
                **salary_fields(salary.get("min"), salary.get("max"), salary.get("currency"), salary.get("period")),
                **live_fields(LABEL, checked),
            )
        )
    return offers


def fetch(
    board_token: str,
    *,
    company_name: str | None = None,
    timeout: float = 20,
    region: str | None = None,
    fetch_json: http.FetchJson | None = None,
    fetch_text: http.FetchText | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    get = fetch_json or http.fetch_json
    data = get(board_url(board_token), timeout=timeout)
    return parse(data, board_token=board_token, company_name=company_name, now=now)


def match_url(url: str) -> AtsRef | None:
    parts = urlsplit(url)
    host = re.match(r"^([a-z0-9\-]+)\.recruitee\.com$", (parts.hostname or "").lower())
    path = re.match(r"^/o/([A-Za-z0-9\-_]+)(?:/|$)", parts.path)
    if not host or not path or host.group(1) in ("www", "api", "app"):
        return None
    return AtsRef(KIND, host.group(1), path.group(1).lower())


def check_job(ref: AtsRef, *, timeout: float = 20, fetch_json: http.FetchJson | None = None, fetch_text: http.FetchText | None = None) -> LiveResult | None:
    get = fetch_json or http.fetch_json

    def keys() -> set[str]:
        data = get(board_url(ref.board), timeout=timeout)
        items = data.get("offers") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise FetchError("unexpected response (no 'offers' list)")
        found: set[str] = set()
        for item in items:
            if isinstance(item, dict) and str(item.get("status") or "published").lower() not in _SKIP_STATUSES:
                found |= {str(v).lower() for v in (item.get("slug"), item.get("id")) if v is not None}
        return found

    return listing_check(LABEL, KIND, keys, [ref.job_id], cache_key=f"recruitee:{ref.board}")
