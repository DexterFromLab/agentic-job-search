"""Ashby public job posting API (``api.ashbyhq.com/posting-api/job-board``, read-only, no key).

Board token (job board name): the part after the host in ``jobs.ashbyhq.com/<name>/<job id>``.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import quote, unquote, urlsplit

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
    salary_fields,
    valid_token,
)
from .http import FetchError
from .pagetext import html_to_text

KIND = "ashby"
LABEL = "Ashby"
API = "https://api.ashbyhq.com/posting-api/job-board"
NOTES = {
    "endpoint": "GET https://api.ashbyhq.com/posting-api/job-board/<name>?includeCompensation=true",
    "board_token": "jobs.ashbyhq.com/<name>/<job id>",
    "regions": "-",
    "salary": "when the employer publishes compensation with an explicit interval",
    "description": "yes",
}
_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"


def board_url(token: str, region: str | None = None, *, compensation: bool = True) -> str:
    url = f"{API}/{quote(check_token(token))}"
    return url + "?includeCompensation=true" if compensation else url


def _salary(job: dict[str, Any]) -> dict[str, Any]:
    compensation = job.get("compensation") if isinstance(job.get("compensation"), dict) else {}
    for part in compensation.get("summaryComponents") or []:
        if isinstance(part, dict) and str(part.get("compensationType", "")).lower() == "salary":
            fields = salary_fields(part.get("minValue"), part.get("maxValue"), part.get("currencyCode"), part.get("interval"))
            if fields:
                return fields
    return {}


def _country(job: dict[str, Any]) -> str | None:
    address = job.get("address") if isinstance(job.get("address"), dict) else {}
    postal = address.get("postalAddress") if isinstance(address.get("postalAddress"), dict) else {}
    return country_code(postal.get("addressCountry"))


def parse(data: Any, *, board_token: str, company_name: str | None = None, region: str | None = None, now: datetime | None = None) -> list[dict[str, Any]]:
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        raise FetchError("unexpected Ashby response (no 'jobs' list)")
    checked = checked_now(now)
    offers = []
    for job in jobs:
        if not isinstance(job, dict) or job.get("isListed") is False:
            continue
        title, url = clean(job.get("title")), http_url(job.get("jobUrl"))
        if not title or not url:
            continue
        secondary = [s.get("location") for s in job.get("secondaryLocations") or [] if isinstance(s, dict)]
        remote = remote_mode_from(job.get("workplaceType")) or ("remote" if job.get("isRemote") is True else None)
        offers.append(
            build_offer(
                title=title,
                company=clean(company_name),
                url=url,
                source=KIND,
                external_id=clean(job.get("id")),
                location=location_text(job.get("location"), *secondary),
                country=_country(job),
                remote_mode=remote,
                category=clean(job.get("department")) or clean(job.get("team")),
                contract_type=contract_from(job.get("employmentType")),
                posted_at=iso_datetime(job.get("publishedAt")),
                description=clip((job.get("descriptionPlain") or "").strip() or html_to_text(job.get("descriptionHtml"))),
                **_salary(job),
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
    if (parts.hostname or "").lower() != "jobs.ashbyhq.com":
        return None
    match = re.match(rf"^/([^/]+)/({_UUID})(?:/|$)", parts.path)
    if not match or not valid_token(match.group(1)):
        return None
    return AtsRef(KIND, unquote(match.group(1)), match.group(2).lower())


def check_job(ref: AtsRef, *, timeout: float = 20, fetch_json: http.FetchJson | None = None, fetch_text: http.FetchText | None = None) -> LiveResult | None:
    get = fetch_json or http.fetch_json

    def keys() -> set[str]:
        data = get(board_url(ref.board, compensation=False), timeout=timeout)
        jobs = data.get("jobs") if isinstance(data, dict) else None
        if not isinstance(jobs, list):
            raise FetchError("unexpected response (no 'jobs' list)")
        return {str(j.get("id", "")).lower() for j in jobs if isinstance(j, dict) and j.get("id")}

    return listing_check(LABEL, KIND, keys, [ref.job_id], cache_key=f"ashby:{ref.board}")
