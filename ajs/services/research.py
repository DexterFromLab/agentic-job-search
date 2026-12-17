"""Research notes and flags from the company-researcher subagent (or typed by hand).

Accepted documents:

* a list of notes: ``[{company | company_id, offer_id?, kind, title, content, source_url,
  source_name, published_at?, reliability}, ...]``
* the company-researcher output: ``{company_name, company_id?, company_fields?, notes: [...],
  flags: [...]}``. ``company_fields`` only fill fields that are still empty; existing
  values are never overwritten.

Everything is validated first and stored all-or-nothing. A note with the same company,
offer, title and source as an existing note is not stored again.
"""

from __future__ import annotations

from typing import Any

from sqlmodel import Session, col, select

from ..models import Company, Flag, Offer, ResearchNote
from .common import check_choice, coerce_datetime, reject_unknown
from .companies import COMPANY_FIELDS, find_or_create, normalize_text, update_company
from .errors import ServiceError
from .secret_check import refuse_secrets

NOTE_KEYS = {"company", "company_id", "offer_id", "kind", "title", "content", "source_url", "source_name", "published_at", "reliability", "text"}
FLAG_KEYS = {"kind", "text", "source", "source_url", "offer_id"}
DOCUMENT_KEYS = {
    "company_name", "company_id", "company", "researched_at", "company_fields", "notes", "flags", "people",
    "questions_to_ask", "not_established", "sources_checked", "budget_used", "offer_id",
}


def _company(session: Session, company_id: Any, name: Any, where: str, *, create: bool) -> Company | None:
    if company_id is not None:
        if not isinstance(company_id, int) or isinstance(company_id, bool):
            raise ServiceError(f"{where}: company_id must be a number")
        company = session.get(Company, company_id)
        if company is None:
            raise ServiceError(f"{where}: company {company_id} does not exist")
        return company
    if isinstance(name, str) and name.strip():
        return find_or_create(session, name) if create else None
    return None


def _offer(session: Session, offer_id: Any, where: str) -> Offer | None:
    if offer_id is None:
        return None
    if not isinstance(offer_id, int) or isinstance(offer_id, bool) or session.get(Offer, offer_id) is None:
        raise ServiceError(f"{where}: offer {offer_id} does not exist")
    return session.get(Offer, offer_id)


def _key(company_id: int | None, offer_id: int | None, title: str | None, source_url: str | None, content: str) -> tuple:
    return (company_id, offer_id, normalize_text(title or ""), (source_url or "").strip().rstrip("/"), "" if title or source_url else normalize_text(content))


