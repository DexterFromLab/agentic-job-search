"""Application packages: exactly what would be sent, sealed by a hash.

A package is the CV file, the optional letter, the form answers and the target
URL of one application. :func:`prepare_package` copies the files into
``artifacts/applications/<application_id>/package-<n>/``, makes them read-only,
records the sha256 of each file and the ``package_hash``::

    sha256(canonical JSON of {application_id, offer_id, cv_version_id,
                              cv_sha256, letter_sha256, answers_sha256, target_url})

A newer package supersedes the older ones, so approvals given for an older
package stop being valid. :func:`verify_package` recomputes every hash from the
files on disk: any change (a CV re-rendered in place, an edited letter, a new
answer, another URL) yields a different hash and the approval no longer matches.

This module never creates approvals (see ``docs/approval-gate.md``).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from sqlmodel import Session, col, select

from ..config import DEFAULT_PORT, DataPaths
from ..models import Application, ApplicationPackage, Company, CvVersion, Decision, Offer, Submission
from ..timeutil import now_utc
from .applications import OPEN_STATUSES, add_event, sent_evidence
from .companies import stop_message, stopped_company
from .common import get_or_404
from .decisions import add_decision, cancel_decision
from .errors import PolicyBlocked, ServiceError
from .profile import load_profile, policies

ANSWER_SOURCES = ("standard_answers", "master_cv", "user", "policy", "agent_draft")
SOURCE_ALIASES = {
    "standard_answer": "standard_answers",
    "profile": "standard_answers",
    "cv": "master_cv",
    "policies": "policy",
    "draft": "agent_draft",
    "agent": "agent_draft",
}
ANSWER_KINDS = ("text", "choice", "checkbox", "consent", "file")
CONSENT_KINDS = ("required", "optional")
ANSWER_KEYS = {
    "question", "answer", "source", "required", "confirmed", "kind", "consent", "field", "options", "note",
    "max_length", "field_type",
}
LETTER_SUFFIXES = {".pdf", ".txt", ".md"}
ANSWERS_FILE = "answers.json"
MANIFEST_FILE = "manifest.json"
APPROVAL_PATH = "/approvals/"


# --------------------------------------------------------------------------- hashing


def canonical_json(data: Any) -> bytes:
    """Deterministic JSON bytes (sorted keys, no whitespace, UTF-8)."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            digest.update(chunk)
    return digest.hexdigest()


def compute_package_hash(
    *,
    application_id: int,
    offer_id: int,
    cv_version_id: int | None,
    cv_sha256: str | None,
    letter_sha256: str | None,
    answers_sha256: str | None,
    target_url: str | None,
) -> str:
    return sha256_bytes(
        canonical_json(
            {
                "application_id": application_id,
                "offer_id": offer_id,
                "cv_version_id": cv_version_id,
                "cv_sha256": cv_sha256,
                "letter_sha256": letter_sha256,
                "answers_sha256": answers_sha256,
                "target_url": target_url,
            }
        )
    )


def short_hash(value: str | None) -> str:
    return (value or "")[:12]


# --------------------------------------------------------------------------- dashboard address


def dashboard_port(paths: DataPaths | None) -> int:
    """Port of the running dashboard (from its pid file), else the default port."""
    if paths is not None:
        try:
            info = json.loads((paths.run_dir / "dashboard.json").read_text(encoding="utf-8"))
            port = int(info.get("port"))
            if 0 < port < 65536:
                return port
        except (OSError, ValueError, TypeError, AttributeError, json.JSONDecodeError):
            pass
    return DEFAULT_PORT


def approval_url(paths: DataPaths | None, package_id: int) -> str:
    return f"http://127.0.0.1:{dashboard_port(paths)}{APPROVAL_PATH}{package_id}"


LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0", "[::1]"}


