"""PDF without LaTeX: print the HTML CV with Chromium, or check a PDF the user printed.

Two ways to a PDF when pdflatex is missing:

* :func:`print_html_to_pdf`: the optional browser module (Playwright + Chromium) prints
  ``cv.html`` headless with ``page.pdf()``. It loads only that local file: JavaScript is
  off, the context is offline and every request that is not a ``file:`` URL is aborted,
  so the dashboard (or anything else) is never contacted.
* The user opens ``cv.html`` in their own browser, chooses Print → Save as PDF and
  gives the file to ``ajs cv attach-pdf``. :func:`looks_like_pdf` and
  :func:`compare_words` check that it is a PDF of this CV and not another file;
  browsers may add a header and footer (date, title, file path, page numbers) to each
  page, which is tolerated and reported.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

from .render import RenderError

PAPER_FORMATS = {"a4": "A4", "letter": "Letter"}
CHROMIUM_HINT = "run `uv run playwright install chromium` (the user's yes is needed)"
BROWSER_INSTALL_HINT = "install the browser module: `uv sync --extra browser` and `uv run playwright install chromium`"

# Tolerances for a PDF the user printed from cv.html.
MISSING_MIN, MISSING_SHARE = 5, 0.03  # words of the CV that may be absent from the PDF text (extraction quirks)
EXTRA_PER_PAGE = 40  # header and footer words a browser may add per page (date, title, file path, page x/y)
EXTRA_MIN, EXTRA_SHARE = 10, 0.05


class BrowserPdfError(RenderError):
    """The browser module could not print the HTML to PDF (not installed, Chromium missing, failure)."""


# --------------------------------------------------------------------------- browser printing


def browser_available() -> bool:
    """The Playwright package is importable (Chromium itself is checked when printing)."""
    from ..automation import playwright_available

    return playwright_available()


def print_html_to_pdf(html_path: str | Path, *, paper: str = "a4", timeout: float = 60) -> bytes:
    """Print a local HTML file to PDF with headless Chromium. Raises BrowserPdfError."""
    source = Path(html_path).expanduser().resolve()
    if not source.is_file():
        raise BrowserPdfError(f"HTML file not found: {source}")
    if not browser_available():
        raise BrowserPdfError(f"the browser module is not installed ({BROWSER_INSTALL_HINT})")
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright

    def refuse(route) -> None:  # noqa: ANN001 - playwright Route
        route.abort("blockedbyclient")

    try:
        with sync_playwright() as pw:
            try:
                browser = pw.chromium.launch(headless=True)
            except PlaywrightError as exc:
                if "Executable doesn't exist" in str(exc) or "playwright install" in str(exc):
                    raise BrowserPdfError(f"the Chromium build of the browser module is missing: {CHROMIUM_HINT}") from exc
                raise BrowserPdfError(f"the browser could not start: {str(exc).splitlines()[0]}") from exc
            try:
                context = browser.new_context(java_script_enabled=False, offline=True, accept_downloads=False)
                context.route(lambda url: not url.startswith("file:"), refuse)
                page = context.new_page()  # headless: no window, so no focus is taken
                page.goto(source.as_uri(), wait_until="load", timeout=timeout * 1000)
                page.emulate_media(media="print")
                return page.pdf(
                    format=PAPER_FORMATS.get(paper, "A4"),
                    print_background=True,
                    prefer_css_page_size=True,  # size and margins from the template's @page rule
                    display_header_footer=False,
                )
            finally:
                browser.close()
    except BrowserPdfError:
        raise
    except Exception as exc:  # noqa: BLE001 - Playwright errors, a driver that cannot start, an event loop
        first = (str(exc).splitlines() or [type(exc).__name__])[0]
        raise BrowserPdfError(f"printing with the browser failed: {first}") from exc


# --------------------------------------------------------------------------- PDFs from the user


def looks_like_pdf(path: str | Path) -> bool:
    """The file starts with a PDF header (within the first KB, as the PDF format allows)."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(1024)
    except OSError:
        return False
    return b"%PDF-" in head


_WORD = re.compile(r"\w+")
_BROWSER_MARKS = re.compile(r"file:/|\bcv\.html\b|\bletter\.html\b", re.IGNORECASE)


def words(text: str) -> list[str]:
    """Normalized words: NFKC (ligatures), no soft hyphens, case-folded, punctuation dropped."""
    norm = unicodedata.normalize("NFKC", text or "").replace("\xad", "").casefold()
    return _WORD.findall(norm)


@dataclass
class TextMatch:
    """How well the text of a PDF matches the CV it should contain."""

    ok: bool
    reference_words: int
    pdf_words: int
    matched: int
    missing: list[str] = field(default_factory=list)  # CV words not found in the PDF, in order
    extra: list[str] = field(default_factory=list)  # PDF words that are not in the CV, in order
    allowed_missing: int = 0
    allowed_extra: int = 0
    browser_header_footer: bool = False
    problem: str = ""  # "" | no_reference | no_text | missing | extra
    reason: str = ""

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "reference_words": self.reference_words,
            "pdf_words": self.pdf_words,
            "matched": self.matched,
            "missing_count": len(self.missing),
            "extra_count": len(self.extra),
            "missing_sample": self.missing[:15],
            "extra_sample": self.extra[:15],
            "allowed_missing": self.allowed_missing,
            "allowed_extra": self.allowed_extra,
            "browser_header_footer": self.browser_header_footer,
            "problem": self.problem,
            "reason": self.reason,
        }


def compare_words(reference_text: str, pdf_text: str, *, pages: int | None = 1) -> TextMatch:
    """Compare the words of a PDF with the words of the CV, in order.

    Small differences (a word split or merged by the text extractor, a page header or
    footer added by the browser) pass; a different document does not.
    """
    ref, got = words(reference_text), words(pdf_text)
    matcher = SequenceMatcher(None, ref, got, autojunk=False)
    missing: list[str] = []
    extra: list[str] = []
    matched = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        a, b = ref[i1:i2], got[j1:j2]
        if tag == "equal" or (tag == "replace" and "".join(a) == "".join(b)):  # split or merged words
            matched += i2 - i1
            continue
        missing += a
        extra += b
    n_pages = max(int(pages or 1), 1)
    allowed_missing = max(MISSING_MIN, math.ceil(MISSING_SHARE * len(ref)))
    allowed_extra = EXTRA_PER_PAGE * n_pages + max(EXTRA_MIN, math.ceil(EXTRA_SHARE * len(ref)))
    result = TextMatch(
        ok=False,
        reference_words=len(ref),
        pdf_words=len(got),
        matched=matched,
        missing=missing,
        extra=extra,
        allowed_missing=allowed_missing,
        allowed_extra=allowed_extra,
        browser_header_footer=bool(_BROWSER_MARKS.search(unicodedata.normalize("NFKC", pdf_text or ""))),
    )
    if not ref:
        result.problem, result.reason = "no_reference", "the HTML CV has no text to compare with"
    elif len(got) < 20:
        result.problem = "no_text"
        result.reason = (
            f"only {len(got)} words can be read from the PDF: it is an image or a scan, not a PDF printed "
            "from the HTML CV (use the browser's Print → Save as PDF)"
        )
    elif len(missing) > allowed_missing:
        result.problem, result.reason = "missing", f"{len(missing)} of the {len(ref)} words of the CV are not in the PDF"
    elif len(extra) > allowed_extra:
        result.problem = "extra"
        result.reason = f"the PDF has {len(extra)} words that are not in the CV (page headers allow about {allowed_extra})"
    else:
        result.ok = True
    return result
