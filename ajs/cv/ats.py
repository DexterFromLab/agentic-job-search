"""ATS readability check of a generated PDF.

Applicant tracking systems read the PDF's text layer, not its looks. This check
extracts the text the way a parser would (pypdf, fallback ``pdftotext``) and
verifies: text exists, contact details and the name are readable, standard
headings and key facts survive extraction, no ligatures / icon glyphs /
replacement characters, page count within the (advisory) budget, file size.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .importer import extract_pdf_text
from .variant import ResolvedCV

PASS, WARN, FAIL = "pass", "warn", "fail"
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
SUSPICIOUS = {
    "ligature": re.compile("[\ufb00-\ufb06]"),
    "replacement character": re.compile("\ufffd"),
    "private-use glyph (icon font)": re.compile("[\ue000-\uf8ff]"),
    "unmapped glyph (cid)": re.compile(r"\(cid:\d+\)"),
    "control character": re.compile(r"[\x00-\x08\x0b\x0e-\x1f]"),
}


@dataclass
class Check:
    name: str
    status: str
    detail: str = ""

    def to_dict(self) -> dict:
        return {"name": self.name, "status": self.status, "detail": self.detail}


@dataclass
class ATSReport:
    path: Path
    status: str
    checks: list[Check] = field(default_factory=list)
    page_count: int | None = None
    file_size: int = 0
    word_count: int = 0
    extractor: str = ""
    text: str = ""

    @property
    def ok(self) -> bool:
        """Value for cv_versions.ats_ok: no failed check."""
        return self.status != FAIL

    def to_dict(self, *, include_text: bool = False) -> dict:
        d = {
            "path": str(self.path),
            "status": self.status,
            "ok": self.ok,
            "page_count": self.page_count,
            "file_size": self.file_size,
            "word_count": self.word_count,
            "extractor": self.extractor,
            "checks": [c.to_dict() for c in self.checks],
        }
        if include_text:
            d["text"] = self.text
        return d


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\xad", "")
    text = re.sub(r"-\n(?=[a-ząćęłńóśźżäöü])", "", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def _nospace(text: str) -> str:
    return re.sub(r"\s+", "", _norm(text))


def _found(needle: str, norm_text: str, nospace_text: str) -> str:
    """'yes', 'spacing' (only without whitespace) or 'no'."""
    n = _norm(needle)
    if not n:
        return "yes"
    if n in norm_text:
        return "yes"
    if re.sub(r"\s+", "", n) in nospace_text:
        return "spacing"
    return "no"


def check_pdf(
    pdf_path: str | Path,
    resolved: ResolvedCV | None = None,
    *,
    expected_headings: list[str] | None = None,
    key_facts: list[str] | None = None,
    page_budget: int | None = None,
    warn_size_mb: float = 2.0,
    max_size_mb: float = 5.0,
) -> ATSReport:
    """Check a PDF. With ``resolved`` the expectations come from the variant."""
    path = Path(pdf_path).expanduser()
    report = ATSReport(path=path, status=PASS)
    checks = report.checks
    if not path.is_file():
        checks.append(Check("readable", FAIL, "file not found"))
        report.status = FAIL
        return report
    report.file_size = path.stat().st_size

    text, extractor, pages, warnings = extract_pdf_text(path)
    report.text, report.extractor, report.page_count = text, extractor, pages
    words = len(text.split())
    report.word_count = words
    if pages is None and not text:
        checks.append(Check("readable", FAIL, "; ".join(warnings) or "PDF could not be parsed"))
    else:
        checks.append(Check("readable", WARN if warnings else PASS, "; ".join(warnings)))

    if words >= 80:
        checks.append(Check("text_extractable", PASS, f"{words} words via {extractor}"))
    elif words >= 20:
        checks.append(Check("text_extractable", WARN, f"only {words} words extracted via {extractor}"))
    else:
        checks.append(Check("text_extractable", FAIL, f"{words} words extracted: image-only PDF or broken text layer"))

    bad = [f"{label} x{len(rx.findall(text))}" for label, rx in SUSPICIOUS.items() if rx.search(text)]
    checks.append(Check("characters", FAIL if bad else PASS, ", ".join(bad)))

    norm, nospace = _norm(text), _nospace(text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    name = resolved.name if resolved else ""
    if name:
        top = _norm(" ".join(lines[:3]))
        where = _found(name, norm, nospace)
        if _norm(name) in top:
            checks.append(Check("name_on_top", PASS))
        elif where != "no":
            checks.append(Check("name_on_top", WARN, "name found, but not at the top of the extracted text"))
        else:
            checks.append(Check("name_on_top", FAIL, "name not found in the extracted text"))

    email = resolved.email if resolved else ""
    found_emails = {e.lower() for e in EMAIL_RE.findall(unicodedata.normalize("NFKC", text))}
    if email:
        ok = email.lower() in found_emails
        checks.append(Check("contact_email", PASS if ok else FAIL, "" if ok else f"'{email}' not readable in the PDF text"))
    else:
        checks.append(Check("contact_email", PASS if found_emails else WARN, "" if found_emails else "no e-mail address found"))
    phone = resolved.phone if resolved else ""
    if phone:
        digits = re.sub(r"\D", "", phone)
        ok = digits and digits in re.sub(r"\D", "", text)
        checks.append(Check("contact_phone", PASS if ok else WARN, "" if ok else "phone number not readable as one sequence"))

    headings = expected_headings if expected_headings is not None else (
        [resolved.headings[s] for s in resolved.sections] if resolved else []
    )
    if headings:
        missing = [h for h in headings if _found(h, norm, nospace) == "no"]
        checks.append(Check("headings", FAIL if missing else PASS, ("missing: " + ", ".join(missing)) if missing else f"{len(headings)} found"))

    facts = key_facts if key_facts is not None else (resolved.key_facts if resolved else [])
    if facts:
        missing, spacing = [], []
        for f in facts:
            r = _found(f, norm, nospace)
            (missing if r == "no" else spacing if r == "spacing" else []).append(f)
        if missing:
            checks.append(Check("key_facts", FAIL, "not found: " + ", ".join(missing[:15])))
        elif spacing:
            checks.append(Check("key_facts", WARN, "found only when ignoring spaces: " + ", ".join(spacing[:15])))
        else:
            checks.append(Check("key_facts", PASS, f"{len(facts)} found"))

    budget = page_budget if page_budget is not None else (resolved.page_budget if resolved else None)
    if pages is not None:
        if budget and pages > budget:
            checks.append(Check("page_count", WARN, f"{pages} pages, budget {budget} (advisory)"))
        else:
            checks.append(Check("page_count", PASS, f"{pages} page(s)"))

    mb = report.file_size / (1024 * 1024)
    if mb > max_size_mb:
        checks.append(Check("file_size", FAIL, f"{mb:.1f} MB: many ATS reject files over {max_size_mb:g} MB"))
    elif mb > warn_size_mb:
        checks.append(Check("file_size", WARN, f"{mb:.1f} MB"))
    else:
        checks.append(Check("file_size", PASS, f"{report.file_size // 1024} KB"))

    statuses = {c.status for c in checks}
    report.status = FAIL if FAIL in statuses else WARN if WARN in statuses else PASS
    return report
