from __future__ import annotations

import pytest

from ajs.cv import check_pdf, render_text


def by_name(report):
    return {c.name: c for c in report.checks}


@pytest.mark.latex
def test_generated_pdf_passes(rendered_pdf, resolved):
    report = check_pdf(rendered_pdf, resolved)
    checks = by_name(report)
    assert report.status == "pass", report.to_dict()
    assert report.ok and report.page_count == 1 and report.word_count > 80
    for name in ("text_extractable", "characters", "name_on_top", "contact_email", "contact_phone", "headings", "key_facts", "file_size"):
        assert checks[name].status == "pass", (name, checks[name].detail)
    assert "Experience" in report.text and "\ufb01" not in report.text  # no fi ligature


@pytest.mark.latex
def test_missing_key_fact_and_heading_fail(rendered_pdf, resolved):
    report = check_pdf(rendered_pdf, resolved, key_facts=["Acme Robotics", "Nonexistent Corp"], expected_headings=["Experience", "Publications"])
    checks = by_name(report)
    assert report.status == "fail" and not report.ok
    assert "Nonexistent Corp" in checks["key_facts"].detail
    assert "Publications" in checks["headings"].detail


def test_page_budget_is_advisory(tmp_path, monkeypatch, resolved):
    pdf = tmp_path / "long.pdf"
    pdf.write_bytes(b"%PDF-1.4 stand-in")
    monkeypatch.setattr("ajs.cv.ats.extract_pdf_text", lambda path: (render_text(resolved), "pypdf", 3, []))
    report = check_pdf(pdf, resolved)  # the variant's budget is 2 pages
    checks = by_name(report)
    assert checks["page_count"].status == "warn" and "budget 2" in checks["page_count"].detail
    assert checks["key_facts"].status == "pass" and checks["headings"].status == "pass"
    assert report.status == "warn" and report.ok


def test_suspicious_characters_and_missing_text(tmp_path, monkeypatch, resolved):
    pdf = tmp_path / "fake.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    text = "Alex Example\nOf\ufb01ce work \ue001 (cid:12)\n" + "word " * 100

    monkeypatch.setattr("ajs.cv.ats.extract_pdf_text", lambda path: (text, "pypdf", 1, []))
    report = check_pdf(pdf, resolved)
    checks = by_name(report)
    assert checks["characters"].status == "fail"
    for label in ("ligature", "private-use", "cid"):
        assert label in checks["characters"].detail
    assert checks["contact_email"].status == "fail"

    monkeypatch.setattr("ajs.cv.ats.extract_pdf_text", lambda path: ("", "pypdf", 1, ["no text layer found"]))
    report = check_pdf(pdf, resolved)
    assert by_name(report)["text_extractable"].status == "fail"


def test_missing_file(tmp_path):
    report = check_pdf(tmp_path / "nope.pdf")
    assert report.status == "fail" and report.checks[0].name == "readable"


def test_corrupt_pdf_fails_without_exception(tmp_path):
    pdf = tmp_path / "broken.pdf"
    pdf.write_bytes(b"this is not a pdf")
    report = check_pdf(pdf)
    checks = by_name(report)
    assert report.status == "fail"
    assert checks["text_extractable"].status == "fail"
