"""PDF engines of `ajs cv render`: auto = LaTeX, then the browser module, then HTML only (fictional data)."""

from __future__ import annotations

import http.server
import shutil
import threading
from pathlib import Path

import pytest

from ajs.automation import playwright_available
from ajs.cv import LatexError, render_cv
from ajs.cv import pdf as cvpdf
from ajs.cv.ats import check_pdf
from ajs.cv.importer import extract_pdf_text, html_to_text
from ajs.cv.pdf import BrowserPdfError, compare_words

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def engines(monkeypatch, make_text_pdf, tmp_path):
    """Fake LaTeX and browser engines that record the order in which they are called."""
    calls: list[str] = []
    state = {"latex": True, "latex_fails": False, "browser": True, "browser_fails": False}
    fake_pdf = make_text_pdf(tmp_path / "fake.pdf", [["Alex Example", "Backend Engineer"]]).read_bytes()

    def compile_latex(source, **kwargs):
        calls.append("latex")
        if state["latex_fails"]:
            raise LatexError("pdflatex failed (exit code 1)")
        return fake_pdf, ""

    def print_html_to_pdf(html_path, **kwargs):
        calls.append("browser")
        assert Path(html_path).name == "cv.html" and Path(html_path).is_file()
        if state["browser_fails"]:
            raise BrowserPdfError("the Chromium build of the browser module is missing")
        return fake_pdf

    monkeypatch.setattr("ajs.cv.render.latex_available", lambda: state["latex"])
    monkeypatch.setattr("ajs.cv.render.compile_latex", compile_latex)
    monkeypatch.setattr("ajs.cv.pdf.browser_available", lambda: state["browser"])
    monkeypatch.setattr("ajs.cv.pdf.print_html_to_pdf", print_html_to_pdf)
    return calls, state


def test_auto_prefers_latex(resolved, tmp_path, engines):
    calls, _ = engines
    result = render_cv(resolved, tmp_path, engine="auto")
    assert calls == ["latex"] and result.engine == "latex" and result.files["pdf"].is_file()


def test_auto_uses_browser_without_latex(resolved, tmp_path, engines):
    calls, state = engines
    state["latex"] = False
    result = render_cv(resolved, tmp_path, engine="auto")
    assert calls == ["browser"] and result.engine == "browser" and result.primary == "pdf"
    assert result.page_count == 1 and not result.warnings


def test_auto_uses_browser_when_latex_fails(resolved, tmp_path, engines):
    calls, state = engines
    state["latex_fails"] = True
    result = render_cv(resolved, tmp_path, engine="auto")
    assert calls == ["latex", "browser"] and result.engine == "browser"
    assert any("LaTeX PDF not produced" in w for w in result.warnings)


def test_auto_falls_back_to_html(resolved, tmp_path, engines):
    calls, state = engines
    state.update(latex=False, browser_fails=True)
    result = render_cv(resolved, tmp_path, engine="auto")
    assert calls == ["browser"] and result.engine == "html" and "pdf" not in result.files
    assert any("Chromium" in w for w in result.warnings) and any("attach-pdf" in w for w in result.warnings)
    state.update(browser=False)
    calls.clear()
    result = render_cv(resolved, tmp_path, engine="auto")
    assert calls == [] and any("pdflatex not found; browser module not installed" in w for w in result.warnings)


def test_explicit_engines(resolved, tmp_path, engines):
    calls, state = engines
    assert render_cv(resolved, tmp_path, engine="browser").engine == "browser" and calls == ["browser"]
    calls.clear()
    assert render_cv(resolved, tmp_path, engine="html").engine == "html" and calls == []
    state["browser_fails"] = True
    with pytest.raises(BrowserPdfError):
        render_cv(resolved, tmp_path, engine="browser")
    assert not (tmp_path / "cv.pdf").exists() and (tmp_path / "cv.html").is_file()


def test_render_version_reports_browser_failure(home, session, spec, engines):
    from ajs.services import documents
    from ajs.services.errors import ServiceError
    from ajs.services.offers import add_offer

    _, state = engines
    state["browser_fails"] = True
    shutil.copy(FIXTURES / "master.yaml", home.master_cv_file)
    offer = add_offer(session, {"title": "Backend Engineer", "company": "Acme Robotics"}).offer
    session.flush()
    version = documents.create_variant(session, home, {**spec, "offer_id": offer.id})["version"]
    with pytest.raises(ServiceError, match="browser module failed") as exc:
        documents.render_version(session, home, version.id, engine="browser")
    assert exc.value.exit_code == 1


def test_html_template_has_print_css(resolved):
    from ajs.cv import render_html

    page = render_html(resolved)
    assert "@page { size: A4; margin: 15mm 18mm; }" in page and "print-color-adjust: exact" in page


# --------------------------------------------------------------------- real Chromium


def _chromium_ready() -> bool:
    from ajs.cli.doctor import _chromium_build

    return playwright_available() and _chromium_build()["available"]


@pytest.fixture(scope="module")
def chromium():
    if not playwright_available():
        pytest.skip("optional browser module (Playwright) not installed")
    if not _chromium_ready():
        pytest.skip("Chromium build for Playwright not installed")


@pytest.mark.browser
def test_browser_engine_prints_a_clean_a4_pdf(chromium, resolved, tmp_path):
    result = render_cv(resolved, tmp_path, engine="browser")
    assert result.engine == "browser" and result.files["pdf"].read_bytes().startswith(b"%PDF")
    from pypdf import PdfReader

    box = PdfReader(str(result.files["pdf"])).pages[0].mediabox
    assert abs(float(box.width) - 595.3) < 2 and abs(float(box.height) - 841.9) < 2  # A4
    report = check_pdf(result.files["pdf"], resolved)
    assert report.ok, [c.to_dict() for c in report.checks if c.status != "pass"]
    text, _, pages, _ = extract_pdf_text(result.files["pdf"])
    match = compare_words(html_to_text(result.files["html"].read_text(encoding="utf-8")), text, pages=pages)
    assert match.ok and not match.missing and not match.browser_header_footer


@pytest.mark.browser
def test_browser_print_loads_only_the_local_file(chromium, tmp_path):
    hits: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        base = f"http://127.0.0.1:{server.server_port}"
        page = tmp_path / "cv.html"
        page.write_text(
            f'<!DOCTYPE html><html><head><link rel="stylesheet" href="{base}/style.css">'
            f'<meta http-equiv="refresh" content="0; url={base}/approvals/1"></head>'
            f'<body><p>Alex Example</p><img src="{base}/pixel.png"><script>fetch("{base}/js")</script></body></html>',
            encoding="utf-8",
        )
        data = cvpdf.print_html_to_pdf(page)
    finally:
        server.shutdown()
    assert data.startswith(b"%PDF") and hits == []