def is_dashboard_url(url: str, paths: DataPaths | None = None) -> bool:
    """True for the dashboard origin (any loopback host on the dashboard port) or any approval page."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError:
        return True  # unparseable: refuse
    if host not in LOOPBACK_HOSTS and not host.startswith("127."):
        return False
    if parts.path.startswith(APPROVAL_PATH.rstrip("/")) or parts.path.startswith("/settings"):
        return True
    return port in {DEFAULT_PORT, dashboard_port(paths)}


# --------------------------------------------------------------------------- answers


def _fold(text: Any) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def normalize_answers(raw: Any) -> list[dict[str, Any]]:
    """Validate the answers file format and return normalized items (ServiceError on format errors).

    Accepted: a JSON list of items, or ``{"answers": [...]}``. Item keys: ``question`` (as shown
    on the form, required), ``answer`` (text, true/false, list of texts or null), ``source``
    (standard_answers | master_cv | user | policy | agent_draft), ``required`` (bool),
    ``confirmed`` (bool, the user confirmed an agent draft), ``kind`` (text | choice | checkbox |
    consent | file), ``consent`` (required | optional, for consents), optional ``field`` (exact
    label or field name on the form), ``options``, ``max_length``, ``note``.
    """
    items = raw.get("answers") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        raise ServiceError('answers: expected a JSON list of items (or {"answers": [...]})')
    errors: list[str] = []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for n, item in enumerate(items, start=1):
        where = f"answers[{n}]"
        if not isinstance(item, dict):
            errors.append(f"{where}: expected an object")
            continue
        unknown = sorted(set(item) - ANSWER_KEYS)
        if unknown:
            errors.append(f"{where}: unknown key(s) {', '.join(unknown)}")
        question = item.get("question")
        if not isinstance(question, str) or not question.strip():
            errors.append(f"{where}: 'question' (the text shown on the form) is required")
            continue
        source = SOURCE_ALIASES.get(str(item.get("source") or ""), item.get("source"))
        if source not in ANSWER_SOURCES:
            errors.append(f"{where} ({question[:40]}): source must be one of {', '.join(ANSWER_SOURCES)}")
        kind = item.get("kind") or "text"
        if kind not in ANSWER_KINDS:
            errors.append(f"{where} ({question[:40]}): kind must be one of {', '.join(ANSWER_KINDS)}")
        required = item.get("required", False)
        if not isinstance(required, bool):
            errors.append(f"{where} ({question[:40]}): 'required' must be true or false")
        confirmed = item.get("confirmed", False)
        if not isinstance(confirmed, bool):
            errors.append(f"{where} ({question[:40]}): 'confirmed' must be true or false")
        answer = item.get("answer")
        if not (answer is None or isinstance(answer, (str, bool, int, float)) or (
            isinstance(answer, list) and all(isinstance(a, str) for a in answer)
        )):
            errors.append(f"{where} ({question[:40]}): 'answer' must be text, true/false, a list of texts or null")
        consent = item.get("consent")
        if kind == "consent":
            consent = consent or ("required" if required else "optional")
            if consent not in CONSENT_KINDS:
                errors.append(f"{where} ({question[:40]}): consent must be 'required' or 'optional'")
            if answer is not None and not isinstance(answer, bool):
                errors.append(f"{where} ({question[:40]}): a consent answer is true (tick) or false (leave unticked)")
        max_length = item.get("max_length")
        if max_length is not None and not (isinstance(max_length, int) and max_length > 0):
            errors.append(f"{where} ({question[:40]}): max_length must be a positive whole number")
        key = _fold(item.get("field") or question)
        if key in seen:
            errors.append(f"{where} ({question[:40]}): the same question appears twice")
        seen.add(key)
        normalized = {
            "question": question.strip(),
            "answer": answer,
            "source": source,
            "required": bool(required),
            "confirmed": bool(confirmed),
            "kind": kind,
        }
        if kind == "consent":
            normalized["consent"] = consent
        for extra in ("field", "options", "note", "max_length", "field_type"):
            if item.get(extra) not in (None, "", []):
                normalized[extra] = item[extra]
        out.append(normalized)
    if errors:
        raise ServiceError("The answers file has format errors; nothing was prepared.", details=errors)
    return out


def _empty(answer: Any) -> bool:
    return answer is None or (isinstance(answer, str) and not answer.strip()) or answer == []


def answers_policy_problems(items: list[dict[str, Any]], profile: dict[str, Any]) -> list[str]:
    """Problems that only the user can solve (prepare refuses with exit code 2)."""
    consent_policy = policies(profile).get("optional_consents") or "ask"
    problems: list[str] = []
    for item in items:
        q = item["question"][:80]
        if item["kind"] == "consent":
            if item.get("consent") == "optional" and item["answer"] is True:
                if consent_policy == "decline" and item["source"] != "user":
                    problems.append(f"'{q}': optional consent ticked although your policy is to decline them")
                elif consent_policy == "ask" and item["source"] != "user":
                    problems.append(f"'{q}': optional consent; your policy says ask first (mark source 'user' after asking)")
            if item.get("consent") == "optional" and item["answer"] is None:
                problems.append(f"'{q}': optional consent without a decision (true or false)")
            if item.get("consent") == "required" and item["answer"] is not True:
                problems.append(f"'{q}': the form requires this consent; without it the application cannot be sent")
            continue
        if item["source"] == "agent_draft" and not item["confirmed"] and (item["required"] or not _empty(item["answer"])):
            problems.append(f"'{q}': drafted by the assistant and not confirmed by the user")
        elif item["required"] and _empty(item["answer"]):
            problems.append(f"'{q}': required question without an answer")
        max_length = item.get("max_length")
        if max_length and isinstance(item["answer"], str) and len(item["answer"]) > max_length:
            problems.append(f"'{q}': answer has {len(item['answer'])} characters, the form allows {max_length}")
    return problems


def answer_text(item: dict[str, Any]) -> str:
    answer = item.get("answer")
    if isinstance(answer, bool):
        return "yes (tick)" if answer else "no (leave unticked)"
    if isinstance(answer, list):
        return ", ".join(answer)
    return "" if answer is None else str(answer)


# --------------------------------------------------------------------------- package files


@dataclass
class Verification:
    ok: bool
    recomputed_hash: str | None
    problems: list[str] = field(default_factory=list)
    files: dict[str, str | None] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "recomputed_hash": self.recomputed_hash, "problems": self.problems, "files": self.files}


def package_meta(package: ApplicationPackage) -> dict[str, Any]:
    data = package.answers if isinstance(package.answers, dict) else {}
    meta = data.get("package")
    return meta if isinstance(meta, dict) else {}


def answer_items(package: ApplicationPackage) -> list[dict[str, Any]]:
    data = package.answers if isinstance(package.answers, dict) else {}
    items = data.get("items")
    return list(items) if isinstance(items, list) else []


def package_dir(paths: DataPaths, package: ApplicationPackage) -> Path:
    rel = package_meta(package).get("dir") or ""
    root = paths.artifacts_dir.resolve()
    path = (root / rel).resolve()
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ServiceError(f"Package {package.id}: its folder is outside the data home's artifacts") from exc
    return path


def package_file(paths: DataPaths, package: ApplicationPackage, role: str) -> Path | None:
    """Path of the package's ``cv``, ``letter`` or ``answers`` file (None when the package has none)."""
    name = package_meta(package).get(f"{role}_file")
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        return None
    return package_dir(paths, package) / name


