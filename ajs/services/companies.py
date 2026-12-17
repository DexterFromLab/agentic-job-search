"""Companies: add (deduplicated by normalized name), update, list."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, or_
from sqlmodel import Session, col, select

from ..models import Company
from .common import (
    check_choice,
    check_timezone,
    clean_text_fields,
    coerce_datetime,
    get_or_404,
    reject_unknown,
    set_tags,
    touch,
)
from .errors import ServiceError
from .text import fold

COMPANY_FIELDS = {
    "name", "website", "careers_url", "linkedin_url", "hq_country", "hq_city", "timezone", "size_bucket",
    "employees_estimate", "company_type", "industry", "tech_stack", "financials", "development_direction",
    "reputation_summary", "remote_policy", "notes", "region", "locations", "careers_system",
    "careers_checked_at", "open_total", "open_fit", "group_name",
}
INPUT_EXTRA = {"tags"}

# Legal-form and filler words ignored when comparing company names.
_LEGAL_WORDS = (
    "inc", "incorporated", "ltd", "limited", "llc", "llp", "plc", "gmbh", "ag", "kg", "sa", "s a", "sas", "sarl",
    "srl", "spa", "bv", "b v", "nv", "oy", "ab", "as", "aps", "corp", "corporation", "co", "company", "group",
    "holding", "holdings", "sp z o o", "s r o", "kft", "pty",
)
_LEGAL_RE = re.compile(r"\b(" + "|".join(re.escape(w) for w in sorted(_LEGAL_WORDS, key=len, reverse=True)) + r")\b")


def normalize_text(value: str | None) -> str:
    """See :func:`ajs.services.text.fold` (one normalization for every name and title match)."""
    return fold(value)


def company_key(name: str | None) -> str:
    """Name used for matching: lower-case, no accents, no legal form ("Acme Robotics GmbH" -> "acme robotics")."""
    key = _LEGAL_RE.sub(" ", normalize_text(name))
    key = re.sub(r"\s+", " ", key).strip()
    return key or normalize_text(name)


def find_company(session: Session, name: str) -> Company | None:
    key = company_key(name)
    if not key:
        return None
    # Company lists stay small (hundreds); a scan keeps accent- and legal-form-insensitive matching simple.
    for company in session.exec(select(Company).order_by(col(Company.id))).all():
        if company_key(company.name) == key:
            return company
    return None


def clean_company_data(data: dict[str, Any], *, creating: bool) -> dict[str, Any]:
    reject_unknown(data, COMPANY_FIELDS | INPUT_EXTRA, "company")
    cleaned = dict(data)
    clean_text_fields(cleaned, Company, "company")
    if creating or "name" in cleaned:
        name = (cleaned.get("name") or "").strip()
        if not name:
            raise ServiceError("company: name is required")
        cleaned["name"] = name
    if "group_name" in cleaned:
        cleaned["group_name"] = (cleaned["group_name"] or "").strip() or None
    check_timezone(cleaned.get("timezone"))
    check_choice("company_type", cleaned.get("company_type"), "company_type")
    check_choice("size_bucket", cleaned.get("size_bucket"), "size_bucket")
    if "careers_checked_at" in cleaned:
        cleaned["careers_checked_at"] = coerce_datetime(cleaned["careers_checked_at"], "careers_checked_at")
    return cleaned


@dataclass
class CompanyResult:
    company: Company
    duplicate: bool


def add_company(session: Session, data: dict[str, Any]) -> CompanyResult:
    cleaned = clean_company_data(data, creating=True)
    existing = find_company(session, cleaned["name"])
    if existing is not None:
        return CompanyResult(existing, True)
    tags = cleaned.pop("tags", None)
    company = Company(**cleaned)
    session.add(company)
    session.flush()
    if tags:
        set_tags(session, company, tags)
    return CompanyResult(company, False)


def find_or_create(session: Session, name: str | None) -> Company | None:
    if not name or not str(name).strip():
        return None
    return add_company(session, {"name": str(name).strip()}).company


def update_company(session: Session, company: Company, data: dict[str, Any]) -> Company:
    cleaned = clean_company_data(data, creating=False)
    tags = cleaned.pop("tags", None)
    for key, value in cleaned.items():
        setattr(company, key, value)
    if tags is not None:
        set_tags(session, company, tags)
    touch(company)
    session.add(company)
    session.flush()
    return company


def get_company(session: Session, company_id: int) -> Company:
    return get_or_404(session, Company, company_id, "Company")


def list_companies(session: Session, *, q: str | None = None, limit: int = 500) -> list[Company]:
    stmt = select(Company).order_by(func.pylower(Company.name))
    if q:
        needle = q.strip().lower()
        stmt = stmt.where(or_(*[func.pylower(c).contains(needle) for c in (Company.name, Company.industry, Company.hq_city, Company.notes)]))
    return list(session.exec(stmt.limit(limit)).all())


def group_company_ids(session: Session, company: Company) -> list[int]:
    """Ids of every company in the same corporate group (just this one when no group is set)."""
    if not company.group_name:
        return [company.id]  # type: ignore[list-item]
    key = company_key(company.group_name)
    if not key:  # a group name of only punctuation matches nothing else
        return [company.id]  # type: ignore[list-item]
    return [c.id for c in session.exec(select(Company).where(col(Company.group_name).is_not(None))).all() if company_key(c.group_name) == key]  # type: ignore[misc]


def company_ids_matching(session: Session, name: str) -> list[int]:
    key = company_key(name)
    return [c.id for c in session.exec(select(Company).order_by(col(Company.id))).all() if company_key(c.name) == key]
