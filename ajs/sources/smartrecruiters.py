"""SmartRecruiters public Posting API (``api.smartrecruiters.com/v1/companies/<id>/postings``, no key).

Board token (company identifier): the part after the host in
``jobs.smartrecruiters.com/<identifier>/<posting id>-<slug>``.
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
    api_check,
    build_offer,
    check_token,
    checked_now,
    clean,
    contract_from,
    country_code,
    iso_datetime,
    language_code,
    live_fields,
    location_text,
    seniority_from,
    valid_token,
)
from .http import FetchError

KIND = "smartrecruiters"
LABEL = "SmartRecruiters"
API = "https://api.smartrecruiters.com/v1/companies"
PAGE_SIZE = 100
MAX_PAGES = 10
NOTES = {
    "endpoint": "GET https://api.smartrecruiters.com/v1/companies/<identifier>/postings?limit=100&offset=N",
    "board_token": "jobs.smartrecruiters.com/<identifier>/<posting id>",
    "regions": "-",
    "salary": "not in the posting list",
    "description": "no (open the posting page for the text)",
    "note": "The API host's robots.txt disallows generic bots: fetch one employer when the user asks, no bulk sweeps.",
}


def board_url(token: str, region: str | None = None, *, offset: int = 0) -> str:
    return f"{API}/{check_token(token)}/postings?limit={PAGE_SIZE}&offset={offset}"


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def parse(data: Any, *, board_token: str, company_name: str | None = None, region: str | None = None, now: datetime | None = None) -> list[dict[str, Any]]:
    items = data.get("content") if isinstance(data, dict) else None
    if not isinstance(items, list):
        raise FetchError("unexpected SmartRecruiters response (no 'content' list)")
    checked = checked_now(now)
    offers = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title, posting_id = clean(item.get("name")), clean(item.get("id"))
        if not title or not posting_id:
            continue
        company = _dict(item.get("company"))
        identifier = valid_token(str(company.get("identifier") or "")) or board_token
        location = _dict(item.get("location"))
        remote = "hybrid" if location.get("hybrid") is True else ("remote" if location.get("remote") is True else None)
        employment = _dict(item.get("typeOfEmployment"))
        offers.append(
            build_offer(
                title=title,
                company=clean(company_name) or clean(company.get("name")),
                url=f"https://jobs.smartrecruiters.com/{identifier}/{posting_id}",
                source=KIND,
                external_id=posting_id,
                location=clean(location.get("fullLocation")) or location_text(location.get("city"), location.get("region"), location.get("country")),
                country=country_code(location.get("country")),
                remote_mode=remote,
                category=clean(_dict(item.get("department")).get("label")) or clean(_dict(item.get("function")).get("label")),
                contract_type=contract_from(employment.get("id")) or contract_from(employment.get("label")),
                seniority=seniority_from(_dict(item.get("experienceLevel")).get("id")),
                language=language_code(_dict(item.get("language")).get("code")),
                posted_at=iso_datetime(item.get("releasedDate")),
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
    """All postings, page by page (at most ``MAX_PAGES`` pages of ``PAGE_SIZE``)."""
    get = fetch_json or http.fetch_json
    offers: list[dict[str, Any]] = []
    offset = 0
    for _ in range(MAX_PAGES):
        data = get(board_url(board_token, offset=offset), timeout=timeout)
        page = parse(data, board_token=board_token, company_name=company_name, now=now)
        offers.extend(page)
        total = data.get("totalFound") if isinstance(data, dict) else None
        size = len(data.get("content") or []) if isinstance(data, dict) else 0
        offset += size
        if not size or not isinstance(total, int) or offset >= total:
            break
    return offers


def match_url(url: str) -> AtsRef | None:
    parts = urlsplit(url)
    if (parts.hostname or "").lower() not in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com"):
        return None
    match = re.match(r"^/([^/]+)/(\d{6,})(?:[-/]|$)", parts.path)
    if not match or not valid_token(match.group(1)):
        return None
    return AtsRef(KIND, match.group(1), match.group(2))


def check_job(ref: AtsRef, *, timeout: float = 20, fetch_json: http.FetchJson | None = None, fetch_text: http.FetchText | None = None) -> LiveResult | None:
    get = fetch_json or http.fetch_json
    return api_check(
        LABEL,
        KIND,
        lambda: get(f"{API}/{ref.board}/postings/{ref.job_id}", timeout=timeout),
        lambda data: isinstance(data, dict) and str(data.get("id")) == ref.job_id,
    )
