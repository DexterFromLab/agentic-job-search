"""Lever public postings API (``api.lever.co`` and, for EU-hosted sites, ``api.eu.lever.co``).

Board token (Lever "site"): the part after the host in ``jobs.lever.co/<site>/<posting id>``
(``jobs.eu.lever.co`` for EU-hosted sites).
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
    clip,
    contract_from,
    country_code,
    http_url,
    iso_datetime,
    live_fields,
    location_text,
    remote_mode_from,
    salary_fields,
    valid_token,
)
from .http import FetchError, NotFoundError
from .pagetext import html_to_text

KIND = "lever"
LABEL = "Lever"
API = {"us": "https://api.lever.co/v0/postings", "eu": "https://api.eu.lever.co/v0/postings"}
HOSTS = {"jobs.lever.co": "us", "jobs.eu.lever.co": "eu"}
NOTES = {
    "endpoint": "GET https://api.lever.co/v0/postings/<site>?mode=json (EU: api.eu.lever.co)",
    "board_token": "jobs.lever.co/<site>/<posting id> (EU: jobs.eu.lever.co/<site>/...)",
    "regions": "us, eu (without --region both are tried)",
    "salary": "when the employer publishes a range with an explicit interval",
    "description": "yes",
}
_UUID = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
_REQUIREMENTS = re.compile(r"requir|qualif|nice to have|bonus|you have|you bring|about you|skills|experience|must have", re.I)
_RESPONSIBILITIES = re.compile(r"responsib|you will|you.ll|what you.ll do|the role|your tasks|day to day|what you.ll be doing", re.I)


def board_url(token: str, region: str | None = None) -> str:
    return f"{API[region or 'us']}/{check_token(token)}?mode=json"


def _lists(items: Any) -> tuple[str | None, str | None, str | None]:
    requirements: list[str] = []
    responsibilities: list[str] = []
    other: list[str] = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        heading = clean(item.get("text")) or ""
        body = html_to_text(item.get("content"))
        if not body:
            continue
        block = f"{heading}:\n{body}" if heading else body
        if _REQUIREMENTS.search(heading):
            requirements.append(block)
        elif _RESPONSIBILITIES.search(heading):
            responsibilities.append(block)
        else:
            other.append(block)
    join = lambda blocks: "\n\n".join(blocks) or None  # noqa: E731
    return join(requirements), join(responsibilities), join(other)


def parse(data: Any, *, board_token: str, company_name: str | None = None, region: str | None = None, now: datetime | None = None) -> list[dict[str, Any]]:
    if not isinstance(data, list):
        raise FetchError("unexpected Lever response (expected a list of postings)")
    checked = checked_now(now)
    offers = []
    for job in data:
        if not isinstance(job, dict):
            continue
        title, url = clean(job.get("text")), http_url(job.get("hostedUrl"))
        if not title or not url:
            continue
        categories = job.get("categories") if isinstance(job.get("categories"), dict) else {}
        all_locations = categories.get("allLocations") if isinstance(categories.get("allLocations"), list) else []
        requirements, responsibilities, other = _lists(job.get("lists"))
        parts = (str(job.get("descriptionPlain") or "").strip(), other, str(job.get("additionalPlain") or "").strip())
        description = "\n\n".join(part for part in parts if part)
        salary = job.get("salaryRange") if isinstance(job.get("salaryRange"), dict) else {}
        offers.append(
            build_offer(
                title=title,
                company=clean(company_name),
                url=url,
                source=KIND,
                external_id=clean(job.get("id")),
                location=location_text(categories.get("location"), *all_locations),
                country=country_code(job.get("country")),
                remote_mode=remote_mode_from(job.get("workplaceType")),
                category=clean(categories.get("team")) or clean(categories.get("department")),
                contract_type=contract_from(categories.get("commitment")),
                posted_at=iso_datetime(job.get("createdAt")),
                description=clip(description or None),
                requirements=clip(requirements),
                responsibilities=clip(responsibilities),
                **salary_fields(salary.get("min"), salary.get("max"), salary.get("currency"), salary.get("interval")),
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
    """Postings of one Lever site. Without ``region`` the US API is tried first, then the EU one."""
    if region not in (None, "us", "eu"):
        raise ValueError("Lever region must be 'us' or 'eu'")
    get = fetch_json or http.fetch_json
    not_found: NotFoundError | None = None
    board_found = False
    for current in [region] if region else ["us", "eu"]:
        try:
            data = get(board_url(board_token, current), timeout=timeout)
        except NotFoundError as exc:
            not_found = exc
            continue
        board_found = True
        offers = parse(data, board_token=board_token, company_name=company_name, region=current, now=now)
        if offers:
            return offers
    if not board_found and not_found is not None:
        raise not_found
    return []


def match_url(url: str) -> AtsRef | None:
    parts = urlsplit(url)
    region = HOSTS.get((parts.hostname or "").lower())
    if region is None:
        return None
    match = re.match(rf"^/([^/]+)/({_UUID})(?:/|$)", parts.path)
    if not match or not valid_token(match.group(1)):
        return None
    return AtsRef(KIND, valid_token(match.group(1)) or "", match.group(2).lower(), region if region == "eu" else None)


def check_job(ref: AtsRef, *, timeout: float = 20, fetch_json: http.FetchJson | None = None, fetch_text: http.FetchText | None = None) -> LiveResult | None:
    get = fetch_json or http.fetch_json
    base = API["eu" if ref.region == "eu" else "us"]
    return api_check(
        LABEL,
        KIND,
        lambda: get(f"{base}/{ref.board}/{ref.job_id}?mode=json", timeout=timeout),
        lambda data: isinstance(data, dict) and str(data.get("id", "")).lower() == ref.job_id,
    )
