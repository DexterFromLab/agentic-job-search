from __future__ import annotations

import copy
import hashlib
import json
import shutil

import pytest

from ajs.cv import LatexError, RenderError, render_cover_letter, render_cv, render_html, render_latex_source, render_text, resolve_variant
from ajs.cv.render import markdown_to_html, tex_escape, unsupported_latex_chars

LATEX = pytest.mark.skipif(shutil.which("pdflatex") is None, reason="pdflatex not installed")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_html_only_render(resolved, tmp_path):
    result = render_cv(resolved, tmp_path, engine="html")
    assert result.engine == "html" and "pdf" not in result.files
    assert set(result.files) == {"html", "txt", "spec"}
    for key, path in result.files.items():
        assert path.is_file() and result.sha256[key] == sha(path)
    html = result.files["html"].read_text(encoding="utf-8")
    assert "<h1>Alex Example</h1>" in html and "<h2>Experience</h2>" in html
    assert "size: A4" in html and "@media print" in html
    assert result.primary == "html" and result.page_count is None
    record = json.loads(result.files["spec"].read_text(encoding="utf-8"))
    assert record["spec"]["label"] == "acme-backend"
    assert record["master_sha256"] == resolved.master_sha256
    assert "acme-api" in record["resolved"]["fact_ids"]


def test_text_render(resolved):
    txt = render_text(resolved)
    lines = txt.splitlines()
    assert lines[0] == "Alex Example" and lines[1] == "Backend Engineer"
    assert "alex@example.com" in lines[2] and "github.com/alex-example" in lines[2]
    assert "Software Engineer, Acme Robotics" in txt
    assert "03/2021 – present | Example City" in txt
    assert "- Cut the test suite run time from 40 to 12 minutes with parallel pytest runs." in txt
    assert "English (B2), Polish (native)" in txt


def test_html_escapes_user_text(spec, master, today):
    spec["headline"] = "Software <Engineer> & tester"
    cv = resolve_variant(spec, master, today=today)
    html = render_html(cv)
    assert "Software &lt;Engineer&gt; &amp; tester" in html


def test_letter_paper_and_localized_headings(spec, master, today):
    spec.update(language="de", paper="letter", summary="Softwareentwickler mit Python.")
    cv = resolve_variant(spec, master, today=today)
    html = render_html(cv)
    assert "size: Letter" in html and "Berufserfahrung" in html and "Softwareentwickler" in html
    assert "letterpaper" in render_latex_source(cv)


def test_tex_escape():
    assert tex_escape("R&D 100% #1 $5 a_b {x} ~ ^ \\") == (
        r"R\&D 100\% \#1 \$5 a\_b \{x\} \textasciitilde{} \textasciicircum{} \textbackslash{}"
    )
    assert tex_escape("**bold** & plain") == r"\textbf{bold} \& plain"
    assert unsupported_latex_chars("Zażółć gęślą jaźń, Größe – “ok”") == []
    assert unsupported_latex_chars("Привет") == ["П", "р", "и", "в", "е", "т"]


def test_latex_source_has_no_unescaped_user_text(resolved):
    cv = copy.copy(resolved)
    cv.headline = "Engineer 100% \\input{/etc/passwd}"
    src = render_latex_source(cv)
    assert "\\input{/etc/passwd}" not in src
    assert "100\\% \\textbackslash{}input\\{/etc/passwd\\}" in src


def test_unknown_engine_and_template(resolved, tmp_path):
    with pytest.raises(RenderError):
        render_cv(resolved, tmp_path, engine="word")
    other = copy.copy(resolved)
    other.template = "fancy"
    with pytest.raises(RenderError):
        render_cv(other, tmp_path, engine="html")


def test_auto_falls_back_to_html_without_pdflatex(resolved, tmp_path, monkeypatch):
    monkeypatch.setattr("ajs.cv.render.shutil.which", lambda name: None)
    monkeypatch.setattr("ajs.cv.pdf.browser_available", lambda: False)
    result = render_cv(resolved, tmp_path, engine="auto")
    assert result.engine == "html" and "pdf" not in result.files
    assert any("pdflatex not found" in w for w in result.warnings)
    with pytest.raises(LatexError):
        render_cv(resolved, tmp_path, engine="latex")


@pytest.mark.latex
@LATEX
def test_pdf_render(resolved, tmp_path):
    result = render_cv(resolved, tmp_path, engine="latex")
    assert result.engine == "latex" and result.primary == "pdf"
    assert result.files["pdf"].read_bytes().startswith(b"%PDF")
    assert result.sha256["pdf"] == sha(result.files["pdf"])
    assert result.page_count == 1
    assert not (tmp_path / "cv.tex").exists()


@pytest.mark.latex
@LATEX
def test_pdf_render_polish(spec, master, today, tmp_path):
    spec.update(language="pl", summary="Inżynier oprogramowania: Python, testy, zespoły magazynowe.")
    cv = resolve_variant(spec, master, today=today)
    result = render_cv(cv, tmp_path, engine="latex")
    from pypdf import PdfReader

    text = PdfReader(str(result.files["pdf"])).pages[0].extract_text()
    assert "Doświadczenie zawodowe" in text and "Inżynier oprogramowania" in text


@pytest.mark.latex
@LATEX
def test_latex_rejects_unsupported_script(spec, master, today, tmp_path, monkeypatch):
    spec["summary"] = "Инженер."
    cv = resolve_variant(spec, master, today=today)
    with pytest.raises(LatexError):
        render_cv(cv, tmp_path, engine="latex")
    monkeypatch.setattr("ajs.cv.pdf.browser_available", lambda: False)
    result = render_cv(cv, tmp_path, engine="auto")
    assert "pdf" not in result.files and result.warnings


def test_cover_letter(tmp_path, master):
    p = master.person
    ctx = {
        "sender": {"name": p.name, "email": p.email, "phone": p.phone, "location": p.location},
        "date": "1 December 2026",
        "company": "Example Corp",
        "subject": "Application: Backend Engineer",
        "greeting": "Dear Hiring Team,",
        "paragraphs": ["I build backend services in **Python**.", "I would like to <help> your team."],
        "closing": "Kind regards,",
    }
    result = render_cover_letter(ctx, tmp_path)
    md = result.files["md"].read_text(encoding="utf-8")
    assert md.startswith("Alex Example") and "**Application: Backend Engineer**" in md
    html = result.files["html"].read_text(encoding="utf-8")
    assert "<strong>Python</strong>" in html and "&lt;help&gt;" in html and "Alex Example<br>" in html
    txt = result.files["txt"].read_text(encoding="utf-8")
    assert "**" not in txt and "Application: Backend Engineer" in txt
    with pytest.raises(RenderError):
        render_cover_letter({"sender": ctx["sender"]}, tmp_path)


def test_markdown_lists_and_headings():
    html = markdown_to_html("# Title\n\n- one\n- *two*\n\nline  \nbreak")
    assert html == "<h1>Title</h1>\n<ul><li>one</li><li><em>two</em></li></ul>\n<p>line<br>break</p>"