def package_number(package: ApplicationPackage) -> int:
    return int(package_meta(package).get("number") or 0)


def read_answers_file(paths: DataPaths, package: ApplicationPackage) -> list[dict[str, Any]]:
    """Answers as stored in the package file (the hashed bytes), [] when the package has none."""
    path = package_file(paths, package, "answers")
    if path is None or not path.is_file():
        return []
    try:
        return normalize_answers(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, ServiceError):
        return []


def verify_package(session: Session, paths: DataPaths, package: ApplicationPackage) -> Verification:
    """Recompute every file hash and the package hash from what is on disk now."""
    problems: list[str] = []
    app = session.get(Application, package.application_id)
    if app is None:
        return Verification(False, None, ["the application no longer exists"])
    if package.superseded_at is not None:
        problems.append("a newer package replaced this one")
    offer = session.get(Offer, app.offer_id)
    stopped = stopped_company(session, offer) if offer is not None else None
    if stopped is not None:
        problems.append(f"you stopped applying to {stopped.name}: {stopped.stop_reason}")
    files: dict[str, str | None] = {}

    def check(role: str, expected: str | None) -> str | None:
        if expected is None:
            return None
        try:
            path = package_file(paths, package, role)
        except ServiceError as exc:
            problems.append(exc.message)
            return None
        if path is None or not path.is_file():
            problems.append(f"the {role} file of the package is missing")
            return None
        actual = sha256_file(path)
        files[role] = str(path)
        if actual != expected:
            problems.append(f"the {role} file changed after the package was prepared")
        return actual

    cv_sha = check("cv", package.cv_sha256)
    letter_sha = check("letter", package.letter_sha256)
    answers_sha = check("answers", package.answers_sha256)
    if package.cv_sha256 is None:
        problems.append("the package has no CV")
    recomputed = compute_package_hash(
        application_id=app.id,  # type: ignore[arg-type]
        offer_id=app.offer_id,
        cv_version_id=package.cv_version_id,
        cv_sha256=cv_sha,
        letter_sha256=letter_sha,
        answers_sha256=answers_sha,
        target_url=package.target_url,
    )
    if recomputed != package.package_hash and not problems:
        problems.append("the package no longer matches its seal (application, offer or link changed)")
    return Verification(not problems and recomputed == package.package_hash, recomputed, problems, files)


