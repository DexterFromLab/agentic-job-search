"""Offer evaluations: add, validated batch import, export of batches for evaluator subagents.

Grades: A (strong match), B (good match), C (possible, long shot), X (not a fit).
The latest evaluation of an offer is its current one; history is kept.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlmodel import Session, col, select

from ..labels import LABELS
from ..models import Company, Evaluation, Offer
from ..timeutil import now_local
from .common import get_or_404
from .errors import ServiceError
from .salary import salary_period_state
from .text import fold

GRADES = tuple(LABELS["grade"])
RUBRIC_VERSION = "1"
EVALUATION_FIELDS = {
    "offer_id", "grade", "score", "reasons", "strengths", "gaps", "hard_blockers", "cv_track", "evaluator",
    "rubric_version",
}
# Accepted aliases in evaluator output.
ALIASES = {"id": "offer_id", "offer": "offer_id"}
TEXT_EXCERPT = 6000
# A hard blocker quotes the posting: `<rule>: "<verbatim quote>"` (straight or typographic quotes).
BLOCKER_QUOTE = re.compile(r"[\"“”„«»]([^\"“”„«»]*\w[^\"“”„«»]*)[\"“”„«»]")


def exclusions_fingerprint(exclusions: Iterable[Any] | None) -> str:
    """sha256 of the exclusions an evaluation was made with (order, case and accents ignored)."""
    items = sorted({fold(str(x)) for x in exclusions or [] if isinstance(x, str) and fold(x)})
    return hashlib.sha256(json.dumps(items, ensure_ascii=False).encode("utf-8")).hexdigest()


def blocker_has_quote(blocker: str) -> bool:
    return BLOCKER_QUOTE.search(blocker) is not None


def _normalize_row(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in row.items():
        out[ALIASES.get(key, key)] = value
    return out


def check_row(row: Any, index: int, *, strict: bool = False) -> tuple[dict[str, Any] | None, list[str]]:
    """Structural validation of one evaluation (no database access).

    ``strict`` (evaluator results: `ajs eval import`, `ajs validate evaluations`): grades
    A, B and C need reasons, and every hard blocker must quote the posting
    (`<rule>: "<quote>"`).
    """
    where = f"evaluation #{index + 1}"
    if not isinstance(row, dict):
        return None, [f"{where}: expected a JSON object"]
    data = _normalize_row(row)
    errors: list[str] = []
    unknown = sorted(set(data) - EVALUATION_FIELDS)
    if unknown:
        errors.append(f"{where}: unknown field(s) {', '.join(unknown)}")
    offer_id = data.get("offer_id")
    if isinstance(offer_id, str) and offer_id.isdigit():
        offer_id = int(offer_id)
        data["offer_id"] = offer_id
    if not isinstance(offer_id, int) or isinstance(offer_id, bool):
        errors.append(f"{where}: offer_id must be a number")
    grade = data.get("grade")
    if isinstance(grade, str):
        grade = grade.strip().upper()
        data["grade"] = grade
    if grade not in GRADES:
        errors.append(f"{where} (offer {offer_id}): grade must be one of {', '.join(GRADES)}")
    score = data.get("score")
    if score is not None and (not isinstance(score, (int, float)) or isinstance(score, bool) or not 0 <= score <= 100):
        errors.append(f"{where} (offer {offer_id}): score must be a number from 0 to 100")
    elif score is not None:
        data["score"] = int(round(score))
    blockers = data.get("hard_blockers", [])
    if blockers is None:
        blockers = []
    if not isinstance(blockers, list) or any(not isinstance(b, str) for b in blockers):
        errors.append(f"{where} (offer {offer_id}): hard_blockers must be a list of texts")
    data["hard_blockers"] = blockers if isinstance(blockers, list) else []
    for text_field in ("reasons", "strengths", "gaps", "cv_track", "evaluator", "rubric_version"):
        value = data.get(text_field)
        if isinstance(value, list):
            data[text_field] = "\n".join(f"- {v}" for v in value)
        elif value is not None and not isinstance(value, str):
            errors.append(f"{where}: {text_field} must be text")
    if data.get("grade") == "X" and not data["hard_blockers"] and not (data.get("reasons") or "").strip():
        errors.append(f"{where} (offer {offer_id}): grade X needs reasons or hard_blockers")
    if strict:
        if data.get("grade") in ("A", "B", "C") and not (data.get("reasons") or "").strip():
            errors.append(f"{where} (offer {offer_id}): grade {data['grade']} needs reasons (why this grade, citing the posting)")
        for blocker in data["hard_blockers"] if isinstance(data["hard_blockers"], list) else []:
            if isinstance(blocker, str) and not blocker_has_quote(blocker):
                errors.append(
                    f"{where} (offer {offer_id}): hard blocker without a quote from the posting: write it as "
                    f'<rule>: "<verbatim quote>" (got: {blocker[:80]!r})'
                )
    return data, errors


@dataclass
class ImportReport:
    rows: int = 0
    stored: list[int] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    requested: list[int] | None = None
    missing: list[int] = field(default_factory=list)
    unexpected: list[int] = field(default_factory=list)
    batch_id: str | None = None

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "batch_id": self.batch_id,
            "rows": self.rows,
            "stored_evaluation_ids": self.stored,
            "requested": len(self.requested) if self.requested is not None else None,
            "missing_offer_ids": self.missing,
            "unexpected_offer_ids": self.unexpected,
            "errors": self.errors,
            "warnings": self.warnings,
        }


def parse_import_document(document: Any) -> tuple[list[Any], str | None, list[int] | None]:
    """Accept a list of evaluations or ``{"batch_id", "evaluations", "requested_ids"?}``."""
    if isinstance(document, list):
        return document, None, None
    if isinstance(document, dict):
        rows = document.get("evaluations")
        if not isinstance(rows, list):
            raise ServiceError("Expected a list of evaluations or an object with an 'evaluations' list")
        requested = document.get("requested_ids") or document.get("offer_ids")
        return rows, document.get("batch_id"), [int(i) for i in requested] if requested else None
    raise ServiceError("Expected a list of evaluations or an object with an 'evaluations' list")


def validate_rows(
    session: Session | None,
    rows: list[Any],
    *,
    requested: list[int] | None = None,
    allow_partial: bool = False,
) -> tuple[list[dict[str, Any]], ImportReport]:
    """Check evaluator rows (strict rules). A requested offer without a row is an error
    unless ``allow_partial`` (then a warning)."""
    report = ImportReport(rows=len(rows), requested=requested)
    cleaned: list[dict[str, Any]] = []
    seen: dict[int, int] = {}
    for index, row in enumerate(rows):
        data, errors = check_row(row, index, strict=True)
        report.errors.extend(errors)
        if data is None or errors:
            continue
        offer_id = data["offer_id"]
        if offer_id in seen:
            report.errors.append(f"evaluation #{index + 1}: offer {offer_id} is evaluated twice in this file (also #{seen[offer_id] + 1})")
            continue
        seen[offer_id] = index
        if session is not None and session.get(Offer, offer_id) is None:
            report.errors.append(f"evaluation #{index + 1}: offer {offer_id} does not exist")
            continue
        cleaned.append(data)
    if requested is not None:
        got = set(seen)
        report.missing = sorted(set(requested) - got)
        report.unexpected = sorted(got - set(requested))
        if report.missing:
            message = f"{len(report.missing)} requested offer(s) have no evaluation: {report.missing[:20]}"
            if allow_partial:
                report.warnings.append(message + " (stored anyway: --allow-partial)")
            else:
                report.errors.append(message + "; evaluate them, or import with --allow-partial and evaluate them later")
        if report.unexpected:
            report.errors.append(f"offer(s) not in the requested batch: {report.unexpected[:20]}")
    return cleaned, report


def import_evaluations(
    session: Session,
    document: Any,
    *,
    requested: list[int] | None = None,
    evaluator: str | None = None,
    allow_partial: bool = False,
    exclusions: Iterable[Any] | None = None,
) -> ImportReport:
    """Validate everything first; store all rows or nothing.

    ``exclusions``: the profile exclusions the evaluator worked with (from the batch file
    when known, else the current profile); recorded as a fingerprint on each evaluation.
    """
    rows, batch_id, doc_requested = parse_import_document(document)
    cleaned, report = validate_rows(
        session, rows, requested=requested if requested is not None else doc_requested, allow_partial=allow_partial
    )
    report.batch_id = batch_id
    if not report.ok:
        return report
    fingerprint = exclusions_fingerprint(exclusions) if exclusions is not None else None
    unchanged = []
    for data in cleaned:
        if _same_as_current(session, data, fingerprint):
            unchanged.append(data["offer_id"])
            continue
        evaluation = _store(session, data, evaluator=evaluator, exclusions_sha256=fingerprint)
        report.stored.append(evaluation.id)  # type: ignore[arg-type]
    if unchanged:
        report.warnings.append(f"{len(unchanged)} evaluation(s) identical to the current one were skipped: {unchanged[:20]}")
    return report


_COMPARED = ("grade", "score", "reasons", "strengths", "gaps", "hard_blockers", "cv_track")


def _same_as_current(session: Session, data: dict[str, Any], fingerprint: str | None = None) -> bool:
    """True when the offer's current evaluation already says exactly this (re-imported file)
    and was made with the same exclusions."""
    current = latest_evaluation(session, data["offer_id"])
    if current is None:
        return False
    if fingerprint is not None and current.exclusions_sha256 != fingerprint:
        return False  # a re-evaluation under new exclusions is recorded even when the grade stays
    return all((getattr(current, key) or None) == (data.get(key) or None) for key in _COMPARED)


def _store(
    session: Session, data: dict[str, Any], *, evaluator: str | None, exclusions_sha256: str | None = None
) -> Evaluation:
    evaluation = Evaluation(
        **{k: v for k, v in data.items() if k in EVALUATION_FIELDS},
        exclusions_sha256=exclusions_sha256,
    )
    if evaluator and not evaluation.evaluator:
        evaluation.evaluator = evaluator
    if not evaluation.rubric_version:
        evaluation.rubric_version = RUBRIC_VERSION
    session.add(evaluation)
    session.flush()
    return evaluation


def add_evaluation(session: Session, data: dict[str, Any], *, exclusions: Iterable[Any] | None = None) -> Evaluation:
    """One evaluation (main agent, API, demo). ``exclusions``: the profile exclusions it was made with."""
    cleaned, errors = check_row(data, 0)
    if errors or cleaned is None:
        raise ServiceError("Invalid evaluation", details=[e.replace("evaluation #1: ", "") for e in errors])
    get_or_404(session, Offer, cleaned["offer_id"], "Offer")
    fingerprint = exclusions_fingerprint(exclusions) if exclusions is not None else None
    return _store(session, cleaned, evaluator=None, exclusions_sha256=fingerprint)


# ---------------------------------------------------------------------- queries


def latest_evaluation(session: Session, offer_id: int) -> Evaluation | None:
    return session.exec(
        select(Evaluation)
        .where(Evaluation.offer_id == offer_id)
        .order_by(col(Evaluation.created_at).desc(), col(Evaluation.id).desc())
    ).first()


def latest_by_offer(session: Session) -> dict[int, Evaluation]:
    latest: dict[int, Evaluation] = {}
    for evaluation in session.exec(select(Evaluation).order_by(col(Evaluation.created_at), col(Evaluation.id))).all():
        latest[evaluation.offer_id] = evaluation
    return latest


def list_current(session: Session, *, grades: list[str] | None = None) -> list[tuple[Evaluation, Offer]]:
    rows = []
    for offer_id, evaluation in latest_by_offer(session).items():
        if grades and evaluation.grade not in grades:
            continue
        offer = session.get(Offer, offer_id)
        if offer is not None:
            rows.append((evaluation, offer))
    order = {g: i for i, g in enumerate(GRADES)}
    rows.sort(key=lambda r: (order.get(r[0].grade, 9), -(r[0].score or 0), r[1].id))
    return rows


# ----------------------------------------------------------------------- export


def _excerpt(text: str, size: int = TEXT_EXCERPT) -> str:
    text = re.sub(r"[ \t]+", " ", text or "").strip()
    return text if len(text) <= size else text[:size] + " [...]"


def offer_packet(session: Session, offer: Offer) -> dict[str, Any]:
    company = session.get(Company, offer.company_id) if offer.company_id else None
    agency = session.get(Company, offer.agency_id) if offer.agency_id else None
    sections = [
        ("Description", offer.description),
        ("Responsibilities", offer.responsibilities),
        ("Requirements", offer.requirements),
        ("Technologies", offer.tech_stack),
    ]
    text = "\n\n".join(f"{title}:\n{body}" for title, body in sections if body)
    return {
        "offer_id": offer.id,
        "title": offer.title,
        "company": company.name if company else None,
        "agency": agency.name if agency else None,
        "url": offer.url,
        "location": offer.location,
        "country": offer.country,
        "remote_mode": offer.remote_mode,
        "seniority": offer.seniority,
        "contract_type": offer.contract_type,
        "language": offer.language,
        "salary": {
            "min": offer.salary_min,
            "max": offer.salary_max,
            "currency": offer.salary_currency,
            "period": offer.salary_period,
            # "stated", "inferred" (period read from the size of the amounts) or "unknown" (no monthly values).
            "period_status": salary_period_state(offer),
            "period_inferred": offer.salary_period_inferred,
            "basis": offer.salary_basis,
            "monthly_min": offer.salary_monthly_min,
            "monthly_max": offer.salary_monthly_max,
            "monthly_currency": offer.salary_monthly_currency,
        },
        "text": _excerpt(text),
    }


def candidate_summary(profile: dict[str, Any], master_cv: dict[str, Any] | None) -> dict[str, Any]:
    """What an evaluator needs to know about the candidate (no contact details)."""
    summary: dict[str, Any] = {
        "target": profile.get("target", {}),
        "market": {k: v for k, v in (profile.get("market") or {}).items() if k != "sources"},
        "compensation": {
            k: v for k, v in (profile.get("compensation") or {}).items() if k in ("currency", "minimum_monthly", "contract_types")
        },
        "exclusions": profile.get("exclusions", []),
        "document_languages": (profile.get("candidate") or {}).get("document_languages", []),
    }
    if master_cv:
        # Confirmed facts only, without name, contact details or do_not_mention topics.
        from ..cv.schema import candidate_summary as cv_summary

        summary["experience"] = cv_summary(master_cv)
    return summary


def export_batches(
    session: Session,
    *,
    out_dir: Path,
    profile: dict[str, Any],
    master_cv: dict[str, Any] | None = None,
    statuses: list[str] | None = None,
    batch_size: int = 10,
    include_evaluated: bool = False,
    only_stale: bool = False,
    limit: int | None = None,
) -> dict[str, Any]:
    """Batch files for evaluators. ``only_stale``: only offers whose current evaluation was
    made with other exclusions than the profile has now (re-evaluation after a change)."""
    if batch_size < 1:
        raise ServiceError("batch size must be at least 1")
    statuses = statuses or ["new"]
    current = latest_by_offer(session)
    evaluated = set(current) if not (include_evaluated or only_stale) else set()
    stmt = (
        select(Offer)
        .where(col(Offer.triage_status).in_(statuses), col(Offer.duplicate_of_id).is_(None), Offer.live_status != "expired")
        .order_by(col(Offer.id))
    )
    offers = [o for o in session.exec(stmt).all() if o.id not in evaluated]
    if only_stale:
        fingerprint = exclusions_fingerprint(profile.get("exclusions"))
        offers = [o for o in offers if o.id in current and is_stale(current[o.id], fingerprint)]
    if limit:
        offers = offers[:limit]
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = now_local().strftime("%Y%m%d-%H%M%S")
    candidate = candidate_summary(profile, master_cv)
    batches = []
    for start in range(0, len(offers), batch_size):
        chunk = offers[start : start + batch_size]
        number = start // batch_size + 1
        batch_id = f"eval-{stamp}-{number:03d}"
        path = out_dir / f"{batch_id}.json"
        document = {
            "batch_id": batch_id,
            "created_at": now_local().isoformat(),
            "rubric_version": RUBRIC_VERSION,
            "instructions": (
                "Evaluate every offer below for the candidate. Return JSON: "
                '{"batch_id": "<same id>", "evaluations": [{"offer_id": 1, "grade": "A|B|C|X", "score": 0-100, '
                '"reasons": "...", "strengths": "...", "gaps": "...", "hard_blockers": [], "cv_track": "..."}]}. '
                "One entry per offer, no extra offers. Grade X when an exclusion or a hard blocker applies. "
                "Use only facts from the offer text and the candidate summary; say when information is missing."
            ),
            "result_file": str(out_dir / f"{batch_id}.result.json"),
            "requested_ids": [o.id for o in chunk],
            "candidate": candidate,
            "offers": [offer_packet(session, o) for o in chunk],
        }
        path.write_text(json.dumps(document, ensure_ascii=False, indent=2, default=_json_default), encoding="utf-8")
        batches.append({"batch_id": batch_id, "file": str(path), "offer_ids": document["requested_ids"]})
    return {"out_dir": str(out_dir), "offers": len(offers), "batches": batches}


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def find_batch_file(result_path: Path, batch_id: str | None) -> Path | None:
    """Locate the exported batch next to a result file (``<batch_id>.json``)."""
    if not batch_id:
        return None
    candidate = result_path.parent / f"{batch_id}.json"
    return candidate if candidate.is_file() and candidate.resolve() != result_path.resolve() else None


def _read_batch(batch_path: Path) -> dict[str, Any]:
    try:
        document = json.loads(batch_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ServiceError(f"Cannot read batch file {batch_path}: {exc}") from exc
    if not isinstance(document, dict):
        raise ServiceError(f"{batch_path} is not an exported batch (expected a JSON object)")
    return document


def requested_ids_from_batch(batch_path: Path) -> list[int]:
    ids = _read_batch(batch_path).get("requested_ids")
    if not isinstance(ids, list):
        raise ServiceError(f"{batch_path} has no requested_ids list")
    return [int(i) for i in ids]


def exclusions_from_batch(batch_path: Path) -> list[str] | None:
    """The exclusions the evaluator saw (the batch's candidate summary), or None when absent."""
    candidate = _read_batch(batch_path).get("candidate")
    exclusions = candidate.get("exclusions") if isinstance(candidate, dict) else None
    return list(exclusions) if isinstance(exclusions, list) else None


def is_stale(evaluation: Evaluation, current_fingerprint: str) -> bool:
    """True when the evaluation was not made with the current exclusions (or this is unknown)."""
    return evaluation.exclusions_sha256 != current_fingerprint
