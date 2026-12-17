"""Greenhouse public job board API (``boards-api.greenhouse.io``, read-only, no key).

Board token: the part after the host in ``boards.greenhouse.io/<token>`` or
``job-boards.greenhouse.io/<token>/jobs/<id>``.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit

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
    http_url,
    iso_datetime,
    live_fields,
    remote_mode_from_text,
    valid_token,
)
from .http import FetchError
from .pagetext import html_to_text

KIND = "greenhouse"
LABEL = "Greenhouse"
API = "https://boards-api.greenhouse.io/v1/boards"
HOSTS = {"boards.greenhouse.io", "job-boards.greenhouse.io"}
EU_HOSTS = {"boards.eu.greenhouse.io", "job-boards.eu.greenhouse.io"}
NOTES = {
    "endpoint": "GET https://boards-api.greenhouse.io/v1/boards/<token>/jobs?content=true",
    "board_token": "job-boards.greenhouse.io/<token>/jobs/<id> or boards.greenhouse.io/<token>",
    "regions": "US boards via the API; EU-hosted boards (job-boards.eu.greenhouse.io) are checked on the job page",
    "salary": "not in the board listing",
    "description": "yes",
}


def board_url(token: str, region: str | None = None) -> str:
    return f"{API}/{check_token(token)}/jobs?content=true"


def parse(data: Any, *, board_token: str, company_name: str | None = None, region: str | None = None, now: datetime | None = None) -> list[dict[str, Any]]:
    jobs = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(jobs, list):
        raise FetchError("unexpected Greenhouse response (no 'jobs' list)")
    checked = checked_now(now)
    offers = []
    for job in jobs:
        if not isinstance(job, dict):
            continue
        title, url = clean(job.get("title")), http_url(job.get("absolute_url"))
        if not title or not url:
            continue
        location = clean((job.get("location") or {}).get("name")) if isinstance(job.get("location"), dict) else None
        departments = [d for d in job.get("departments") or [] if isinstance(d, dict)]
        offers.append(
            build_offer(
                title=title,
                company=clean(company_name) or clean(job.get("company_name")),
                url=url,
                source=KIND,
                external_id=str(job["id"]) if job.get("id") is not None else None,
                location=location,
                remote_mode=remote_mode_from_text(location),
                category=clean(departments[0].get("name")) if departments else None,
                posted_at=iso_datetime(job.get("first_published")),
                description=clip(html_to_text(job.get("content"), escaped=True)),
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
    if region not in (None, "us"):
        raise ValueError("Greenhouse: only the default (US) board API is supported; check EU boards on the job page")
    get = fetch_json or http.fetch_json
    data = get(board_url(board_token), timeout=timeout)
    return parse(data, board_token=board_token, company_name=company_name, now=now)


def match_url(url: str) -> AtsRef | None:
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if host not in HOSTS | EU_HOSTS:
        return None
    region = "eu" if host in EU_HOSTS else None
    match = re.match(r"^/([^/]+)/jobs/(\d+)", parts.path)
    if match and valid_token(match.group(1)):
        return AtsRef(KIND, valid_token(match.group(1)) or "", match.group(2), region)
    if parts.path.startswith("/embed/job_app"):
        query = parse_qs(parts.query)
        token, job_id = (query.get("for") or [""])[0], (query.get("token") or [""])[0]
        if valid_token(token) and job_id.isdigit():
            return AtsRef(KIND, valid_token(token) or "", job_id, region)
    return None


def check_job(ref: AtsRef, *, timeout: float = 20, fetch_json: http.FetchJson | None = None, fetch_text: http.FetchText | None = None) -> LiveResult | None:
    if ref.region == "eu":
        return None  # no API host verified for EU-hosted boards: the job page is checked instead
    get = fetch_json or http.fetch_json
    return api_check(
        LABEL,
        KIND,
        lambda: get(f"{API}/{ref.board}/jobs/{ref.job_id}", timeout=timeout),
        lambda data: isinstance(data, dict) and str(data.get("id")) == ref.job_id,
    )