# --------------------------------------------------------------------------- queries


def packages_of(session: Session, application_id: int) -> list[ApplicationPackage]:
    return list(
        session.exec(
            select(ApplicationPackage)
            .where(ApplicationPackage.application_id == application_id)
            .order_by(col(ApplicationPackage.id))
        ).all()
    )


def current_package(session: Session, application_id: int) -> ApplicationPackage | None:
    return session.exec(
        select(ApplicationPackage)
        .where(ApplicationPackage.application_id == application_id, col(ApplicationPackage.superseded_at).is_(None))
        .order_by(col(ApplicationPackage.id).desc())
    ).first()


def pending_packages(session: Session) -> list[ApplicationPackage]:
    """Current packages of draft applications (candidates for the approvals page)."""
    return list(
        session.exec(
            select(ApplicationPackage)
            .join(Application, col(Application.id) == ApplicationPackage.application_id)
            .where(col(ApplicationPackage.superseded_at).is_(None), Application.status == "draft")
            .order_by(col(ApplicationPackage.created_at), col(ApplicationPackage.id))
        ).all()
    )


def duplicate_problems(session: Session, app: Application) -> list[str]:
    """Reasons this application must not be sent (again)."""
    problems: list[str] = sent_evidence(session, app)
    if app.status == "withdrawn" and not problems:
        problems.append(f"application {app.id} was withdrawn")
    subs = session.exec(select(Submission).where(Submission.application_id == app.id)).all()
    for sub in subs:
        if sub.result == "confirmed":
            problems.append(f"submission {sub.id} of this application was confirmed")
        elif sub.result == "unconfirmed":
            problems.append(
                f"submission {sub.id} of this application is not confirmed yet: check e-mail and the employer's page; "
                "never send again while unsure"
            )
        elif sub.result is None and sub.method == "automation":
            problems.append(f"submission {sub.id} of this application was interrupted; treat it as possibly sent")
    others = session.exec(
        select(Application).where(Application.offer_id == app.offer_id, Application.id != app.id)
    ).all()
    for other in others:
        if other.status in OPEN_STATUSES or other.status in ("accepted", "rejected", "ghosted"):
            problems.append(f"the same offer already has application {other.id} with status '{other.status}'")
        for sub in session.exec(select(Submission).where(Submission.application_id == other.id)).all():
            if sub.result in ("confirmed", "unconfirmed"):
                problems.append(f"the same offer was already sent with application {other.id} (submission {sub.id})")
    return problems


# --------------------------------------------------------------------------- prepare


@dataclass
class PrepareResult:
    package: ApplicationPackage
    unchanged: bool
    warnings: list[str]
    approval_url: str
    decision_id: int | None

    def to_dict(self) -> dict[str, Any]:
        meta = package_meta(self.package)
        return {
            "package_id": self.package.id,
            "number": meta.get("number"),
            "application_id": self.package.application_id,
            "package_hash": self.package.package_hash,
            "short_hash": short_hash(self.package.package_hash),
            "target_url": self.package.target_url,
            "files": {k: meta.get(f"{k}_file") for k in ("cv", "letter", "answers")},
            "folder": meta.get("dir"),
            "unchanged": self.unchanged,
            "warnings": self.warnings,
            "approval_url": self.approval_url,
            "decision_id": self.decision_id,
        }


