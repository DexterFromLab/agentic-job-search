"""Job offers: add with deduplication, update, archive, list.

Deduplication on add (an existing id is returned with ``duplicate=True``, nothing is
inserted), checked in this order:

1. normalized URL (scheme/host lower-cased, tracking parameters, plain ``#anchor``
   fragments and trailing slash removed; route fragments such as ``#/job/123`` or
   ``#!/job/123`` are kept, because hash-routed career sites put the job id there),
2. the same ``external_id`` from the same ``source`` (ATS job id),
3. fingerprint = normalized ``company|title|location``. Offers without a named
   company or agency get no fingerprint: confidential clients are different companies.

``duplicate_of_id`` keeps its original meaning: a manual link from a repost (for
example the same job published by an agency) to the offer it repeats.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import func, or_
from sqlmodel import Session, col, select

from ..models import Company, Offer
from .common import (
    check_choice,
    check_timezone,
    clean_text_fields,
    coerce_datetime,
    get_or_404,
    normalize_currency,
    reject_unknown,
    set_tags,
    touch,
)
from .companies import company_key, find_or_create, normalize_text
from .errors import ServiceError
from .profile import compensation
from .salary import apply_salary

OFFER_FIELDS = {
    "company_id", "agency_id", "duplicate_of_id", "title", "url", "source", "category", "seniority", "description",
    "responsibilities", "requirements", "tech_stack", "location", "country", "language", "remote_mode", "timezone",
    "work_hours_note", "contract_type", "salary_min", "salary_max", "salary_currency", "salary_period",
    "salary_basis", "triage_status", "posted_at", "deadline_at", "found_at", "external_id", "live_status",
    "last_checked_at", "notes", "user_exception",
}
# Convenience inputs: company / agency by name, tags by name.
INPUT_EXTRA = {"company", "agency", "tags"}
DERIVED_FIELDS = {"salary_monthly_min", "salary_monthly_max", "salary_monthly_currency", "fingerprint", "content_hash"}
DATETIME_FIELDS = ("posted_at", "deadline_at", "found_at", "last_checked_at")
CHOICE_FIELDS = {
    "source": "source",
    "seniority": "seniority",
    "remote_mode": "remote_mode",
    "contract_type": "contract_type",
    "salary_period": "salary_period",
    "salary_basis": "salary_basis",
    "triage_status": "triage_status",
    "live_status": "live_status",
}

TRACKING_PARAMS = {
    "gclid", "fbclid", "msclkid", "dclid", "yclid", "igshid", "mc_cid", "mc_eid", "_hsenc", "_hsmi", "trk",
    "trkinfo", "trackingid", "refid", "ref", "ref_src", "src", "source", "gh_src", "lever-source", "lever-origin",
}
_TITLE_NOISE = re.compile(r"\b(m f d|f m d|m w d|w m d|m f x|f m x|m f|f m|k m|k m x|remote)\b")


# ---------------------------------------------------------------- normalization


def normalize_url(url: str | None) -> str | None:
    """Canonical form used for storage and deduplication. Only http(s) links are accepted."""
    if url is None:
        return None
    text = str(url).strip()
    if not text:
        return None
    parts = urlsplit(text)
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not parts.netloc:
        raise ServiceError(f"url: '{text[:80]}' is not an http(s) link")
    host = parts.hostname or ""
    port = parts.port
    netloc = host if port is None or (scheme, port) in (("http", 80), ("https", 443)) else f"{host}:{port}"
    query = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in TRACKING_PARAMS
    ]
    path = parts.path.rstrip("/")
    fragment = _route_fragment(parts.fragment)
    if fragment and not path:
        path = "/"
    return urlunsplit((scheme, netloc, path, urlencode(sorted(query)), fragment))


def _route_fragment(fragment: str) -> str:
    """Keep a fragment that is a client-side route (``#/job/123``, ``#!/job/123``); drop plain anchors."""
    if not (fragment.startswith("/") or fragment.startswith("!/")):
        return ""
    route = fragment.rstrip("/")
    return "" if route in ("", "!") else route  # "#/" alone is the site root


def normalize_title(title: str | None) -> str:
    text = _TITLE_NOISE.sub(" ", normalize_text(title))
    return re.sub(r"\s+", " ", text).strip()


def compute_fingerprint(company_name: str | None, title: str | None, location: str | None) -> str | None:
    company = company_key(company_name)
    norm_title = normalize_title(title)
    if not company or not norm_title:
        return None
    return f"{company}|{norm_title}|{normalize_text(location)}"


def compute_content_hash(offer: Offer) -> str | None:
    parts = [offer.title, offer.description, offer.responsibilities, offer.requirements]
    text = "\n".join(re.sub(r"\s+", " ", p).strip() for p in parts if p)
    return hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None


def _company_name(session: Session, company_id: int | None) -> str | None:
    if company_id is None:
        return None
    company = session.get(Company, company_id)
    return company.name if company else None


def refresh_derived(session: Session, offer: Offer, profile: dict[str, Any] | None) -> None:
    currency, rates = compensation(profile or {})
    apply_salary(offer, currency, rates)
    name = _company_name(session, offer.company_id) or _company_name(session, offer.agency_id)
    offer.fingerprint = compute_fingerprint(name, offer.title, offer.location)
    offer.content_hash = compute_content_hash(offer)


# ------------------------------------------------------------------- validation


def clean_offer_data(
    session: Session, data: dict[str, Any], *, existing: Offer | None = None
) -> tuple[dict[str, Any], list[str] | None]:
    """Validate input; resolve company/agency names. Returns (fields, tags or None)."""
    # Keys starting with "_" are annotations (e.g. test metadata in example files) and are ignored.
    cleaned = {k: v for k, v in data.items() if not str(k).startswith("_")}
    reject_unknown(cleaned, OFFER_FIELDS | INPUT_EXTRA, "offer")
    clean_text_fields(cleaned, Offer, "offer")
    tags = cleaned.pop("tags", None)
    if tags is not None and not isinstance(tags, list):
        raise ServiceError("offer: tags must be a list of names")
    if existing is None or "title" in cleaned:
        title = (cleaned.get("title") or "").strip()
        if not title:
            raise ServiceError("offer: title is required")
        cleaned["title"] = title
    for field, kind in CHOICE_FIELDS.items():
        if field in cleaned:
            check_choice(kind, cleaned[field], field)
    for field in ("source", "triage_status", "live_status"):
        if field in cleaned and cleaned[field] is None:
            raise ServiceError(f"offer: {field} cannot be empty")
    if "url" in cleaned:
        cleaned["url"] = normalize_url(cleaned["url"])
    if "salary_currency" in cleaned:
        cleaned["salary_currency"] = normalize_currency(cleaned["salary_currency"], "salary_currency")
    for field in ("salary_min", "salary_max"):
        if field in cleaned and cleaned[field] is not None:
            try:
                cleaned[field] = float(cleaned[field])
            except (TypeError, ValueError) as exc:
                raise ServiceError(f"offer: {field} must be a number") from exc
    low = cleaned["salary_min"] if "salary_min" in cleaned else (existing.salary_min if existing else None)
    high = cleaned["salary_max"] if "salary_max" in cleaned else (existing.salary_max if existing else None)
    if low is not None and high is not None and low > high:
        raise ServiceError("offer: salary_min cannot be greater than salary_max")
    if "user_exception" in cleaned:
        value = cleaned["user_exception"]
        if value is not None and not isinstance(value, str):
            raise ServiceError("offer: user_exception must be the user's reason as text (empty clears it)")
        cleaned["user_exception"] = (value or "").strip() or None
    check_timezone(cleaned.get("timezone"))
    for field in DATETIME_FIELDS:
        if field in cleaned:
            cleaned[field] = coerce_datetime(cleaned[field], field)
    if "found_at" in cleaned and cleaned["found_at"] is None:
        cleaned.pop("found_at")
    for name_field, id_field in (("company", "company_id"), ("agency", "agency_id")):
        name = cleaned.pop(name_field, None)
        if name and cleaned.get(id_field) is None:
            company = find_or_create(session, name)
            cleaned[id_field] = company.id if company else None
    for id_field in ("company_id", "agency_id"):
        if cleaned.get(id_field) is not None and session.get(Company, cleaned[id_field]) is None:
            raise ServiceError(f"offer: {id_field} {cleaned[id_field]} does not exist")
    dup = cleaned.get("duplicate_of_id")
    if dup is not None:
        if existing is not None and dup == existing.id:
            raise ServiceError("offer: an offer cannot be a duplicate of itself")
        if session.get(Offer, dup) is None:
            raise ServiceError(f"offer: duplicate_of_id {dup} does not exist")
    return cleaned, tags


# ------------------------------------------------------------------------ add


@dataclass
class AddResult:
    offer: Offer
    duplicate: bool
    reason: str | None = None  # "url" | "external_id" | "fingerprint"


def find_duplicate(session: Session, offer: Offer) -> tuple[Offer | None, str | None]:
    if offer.url:
        found = session.exec(select(Offer).where(Offer.url == offer.url).order_by(col(Offer.id))).first()
        if found is not None:
            return found, "url"
    if offer.external_id:
        found = session.exec(
            select(Offer)
            .where(Offer.external_id == offer.external_id, Offer.source == offer.source)
            .order_by(col(Offer.id))
        ).first()
        if found is not None:
            return found, "external_id"
    if offer.fingerprint:
        found = session.exec(select(Offer).where(Offer.fingerprint == offer.fingerprint).order_by(col(Offer.id))).first()
        if found is not None:
            return found, "fingerprint"
    return None, None


def add_offer(session: Session, data: dict[str, Any], *, profile: dict[str, Any] | None = None) -> AddResult:
    cleaned, tags = clean_offer_data(session, data)
    offer = Offer(**cleaned)
    refresh_derived(session, offer, profile)
    existing, reason = find_duplicate(session, offer)
    if existing is not None:
        return AddResult(existing, True, reason)
    session.add(offer)
    session.flush()
    if tags:
        set_tags(session, offer, tags)
    return AddResult(offer, False, None)


def add_many(session: Session, items: list[dict[str, Any]], *, profile: dict[str, Any] | None = None) -> list[AddResult]:
    """Add several offers; duplicates inside the same batch are detected too (flush per item)."""
    results = []
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise ServiceError(f"offer #{index + 1}: expected a JSON object")
        try:
            results.append(add_offer(session, item, profile=profile))
        except ServiceError as exc:
            raise ServiceError(f"offer #{index + 1}: {exc.message}", details=exc.details) from exc
    return results


def update_offer(session: Session, offer: Offer, data: dict[str, Any], *, profile: dict[str, Any] | None = None) -> Offer:
    cleaned, tags = clean_offer_data(session, data, existing=offer)
    for key, value in cleaned.items():
        setattr(offer, key, value)
    if tags is not None:
        set_tags(session, offer, tags)
    refresh_derived(session, offer, profile)
    touch(offer)
    session.add(offer)
    session.flush()
    return offer


def archive_offer(session: Session, offer: Offer, *, reason: str | None = None) -> Offer:
    offer.triage_status = "archived"
    if reason:
        offer.notes = f"{offer.notes}\nArchived: {reason}" if offer.notes else f"Archived: {reason}"
    touch(offer)
    session.add(offer)
    session.flush()
    return offer


def get_offer(session: Session, offer_id: int) -> Offer:
    return get_or_404(session, Offer, offer_id, "Offer")


def list_offers(
    session: Session,
    *,
    status: list[str] | None = None,
    company_id: int | None = None,
    q: str | None = None,
    live_status: str | None = None,
    limit: int = 200,
) -> list[Offer]:
    stmt = select(Offer).order_by(col(Offer.found_at).desc(), col(Offer.id).desc())
    if status:
        stmt = stmt.where(col(Offer.triage_status).in_(status))
    if company_id is not None:
        stmt = stmt.where(or_(Offer.company_id == company_id, Offer.agency_id == company_id))
    if live_status:
        stmt = stmt.where(Offer.live_status == live_status)
    if q:
        needle = q.strip().lower()
        stmt = stmt.where(
            or_(*[func.pylower(c).contains(needle) for c in (Offer.title, Offer.description, Offer.requirements, Offer.tech_stack, Offer.location)])
        )
    return list(session.exec(stmt.limit(limit)).all())


def recompute_all(session: Session, profile: dict[str, Any] | None) -> int:
    """Recompute derived salary fields and fingerprints (after fx rates or currency change)."""
    count = 0
    for offer in session.exec(select(Offer)).all():
        refresh_derived(session, offer, profile)
        session.add(offer)
        count += 1
    return count
