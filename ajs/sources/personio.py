"""Personio public XML job feed (``<company>.jobs.personio.de/xml`` or ``.com``, read-only, no key).

Board token (company subdomain): ``<company>`` in ``<company>.jobs.personio.de/job/<id>``.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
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
    iso_datetime,
    listing_check,
    live_fields,
    location_text,
    remote_mode_from_text,
    seniority_from,
)
from .http import ACCEPT_XML, FetchError, NotFoundError
from .pagetext import html_to_text

KIND = "personio"
LABEL = "Personio"
TLDS = ("de", "com")
NOTES = {
    "endpoint": "GET https://<company>.jobs.personio.de/xml (or .com)",
    "board_token": "<company>.jobs.personio.de/job/<id> (or .com)",
    "regions": "de, com (without --region both are tried)",
    "salary": "not in the XML feed",
    "description": "yes",
}


def board_url(token: str, region: str | None = None) -> str:
    return f"https://{check_subdomain(token)}.jobs.personio.{region or 'de'}/xml"


def _text(node: ET.Element | None, tag: str) -> str | None:
    child = node.find(tag) if node is not None else None
    return clean(child.text) if child is not None and child.text else None


def _positions(xml_text: str) -> list[ET.Element]:
    if re.search(r"<!DOCTYPE|<!ENTITY", xml_text[:2000], re.I):
        raise FetchError("Personio feed with a DOCTYPE/ENTITY declaration refused")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise FetchError(f"Personio feed is not valid XML: {exc}") from exc
    if root.tag != "workzag-jobs":
        raise FetchError("unexpected Personio feed (no <workzag-jobs> root)")
    return root.findall("position")


def parse(data: Any, *, board_token: str, company_name: str | None = None, region: str | None = None, now: datetime | None = None) -> list[dict[str, Any]]:
    """``data`` is the XML text of the feed."""
    checked = checked_now(now)
    subdomain = check_subdomain(board_token)
    tld = region or "de"
    offers = []
    for position in _positions(str(data)):
        job_id, title = _text(position, "id"), _text(position, "name")
        if not job_id or not title or not job_id.isdigit():
            continue
        offices = [_text(position, "office")] + [clean(o.text) for o in position.findall("additionalOffices/office")]
        location = location_text(*offices)
        blocks = []
        for item in position.findall("jobDescriptions/jobDescription"):
            name, value = _text(item, "name"), item.find("value")
            body = html_to_text(value.text if value is not None else None)
            if body:
                blocks.append(f"{name}:\n{body}" if name else body)
        offers.append(
            build_offer(
                title=title,
                company=clean(company_name) or _text(position, "subcompany"),
                url=f"https://{subdomain}.jobs.personio.{tld}/job/{job_id}",
                source=KIND,
                external_id=job_id,
                location=location,
                remote_mode=remote_mode_from_text(location),
                category=_text(position, "department") or _text(position, "recruitingCategory"),
                contract_type=contract_from(_text(position, "employmentType")),
                seniority=seniority_from(_text(position, "seniority")),
                posted_at=iso_datetime(_text(position, "createdAt")),
                description=clip("\n\n".join(blocks) or None),
                **live_fields(LABEL, checked),
            )
        )
    return offers


def _load(board_token: str, region: str | None, timeout: float, fetch_text: http.FetchText | None) -> tuple[str, str]:
    """(xml text, tld) of the first domain that serves the feed."""
    get = fetch_text or http.fetch_text
    if region not in (None, *TLDS):
        raise ValueError("Personio region must be 'de' or 'com'")
    last: NotFoundError | None = None
    for tld in [region] if region else list(TLDS):
        url = board_url(board_token, tld)
        resp = get(url, timeout=timeout, accept=ACCEPT_XML)
        body = resp.text()
        if resp.status in (404, 410) or (resp.status == 200 and "<workzag-jobs" not in body[:5000]):
            last = NotFoundError(f"no Personio feed at {url}", url=url, status=resp.status)
            continue
        if resp.status >= 400:
            raise FetchError(f"HTTP {resp.status}", url=url, status=resp.status)
        return body, tld
    raise last or NotFoundError("no Personio feed")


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
    xml_text, tld = _load(board_token, region, timeout, fetch_text)
    return parse(xml_text, board_token=board_token, company_name=company_name, region=tld, now=now)


def match_url(url: str) -> AtsRef | None:
    parts = urlsplit(url)
    host = re.match(r"^([a-z0-9\-]+)\.jobs\.personio\.(de|com)$", (parts.hostname or "").lower())
    path = re.match(r"^/job/(\d+)(?:/|$)", parts.path)
    if not host or not path:
        return None
    return AtsRef(KIND, host.group(1), path.group(1), host.group(2))


def check_job(ref: AtsRef, *, timeout: float = 20, fetch_json: http.FetchJson | None = None, fetch_text: http.FetchText | None = None) -> LiveResult | None:
    def keys() -> set[str]:
        xml_text, _ = _load(ref.board, ref.region, timeout, fetch_text)
        return {_text(p, "id") or "" for p in _positions(xml_text)} - {""}

    return listing_check(LABEL, KIND, keys, [ref.job_id], cache_key=f"personio:{ref.board}:{ref.region}")