def _manual_only(url: str) -> bool:
    from ..sources.liveness import is_manual_only_url

    return is_manual_only_url(url)


def _check_target_url(url: str | None, paths: DataPaths) -> str:
    if not url or not url.strip():
        raise ServiceError("No target URL: the offer has no link. Pass --target-url with the application form address.")
    url = url.strip()
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ServiceError(f"Target URL must be an http(s) address of the employer's form, not '{url[:80]}'")
    if _manual_only(url):
        raise PolicyBlocked(
            "Professional networks (LinkedIn, XING) forbid automated use: the user applies there in their own browser "
            "with the prepared CV and answers. Record it afterwards with `ajs apply mark-sent APP --user-reported \"…\"`."
        )
    if is_dashboard_url(url, paths):
        raise PolicyBlocked("The target URL points to this dashboard; a package can only target an employer's form.")
    return url


_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def _cv_upload_name(display_name: str | None, suffix: str) -> str:
    """File name the recruiter sees: "<Name>_CV.pdf" (identification is by hash, never by name)."""
    import unicodedata

    base = unicodedata.normalize("NFKD", display_name or "").encode("ascii", "ignore").decode()
    base = _SAFE_NAME.sub("_", base).strip("_.")[:60]
    return f"{base}_CV{suffix}" if base else f"CV{suffix}"


def _load_master(paths: DataPaths) -> Any:
    try:
        from ..cv import load_master

        return load_master(paths.master_cv_file, strict=False) if paths.master_cv_file.is_file() else None
    except Exception:  # noqa: BLE001 - an unreadable master CV only disables the audit warnings
        return None


def _audit_findings(master: Any, text: str, what: str, allowed_terms: list[str]) -> tuple[list[str], list[str]]:
    """Claim audit of free text: (errors, notes). Errors are claims the master CV contradicts or lacks."""
    if master is None or not text.strip():
        return [], []
    try:
        from ..cv import audit_text

        report = audit_text(text, master, allowed_terms=allowed_terms, source=what)
    except Exception:  # noqa: BLE001 - an audit failure must not hide the rest of the checks
        return [], [f"{what}: the claim audit could not run; read it once more"]
    errors = [f"{what}: {f.message}" for f in report.findings if f.severity == "error"]
    notes = [f"{what}: {f.message}" for f in report.findings if f.severity == "needs_confirmation"]
    return errors[:10], notes[:10]


