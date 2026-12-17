"""Fixtures for the CV module. All data is fictional (see fixtures/master.yaml)."""

from __future__ import annotations

import copy
import datetime as dt
import shutil
from pathlib import Path

import pytest

from ajs.cv import load_master, render_cv, resolve_variant

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = dt.date(2026, 12, 1)
HAS_LATEX = shutil.which("pdflatex") is not None

BASE_SPEC = {
    "schema_version": 1,
    "label": "acme-backend",
    "offer_id": 7,
    "language": "en",
    "headline": "Backend Engineer",
    "summary": {"id": "sum-backend"},
    "experience": [
        {
            "id": "exp-acme",
            "bullets": [
                "acme-api",
                {"id": "acme-tests", "text": "Cut the test suite run time from 40 to 12 minutes with parallel pytest runs."},
                "acme-ros",
            ],
        },
        {"id": "exp-globex"},
    ],
    "skills": ["sk-python", "sk-fastapi", "sk-postgres", "sk-docker", "sk-pytest"],
    "footer_note": "note-consent",
    "page_budget": 2,
}


@pytest.fixture
def today() -> dt.date:
    return TODAY


@pytest.fixture(scope="session")
def master_path() -> Path:
    return FIXTURES / "master.yaml"


@pytest.fixture(scope="session")
def master(master_path):
    return load_master(master_path)


@pytest.fixture
def spec() -> dict:
    return copy.deepcopy(BASE_SPEC)


@pytest.fixture(scope="session")
def resolved(master):
    return resolve_variant(copy.deepcopy(BASE_SPEC), master, today=TODAY)


@pytest.fixture(scope="session")
def rendered(resolved, tmp_path_factory):
    """One render shared by the ATS, importer and audit tests (PDF only when pdflatex exists)."""
    return render_cv(resolved, tmp_path_factory.mktemp("cv"), engine="latex" if HAS_LATEX else "html")


@pytest.fixture
def rendered_pdf(rendered) -> Path:
    if "pdf" not in rendered.files:
        pytest.skip("pdflatex not installed: no PDF to check")
    return rendered.files["pdf"]


def write_text_pdf(path: Path, pages: list[list[str]]) -> Path:
    """A minimal PDF with a real text layer (Helvetica, WinAnsi) that pypdf reads.

    Stands in for a PDF the user saved from the HTML CV with the browser's "Save as PDF",
    so the attach-pdf tests need neither LaTeX nor Chromium.
    """

    def esc(line: str) -> bytes:
        data = line.encode("cp1252", "replace")
        return data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")

    kids = [4 + 2 * n for n in range(len(pages))]
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(pages)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for kid, lines in zip(kids, pages):
        content = b"BT /F1 9 Tf 12 TL 40 810 Td " + b" ".join(b"(" + esc(line) + b") Tj T*" for line in lines) + b" ET"
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {kid + 1} 0 R >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    path.write_bytes(bytes(out))
    return path


def html_lines(html_path: Path) -> list[str]:
    """The visible text lines of an HTML CV, as a browser would print them."""
    from ajs.cv.importer import html_to_text

    return [line for line in html_to_text(html_path.read_text(encoding="utf-8")).splitlines() if line.strip()]


def printed_pdf(path: Path, lines: list[str], *, per_page: int = 60, header=None, footer=None) -> Path:
    """``lines`` split into pages; ``header(n, total)`` / ``footer(n, total)`` add browser-style lines per page."""
    chunks = [lines[i : i + per_page] for i in range(0, len(lines), per_page)] or [[]]
    pages = []
    for n, chunk in enumerate(chunks, start=1):
        top = [header(n, len(chunks))] if header else []
        bottom = [footer(n, len(chunks))] if footer else []
        pages.append(top + chunk + bottom)
    return write_text_pdf(path, pages)


@pytest.fixture
def make_text_pdf():
    """``make_text_pdf(path, [[line, ...], ...])`` writes a text PDF, one list of lines per page."""
    return write_text_pdf


@pytest.fixture
def save_as_pdf():
    """``save_as_pdf(html_path, pdf_path, header=..., footer=..., per_page=...)``: the user's browser "Save as PDF"."""

    def save(html_path: Path, pdf_path: Path, **kwargs) -> Path:
        return printed_pdf(pdf_path, html_lines(html_path), **kwargs)

    return save