def _note_rows(document: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    """Split a document into (notes, flags, document-level fields)."""
    if isinstance(document, list):
        return list(document), [], {}
    if isinstance(document, dict):
        if "notes" in document or "flags" in document or "company_fields" in document:
            reject_unknown(document, DOCUMENT_KEYS, "research document")
            notes, flags = document.get("notes") or [], document.get("flags") or []
            if not isinstance(notes, list) or not isinstance(flags, list):
                raise ServiceError("research document: notes and flags must be lists")
            return notes, flags, document
        return [document], [], {}
    raise ServiceError("Expected a JSON list of notes or a research document with 'notes'")


def import_research(session: Session, document: Any) -> dict[str, Any]:
    """Validate and store notes (and flags, and empty company fields). Raises on any error."""
    notes, flags, doc = _note_rows(document)
    errors: list[str] = []
    doc_company: Company | None = None
    if doc:
        try:
            doc_company = _company(session, doc.get("company_id"), doc.get("company_name") or doc.get("company"), "research document", create=True)
        except ServiceError as exc:
            errors.append(exc.message)

    existing = {
        _key(n.company_id, n.offer_id, n.title, n.source_url, n.content)
        for n in session.exec(select(ResearchNote)).all()
    }
    seen: set[tuple] = set()
    stored: list[int] = []
    duplicates: list[int] = []
    for index, raw in enumerate(notes):
        where = f"note #{index + 1}"
        if not isinstance(raw, dict):
            errors.append(f"{where}: expected a JSON object")
            continue
        # Outside the per-row error list: a secret stops the whole import (exit 2), nothing is stored.
        refuse_secrets(where, {k: raw.get(k) for k in ("title", "content", "text", "source_url", "source_name")})
        try:
            reject_unknown(raw, NOTE_KEYS, where)
            company = _company(session, raw.get("company_id"), raw.get("company"), where, create=True) or doc_company
            offer = _offer(session, raw.get("offer_id", doc.get("offer_id")), where)
            if company is None and offer is None:
                raise ServiceError(f"{where}: give company, company_id or offer_id")
            kind = raw.get("kind") or "other"
            check_choice("note_kind", kind, f"{where} kind")
            reliability = raw.get("reliability") or "medium"
            check_choice("reliability", reliability, f"{where} reliability")
            content = (raw.get("content") or raw.get("text") or "").strip()
            if not content:
                raise ServiceError(f"{where}: content is required")
            published = coerce_datetime(raw.get("published_at"), f"{where} published_at") if raw.get("published_at") else None
            company_id = company.id if company else (offer.company_id if offer else None)
            key = _key(company_id, offer.id if offer else None, raw.get("title"), raw.get("source_url"), content)
            if key in existing or key in seen:
                duplicates.append(index + 1)
                continue
            seen.add(key)
            note = ResearchNote(
                company_id=company_id,
                offer_id=offer.id if offer else None,
                kind=kind,
                title=(raw.get("title") or "").strip() or None,
                content=content,
                source_url=(raw.get("source_url") or "").strip() or None,
                source_name=(raw.get("source_name") or "").strip() or None,
                published_at=published,
                reliability=reliability,
            )
            session.add(note)
            session.flush()
            stored.append(note.id)  # type: ignore[arg-type]
        except ServiceError as exc:
            errors.append(exc.message if exc.message.startswith(where) else f"{where}: {exc.message}")

    flag_ids: list[int] = []
    for index, raw in enumerate(flags):
        where = f"flag #{index + 1}"
        try:
            if not isinstance(raw, dict):
                raise ServiceError(f"{where}: expected a JSON object")
            reject_unknown(raw, FLAG_KEYS, where)
            check_choice("flag_kind", raw.get("kind"), f"{where} kind")
            text = (raw.get("text") or "").strip()
            if raw.get("kind") is None or not text:
                raise ServiceError(f"{where}: kind (green or red) and text are required")
            offer = _offer(session, raw.get("offer_id"), where)
            if doc_company is None and offer is None:
                raise ServiceError(f"{where}: the document needs company_name or company_id")
            owner = {"offer_id": offer.id} if offer else {"company_id": doc_company.id}  # type: ignore[union-attr]
            already = session.exec(
                select(Flag).where(Flag.kind == raw["kind"], Flag.text == text, *(getattr(Flag, k) == v for k, v in owner.items()))
            ).first()
            if already is not None:
                continue
            flag = Flag(kind=raw["kind"], text=text, source=(raw.get("source_url") or raw.get("source") or None), **owner)
            session.add(flag)
            session.flush()
            flag_ids.append(flag.id)  # type: ignore[arg-type]
        except ServiceError as exc:
            errors.append(exc.message if exc.message.startswith(where) else f"{where}: {exc.message}")

    filled: list[str] = []
    fields = doc.get("company_fields") if doc else None
    if fields and doc_company is not None:
        if not isinstance(fields, dict):
            errors.append("company_fields: expected an object")
        else:
            updates = {
                k: v for k, v in fields.items()
                if k in COMPANY_FIELDS and k != "name" and v not in (None, "", []) and getattr(doc_company, k, None) in (None, "")
            }
            try:
                if updates:
                    update_company(session, doc_company, updates)
                    filled = sorted(updates)
            except ServiceError as exc:
                errors.append(f"company_fields: {exc.message}")

    if errors:
        raise ServiceError(f"Nothing stored: {len(errors)} problem(s) in the research file", details=errors)
    return {
        "ok": True,
        "company_id": doc_company.id if doc_company else None,
        "stored_note_ids": stored,
        "duplicate_notes": duplicates,
        "stored_flag_ids": flag_ids,
        "company_fields_filled": filled,
    }


def list_research(session: Session, *, company_id: int | None = None, offer_id: int | None = None, limit: int = 200) -> list[ResearchNote]:
    query = select(ResearchNote)
    if company_id is not None:
        query = query.where(ResearchNote.company_id == company_id)
    if offer_id is not None:
        query = query.where(ResearchNote.offer_id == offer_id)
    return list(session.exec(query.order_by(col(ResearchNote.collected_at).desc(), col(ResearchNote.id).desc()).limit(limit)).all())
