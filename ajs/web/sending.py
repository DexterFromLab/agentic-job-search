"""Where each draft stands, what the user needs to send an approved package, and
the claim-audit problems behind an approval warning, in plain words.

Read-only helpers shared by the Applications page (``routes.py``) and the approval
page (``approvals.py``). Nothing here creates, changes or uses an approval: the
"I have sent it" button goes through :func:`ajs.services.approvals.mark_sent`, which
uses a valid ``user_submits`` approval, closes the package decisions and locks the
documents that went out.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from sqlmodel import Session

from ..config import DataPaths
from ..labels import AUDIT_REASONS
from ..models import Application, ApplicationPackage, CvVersion
from ..services import approvals as approval_service
from ..services import packages as package_service
from ..services.errors import ServiceError
from ..services.profile import policies

# Audit severities that flag a document (ajs.cv.audit: error, needs_confirmation).
FLAGGING = ("error", "needs_confirmation")

# What the Applications page says about a draft, by state.
STATES = ("ready", "automation", "automation_not_allowed", "waiting", "changed", "blocked", "preparing")


# --------------------------------------------------------------------------- letter text


def markdown_to_plain(text: str) -> str:
    """Show a Markdown letter the way the employer reads it: no backslash line breaks or ** markers."""
    text = re.sub(r"\\\n", "\n", text)  # hard line break "\<newline>"
    text = re.sub(r" {2,}\n", "\n", text)  # hard line break "two spaces<newline>"
    text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), text)
    return text


def letter_text(path: Path | None) -> str | None:
    if path is None or not path.is_file():
        return None
    try:
        if path.suffix.lower() == ".pdf":
            from ..cv.importer import extract_text

            text = extract_text(path).text
        else:
            text = path.read_text(encoding="utf-8", errors="replace")
            if path.suffix.lower() == ".md":
                text = markdown_to_plain(text)
    except Exception:  # noqa: BLE001 - shown as "could not read" on the page
        return "(the letter could not be read as text; open the file)"
    return text[:20000]


# --------------------------------------------------------------------------- send kit


def send_kit(paths: DataPaths, package: ApplicationPackage) -> dict[str, Any]:
    """Everything the user copies or attaches, taken from the sealed package files only."""
    meta = package_service.package_meta(package)
    answers = package_service.read_answers_file(paths, package)
    letter = None
    if package.letter_sha256:
        try:
            letter = letter_text(package_service.package_file(paths, package, "letter"))
        except ServiceError:
            letter = None
    return {
        "package_id": package.id,
        "number": meta.get("number"),
        "target_url": package.target_url,
        "cv_file": meta.get("cv_file"),
        "letter": letter,
        "letter_file": meta.get("letter_file"),
        "questions": [a for a in answers if a["kind"] != "consent"],
        "consents": [a for a in answers if a["kind"] == "consent"],
    }


def draft_state(session: Session, paths: DataPaths | None, app: Application, profile: dict[str, Any]) -> dict[str, Any]:
    """Where a draft stands on the way to being sent (see :data:`STATES`)."""
    package = package_service.current_package(session, app.id) if paths is not None else None  # type: ignore[arg-type]
    if package is None or paths is None:
        return {"state": "preparing", "package": None}
    out: dict[str, Any] = {"package": package, "number": package_service.package_number(package)}
    blocked = package_service.duplicate_problems(session, app)
    verification = package_service.verify_package(session, paths, package)
    if blocked:
        return {**out, "state": "blocked", "problems": blocked}
    if not verification.ok:
        return {**out, "state": "changed", "problems": verification.problems}
    recomputed = verification.recomputed_hash
    if approval_service.valid_approval(session, package, recomputed, "user_submits") is not None:
        return {**out, "state": "ready", "kit": send_kit(paths, package)}
    if approval_service.valid_approval(session, package, recomputed, "automation_submits") is not None:
        allowed = policies(profile).get("autonomy") == "submit_with_approval"
        return {**out, "state": "automation" if allowed else "automation_not_allowed"}
    return {**out, "state": "waiting"}


# --------------------------------------------------------------------------- claim-audit details


def _master(paths: DataPaths | None) -> Any:
    if paths is None or not paths.master_cv_file.is_file():
        return None
    try:
        from ..cv.schema import load_master

        return load_master(paths.master_cv_file, strict=False)
    except Exception:  # noqa: BLE001 - without the master CV, fact texts are simply not shown
        return None


def _fact_text(master: Any, fact_id: str | None) -> str | None:
    if master is None or not fact_id:
        return None
    from ..cv.schema import fact_label

    fact = master.fact(fact_id)
    return fact_label(fact) if fact is not None else None


def audit_problems(audit: dict[str, Any] | None, master: Any) -> list[dict[str, Any]]:
    """Flagging findings grouped by the sentence they are about: [{quote, reasons: [text]}].

    ``quote`` is the exact sentence of the document, or the text of the master CV fact
    when the finding names only a fact. Reasons come from :data:`ajs.labels.AUDIT_REASONS`;
    an unknown code falls back to the audit's own message.
    """
    if not isinstance(audit, dict):
        return []
    groups: dict[str, dict[str, list[str]]] = {}
    fallback: dict[str, list[str]] = {}
    for finding in audit.get("findings") or []:
        if not isinstance(finding, dict) or finding.get("severity") not in FLAGGING:
            continue
        quote = (finding.get("sentence") or _fact_text(master, finding.get("fact_id")) or "").strip()
        code = str(finding.get("code") or "")
        by_code = groups.setdefault(quote, {})
        if code in AUDIT_REASONS:
            terms = by_code.setdefault(code, [])
            term = str(finding.get("term") or "").strip()
            if term and term not in terms:
                terms.append(term)
        else:
            message = str(finding.get("message") or code)
            if message not in fallback.setdefault(quote, []):
                fallback[quote].append(message)
    out = []
    for quote in dict.fromkeys([*groups, *fallback]):
        reasons = [f"{AUDIT_REASONS[c]}: {', '.join(t)}." if t else f"{AUDIT_REASONS[c]}." for c, t in groups.get(quote, {}).items()]
        reasons += fallback.get(quote, [])
        out.append({"quote": quote or None, "reasons": reasons})
    return out


def _letter_audit(paths: DataPaths, package: ApplicationPackage) -> dict[str, Any] | None:
    number = package_service.package_meta(package).get("letter_number")
    if not number:
        return None
    from ..services.documents import get_letter

    try:
        letter = get_letter(paths, package.application_id, int(number))
        return json.loads((Path(letter["dir"]) / "audit.json").read_text(encoding="utf-8"))
    except (ServiceError, OSError, ValueError, KeyError, TypeError):
        return None


def warning_items(
    session: Session, paths: DataPaths | None, package: ApplicationPackage, cv: CvVersion | None, warnings: list[str]
) -> list[dict[str, Any]]:
    """The package warnings, each with the concrete claim-audit problems behind it (if any).

    The texts of ``warnings`` come from ``apply prepare`` and are shown as they are.
    """
    master = None
    items = []
    for text in warnings:
        details: list[dict[str, Any]] = []
        # `apply prepare` refuses unaccepted CV and letter flags, so a package carries only flags the user accepted.
        if text.startswith("the CV") and "claim" in text and cv is not None and cv.audit_status in ("flagged", "accepted_by_user"):
            master = master or _master(paths)
            details = audit_problems(cv.audit_json, master)
        elif text.startswith("the letter") and "claim" in text and paths is not None:
            master = master or _master(paths)
            details = audit_problems(_letter_audit(paths, package), master)
        # "answers: …" / "your answers: …" are single claim-audit findings that prepare lists as they are.
        claims = bool(details) or "claim" in text or text.startswith(("letter: ", "answers: ", "your answers: "))
        items.append({"text": text, "details": details, "claims": claims})
    return items