def _letter_text(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        try:
            from ..cv.importer import extract_text

            return extract_text(path).text
        except Exception:  # noqa: BLE001
            return ""
    return path.read_text(encoding="utf-8", errors="replace")


def _remove_package_dir(directory: Path) -> None:
    """Delete a package folder whose package was never recorded (its files are read-only)."""
    if not directory.is_dir():
        return
    for child in directory.iterdir():
        try:
            child.chmod(0o600)
        except OSError:
            pass
    shutil.rmtree(directory, ignore_errors=True)


def _lock(path: Path) -> None:
    try:
        os.chmod(path, 0o444)
    except OSError:
        pass


def _rendered_letter(paths: DataPaths, application_id: int, source: Path) -> dict[str, Any] | None:
    """The letter rendered by `ajs cv letter` for this application whose files include ``source``."""
    from .documents import list_letters

    try:
        resolved = source.resolve()
        for letter in list_letters(paths, application_id):
            if any(Path(p).resolve() == resolved for p in (letter.get("files") or {}).values()):
                return letter
    except OSError:
        return None
    return None


def _inside_letters(paths: DataPaths, source: Path) -> bool:
    from .documents import LETTERS_DIR

    try:
        source.resolve().relative_to((paths.artifacts_dir / LETTERS_DIR).resolve())
    except (OSError, ValueError):
        return False
    return True


def prepare_package(
    session: Session,
    paths: DataPaths,
    application_id: int,
    *,
    cv_version_id: int,
    letter_path: str | Path | None = None,
    answers_path: str | Path | None = None,
    target_url: str | None = None,
    profile: dict[str, Any] | None = None,
    actor: str = "agent",
) -> PrepareResult:
    """Copy and seal the package; supersede older ones; ask the user to approve it in the dashboard.

    Raises PolicyBlocked (exit 2) when only the user can unblock it (already sent, unconfirmed
    drafted answers, the CV changed after rendering) and ServiceError (exit 1) for bad input.
    """
    profile = profile if profile is not None else load_profile(paths)
    app = get_or_404(session, Application, application_id, "Application")
    offer = get_or_404(session, Offer, app.offer_id, "Offer")
    stopped = stopped_company(session, offer)
    if stopped is not None:
        raise PolicyBlocked(stop_message(stopped))
    dup = duplicate_problems(session, app)
    if dup:
        raise PolicyBlocked("This application cannot get a new package: it was already sent or may have been.", details=dup)
    cv = get_or_404(session, CvVersion, cv_version_id, "CV version")
    warnings: list[str] = []

    # CV: the rendered PDF, unchanged since it was rendered.
    if not cv.pdf_path:
        from .documents import no_pdf_message

        raise ServiceError(no_pdf_message(cv))
    cv_source = Path(cv.pdf_path).expanduser()
    if not cv_source.is_file():
        raise ServiceError(f"The PDF of CV version {cv.id} is missing: {cv_source}")
    cv_sha = sha256_file(cv_source)
    if cv.sha256 and cv.sha256 != cv_sha:
        raise PolicyBlocked(
            f"The PDF of CV version {cv.id} changed after it was rendered and checked (hash differs). "
            "Render and check it again; never send a file whose content was not reviewed."
        )
    if cv.offer_id is not None and cv.offer_id != offer.id:
        warnings.append(f"CV version {cv.id} was made for another offer ({cv.offer_id}); check it fits this one")
    blockers: list[str] = []
    if cv.audit_status == "flagged":
        blockers.append(
            f"CV version {cv.id}: the claim audit found problems. Fix the wording (new version), confirm facts with "
            f"`ajs cv confirm`, or, if the user read each flag and accepts it, `ajs cv audit {cv.id} --accept --reason \"…\"`."
        )
    elif cv.audit_status == "not_run":
        blockers.append(f"CV version {cv.id} was not checked for unsupported claims: run `ajs cv audit {cv.id}`.")
    elif cv.audit_status == "accepted_by_user":
        warnings.append("the CV has claim-audit flags that you accepted")
    if cv.ats_ok is False:
        blockers.append(
            f"CV version {cv.id} failed the text-extraction (ATS) check (`ajs cv ats-check {cv.id}`): an applicant "
            "tracking system may not read it. Render it again (simpler layout or another engine) or print a new PDF."
        )
    max_pages = policies(profile).get("cv_max_pages")
    if max_pages and cv.page_count and cv.page_count > max_pages:
        warnings.append(f"the CV has {cv.page_count} pages; your limit is {max_pages}")

    master = _load_master(paths)
    allowed = [t for t in (offer.title, offer.url or "") if t]

    # Letter.
    letter_src: Path | None = None
    letter_sha: str | None = None
    rendered: dict[str, Any] | None = None
    if letter_path:
        letter_src = Path(letter_path).expanduser()
        if not letter_src.is_file():
            raise ServiceError(f"Letter file not found: {letter_src}")
        if letter_src.suffix.lower() not in LETTER_SUFFIXES:
            raise ServiceError(f"Letter must be .pdf, .txt or .md, not {letter_src.suffix or 'a file without extension'}")
        letter_sha = sha256_file(letter_src)
        rendered = _rendered_letter(paths, app.id, letter_src)  # type: ignore[arg-type]
        if rendered is not None:
            role_sha = next((h for role, h in (rendered.get("sha256") or {}).items()
                             if Path((rendered.get("files") or {}).get(role, "")).resolve() == letter_src.resolve()), None)
            if role_sha and role_sha != letter_sha:
                raise PolicyBlocked(
                    f"Cover letter #{rendered.get('number')} changed after it was rendered and checked (hash differs). "
                    "Render and check it again; never send a file whose content was not reviewed."
                )
            if rendered.get("audit_status") == "flagged":
                blockers.append(
                    f"Cover letter #{rendered.get('number')}: the claim audit found problems. Fix the wording, or, if the "
                    f"user read each flag and accepts it, `ajs cv audit --letter {app.id} --accept --reason \"…\"`."
                )
            elif rendered.get("audit_status") == "accepted_by_user":
                warnings.append("the letter has claim-audit flags that you accepted")
        else:
            if _inside_letters(paths, letter_src):
                warnings.append("this letter was rendered for another application; check it fits this offer")
            errors, notes = _audit_findings(master, _letter_text(letter_src), "letter", allowed)
            if errors:
                blockers.append(
                    "The letter states claims the master CV does not support. Fix the wording, or render it with "
                    f"`ajs cv letter {app.id}` so its audit can be reviewed and accepted: " + "; ".join(errors)
                )
            warnings += notes

    # Answers.
    items: list[dict[str, Any]] = []
    answers_bytes: bytes | None = None
    answers_sha: str | None = None
    if answers_path:
        source = Path(answers_path).expanduser()
        try:
            raw = json.loads(source.read_text(encoding="utf-8"))
        except OSError as exc:
            raise ServiceError(f"Cannot read the answers file {source}: {exc.strerror or exc}") from exc
        except json.JSONDecodeError as exc:
            raise ServiceError(f"The answers file {source} is not valid JSON: {exc}") from exc
        items = normalize_answers(raw)
        problems = answers_policy_problems(items, profile)
        if problems:
            raise PolicyBlocked(
                "Some answers need the user first. Ask them (one closed question each, with a recommendation), "
                "record the answers (source 'user' or a saved standard answer), then prepare again.",
                details=problems,
            )
        answers_bytes = (json.dumps(items, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
        answers_sha = sha256_bytes(answers_bytes)
        # Every answer that states something is checked, whatever its source: a stale or overstated saved
        # answer is as harmful as a drafted one. Findings are warnings shown on the approval page, because
        # logistics answers (notice period, salary, start date) contain numbers the master CV cannot hold.
        for label, sources in (("answers", ("agent_draft", "master_cv", "standard_answers")), ("your answers", ("user",))):
            text = " ".join(answer_text(i) for i in items if i["source"] in sources and isinstance(i["answer"], str))
            errors, notes = _audit_findings(master, text, label, allowed)
            warnings += errors + notes
        if any(i["source"] == "agent_draft" for i in items):
            warnings.append("some answers were drafted by the assistant and confirmed by you: read them once more")

    if blockers:
        raise PolicyBlocked("The package was not prepared: fix these first.", details=blockers)
    url = _check_target_url(target_url or offer.url, paths)
    package_hash = compute_package_hash(
        application_id=app.id,  # type: ignore[arg-type]
        offer_id=offer.id,  # type: ignore[arg-type]
        cv_version_id=cv.id,
        cv_sha256=cv_sha,
        letter_sha256=letter_sha,
        answers_sha256=answers_sha,
        target_url=url,
    )

    current = current_package(session, app.id)  # type: ignore[arg-type]
    if current is not None and current.package_hash == package_hash and verify_package(session, paths, current).ok:
        pending = session.exec(
            select(Decision).where(Decision.entity_type == "package", Decision.entity_id == current.id, Decision.status == "pending")
        ).first()
        return PrepareResult(current, True, list(package_meta(current).get("warnings") or []), approval_url(paths, current.id), pending.id if pending else None)  # type: ignore[arg-type]

    # Copy and seal the files.
    number = len(packages_of(session, app.id)) + 1  # type: ignore[arg-type]
    rel_dir = Path("applications") / str(app.id) / f"package-{number}"
    target_dir = paths.artifacts_dir / rel_dir
    if target_dir.exists():
        raise ServiceError(f"{target_dir} already exists; the artifacts folder is out of sync with the database")
    target_dir.mkdir(parents=True)
    try:
        display = getattr(getattr(master, "person", None), "name", "") or (profile.get("candidate") or {}).get("display_name")
        cv_name = _cv_upload_name(display, ".pdf")
        shutil.copyfile(cv_source, target_dir / cv_name)
        letter_name = None
        if letter_src is not None:
            letter_name = f"cover-letter{letter_src.suffix.lower()}"
            shutil.copyfile(letter_src, target_dir / letter_name)
        if answers_bytes is not None:
            (target_dir / ANSWERS_FILE).write_bytes(answers_bytes)
        copied = {"cv": sha256_file(target_dir / cv_name)}
        if letter_name:
            copied["letter"] = sha256_file(target_dir / letter_name)
        if copied["cv"] != cv_sha or (letter_name and copied["letter"] != letter_sha):
            raise ServiceError("A file changed while it was being copied into the package; try again.")

        required_consents = [i["question"] for i in items if i["kind"] == "consent" and i.get("consent") == "required"]
        meta = {
            "number": number,
            "dir": rel_dir.as_posix(),
            "cv_file": cv_name,
            "letter_file": letter_name,
            "answers_file": ANSWERS_FILE if answers_bytes is not None else None,
            "warnings": warnings,
            "required_consents": required_consents,
            "cv_source": str(cv_source),
            "letter_source": str(letter_src) if letter_src else None,
            "letter_number": rendered.get("number") if rendered is not None else None,
            "answers_source": str(Path(answers_path).expanduser()) if answers_path else None,
        }
        (target_dir / MANIFEST_FILE).write_text(
            json.dumps({**meta, "package_hash": package_hash, "cv_sha256": cv_sha, "letter_sha256": letter_sha,
                        "answers_sha256": answers_sha, "target_url": url, "application_id": app.id, "offer_id": offer.id},
                       ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        for child in target_dir.iterdir():
            _lock(child)

        # Supersede older packages: their approvals stop matching.
        superseded = []
        for old in packages_of(session, app.id):  # type: ignore[arg-type]
            if old.superseded_at is None:
                old.superseded_at = now_utc()
                session.add(old)
                superseded.append(old.id)
                for decision in session.exec(
                    select(Decision).where(Decision.entity_type == "package", Decision.entity_id == old.id, Decision.status == "pending")
                ).all():
                    cancel_decision(session, decision.id, reason=f"replaced by package #{number}")  # type: ignore[arg-type]

        package = ApplicationPackage(
            application_id=app.id,  # type: ignore[arg-type]
            cv_version_id=cv.id,
            cv_sha256=cv_sha,
            # A rendered letter (`ajs cv letter`) keeps its own path, so `lock_application_documents`
            # locks exactly that letter once it is sent; the sealed copy is meta["letter_file"].
            letter_path=(str(letter_src) if rendered is not None else str(target_dir / letter_name)) if letter_name else None,
            letter_sha256=letter_sha,
            answers={"items": items, "package": meta},
            answers_sha256=answers_sha,
            target_url=url,
            package_hash=package_hash,
        )
        session.add(package)
        session.flush()
        link = approval_url(paths, package.id)  # type: ignore[arg-type]
        company = session.get(Company, offer.company_id) if offer.company_id else None
        who = f"{offer.title} at {company.name}" if company else offer.title
        decision = add_decision(
            session,
            question=f"Review and approve application package #{number} on the Approvals page",
            context=f"{who}. The CV{', a cover letter' if letter_name else ''}"
            f"{'' if not items else ', 1 form answer' if len(items) == 1 else f', {len(items)} form answers'}; form: {url}. "
            "Only you can approve it; any change needs a new approval.",
            options=["Change something first", "Do not apply"],
            entity_type="package",
            entity_id=package.id,
        )
        add_event(
            session,
            app,
            type="note",
            summary=f"Package #{number} prepared ({short_hash(package_hash)}): waiting for your approval in the dashboard"
            + (f"; replaces package(s) {', '.join(map(str, superseded))}" if superseded else ""),
            actor=actor,
        )
        if app.cv_version_id != cv.id:
            app.cv_version_id = cv.id
            session.add(app)
        session.flush()
    except BaseException:
        # Nothing half-made stays behind: the database rolls back, so the folder goes too.
        _remove_package_dir(target_dir)
        raise
    return PrepareResult(package, False, warnings, link, decision.id)
