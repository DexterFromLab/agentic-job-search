"""Workable public jobs widget API (``apply.workable.com/api/v1/widget/accounts``, read-only, no key).

Board token (account subdomain): the part after the host in ``apply.workable.com/<account>/``.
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
    check_token,
    checked_now,
    clean,
    clip,
    contract_from,
    country_code,
    http_url,
    iso_datetime,
    listing_check,
    live_fields,
    location_text,
    remote_mode_from,
    seniority_from,
    valid_token,
)
from .http import FetchError
from .pagetext import html_to_text

KIND = "workable"
LABEL = "Workable"
API = "https://apply.workable.com/api/v1/widget/accounts"
NOTES = {
    "endpoint": "GET https://apply.workable.com/api/v1/widget/accounts/<account>?details=true",
    "board_token": "apply.workable.com/<account>/ (job links: apply.workable.com/<account>/j/<shortcode>)",
    "regions": "-",
    "salary": "not in the widget listing",
    "description": "yes",
    "note": "The documented public endpoint www.workable.com/api/accounts/<account>?details=true redirects here.",
}


def board_url(token: str, region: str | None = None, *, details: bool = True) -> str:
    url = f"{API}/{check_token(token)}"
    return url + "?details=true" if details else url


def _location(job: dict[str, Any]) -> tuple[str | None, str | None]:
    locations = [loc for loc in job.get("locations") or [] if isinstance(loc, dict) and not loc.get("hidden")]
    if locations:
        first = locations[0]
        text = location_text(first.get("city"), first.get("region"), first.get("country"))
        return text, country_code(first.get("countryCode"))
    return location_text(job.get("city"), job.get("state"), job.get("country")), country_code(job.get("country_code"))


def parse(data: Any, *, board_token: str, company_name: str | None = None, region: str | None = None, now: datetime | None = None) -> list[dict[str, Any]]:
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        raise FetchError("unexpected Workable response (no 'jobs' list)")
    checked = checked_now(now)
    account_name = clean(data.get("name"))
    offers = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        title = clean(job.get("title"))
        url = http_url(job.get("url")) or http_url(job.get("shortlink"))
        if not title or not url:
            continue
        location, country = _location(job)
        remote = remote_mode_from(job.get("workplace_type")) or ("remote" if job.get("telecommuting") is True else None)
        offers.append(
            build_offer(
                title=title,
                company=clean(company_name) or account_name,
                url=url,
                source=KIND,
                external_id=clean(job.get("shortcode")),
                location=location,
                country=country,
                remote_mode=remote,
                category=clean(job.get("department")) or clean(job.get("function")),
                contract_type=contract_from(job.get("employment_type")),
                seniority=seniority_from(job.get("experience")),
                posted_at=iso_datetime(job.get("published_on") or job.get("created_at")),
                description=clip(html_to_text(job.get("description"))),
                requirements=clip(html_to_text(job.get("requirements"))),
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
    host = (parts.hostname or "").lower()
    if host == "apply.workable.com":
        match = re.match(r"^/([^/]+)/j/([A-Za-z0-9]+)(?:/|$)", parts.path)
        if match and match.group(1) != "j" and valid_token(match.group(1)):
            return AtsRef(KIND, match.group(1), match.group(2).upper())
        return None
    match_host = re.match(r"^([a-z0-9\-]+)\.workable\.com$", host)
    match = re.match(r"^/j/([A-Za-z0-9]+)(?:/|$)", parts.path)
    if match_host and match and match_host.group(1) not in ("apply", "www", "jobs"):
        return AtsRef(KIND, match_host.group(1), match.group(1).upper())
    return None


def check_job(ref: AtsRef, *, timeout: float = 20, fetch_json: http.FetchJson | None = None, fetch_text: http.FetchText | None = None) -> LiveResult | None:
    get = fetch_json or http.fetch_json

    def keys() -> set[str]:
        data = get(board_url(ref.board, details=False), timeout=timeout)
        jobs = data.get("jobs") if isinstance(data, dict) else None
        if not isinstance(jobs, list):
            raise FetchError("unexpected response (no 'jobs' list)")
        return {str(j.get("shortcode", "")).upper() for j in jobs if isinstance(j, dict) and j.get("shortcode")}

    return listing_check(LABEL, KIND, keys, [ref.job_id], cache_key=f"workable:{ref.board}")
