from __future__ import annotations

import zipfile

import pytest

from ajs.cv import ImportError_, copy_source, extract_text, import_cv

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _docx(path, body_xml: str, header_xml: str | None = None) -> None:
    doc = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="{W_NS}"><w:body>{body_xml}</w:body></w:document>'
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types/>')
        zf.writestr("word/document.xml", doc)
        if header_xml:
            zf.writestr("word/header1.xml", f'<?xml version="1.0"?><w:hdr xmlns:w="{W_NS}">{header_xml}</w:hdr>')


def p(*runs: str) -> str:
    return "<w:p>" + "".join(runs) + "</w:p>"


def r(text: str) -> str:
    return f'<w:r><w:t xml:space="preserve">{text}</w:t></w:r>'


def test_docx_extraction(tmp_path):
    body = (
        p(r("Alex "), r("Example"))
        + p(r("Software Engineer"), "<w:r><w:tab/></w:r>", r("2021 – present"))
        + p("<w:r><w:delText>deleted text</w:delText></w:r>", r("Built a REST API"))
        + "<w:tbl><w:tr><w:tc>" + p(r("Python")) + "</w:tc><w:tc>" + p(r("Docker")) + "</w:tc></w:tr></w:tbl>"
        + p(r("Line one"), "<w:r><w:br/></w:r>", r("Line two"))
    )
    path = tmp_path / "cv.docx"
    _docx(path, body, header_xml=p(r("alex@example.com")))
    ex = extract_text(path)
    assert ex.kind == "docx" and ex.extractor == "docx-xml"
    lines = ex.text.splitlines()
    assert lines[0] == "alex@example.com"
    assert "Alex Example" in lines and "Software Engineer\t2021 – present" in lines
    assert "Built a REST API" in lines and "deleted text" not in ex.text
    assert "Python" in lines and "Docker" in lines
    assert "Line one" in lines and "Line two" in lines


def test_docx_with_doctype_is_refused(tmp_path):
    path = tmp_path / "evil.docx"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x>&a;</x>')
    with pytest.raises(ImportError_):
        extract_text(path)


def test_not_a_docx(tmp_path):
    path = tmp_path / "broken.docx"
    path.write_bytes(b"not a zip")
    with pytest.raises(ImportError_):
        extract_text(path)


def test_odt_extraction(tmp_path):
    ns = 'xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
    content = (
        f'<?xml version="1.0"?><office:document-content {ns}><office:body><office:text>'
        "<text:h>Alex Example</text:h><text:p>Software<text:s text:c=\"2\"/>Engineer<text:tab/>Acme Robotics</text:p>"
        "</office:text></office:body></office:document-content>"
    )
    path = tmp_path / "cv.odt"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("content.xml", content)
    ex = extract_text(path)
    assert ex.text.splitlines() == ["Alex Example", "Software  Engineer\tAcme Robotics"]


def test_txt_md_html(tmp_path):
    (tmp_path / "cv.txt").write_text("Alex Example\r\nSoftware Engineer   \n\n\n\nPython\n", encoding="utf-8")
    assert extract_text(tmp_path / "cv.txt").text == "Alex Example\nSoftware Engineer\n\nPython\n"
    (tmp_path / "cv.md").write_bytes("# Alex Example\nZażółć".encode("cp1250"))
    ex = extract_text(tmp_path / "cv.md")
    assert ex.text.startswith("# Alex Example") and ex.warnings
    (tmp_path / "cv.html").write_text(
        "<html><head><style>p{}</style></head><body><h1>Alex Example</h1><ul><li>Python</li><li>Docker</li></ul>"
        "<script>alert(1)</script></body></html>",
        encoding="utf-8",
    )
    text = extract_text(tmp_path / "cv.html").text
    assert "Alex Example" in text and "- Python" in text and "alert" not in text and "p{}" not in text


def test_unsupported_and_missing(tmp_path):
    (tmp_path / "cv.doc").write_bytes(b"\xd0\xcf\x11\xe0")
    with pytest.raises(ImportError_, match="DOCX or PDF"):
        extract_text(tmp_path / "cv.doc")
    with pytest.raises(ImportError_):
        extract_text(tmp_path / "missing.pdf")


def test_copy_source_and_import(tmp_path):
    src = tmp_path / "My CV (final).txt"
    src.write_text("Alex Example\n", encoding="utf-8")
    dest = tmp_path / "sources"
    first, digest = copy_source(src, dest)
    again, digest2 = copy_source(src, dest)
    assert first == again and digest == digest2 and first.name == "My_CV_final.txt"
    src.write_text("Alex Example, updated\n", encoding="utf-8")
    second, _ = copy_source(src, dest)
    assert second.name == "My_CV_final-2.txt" and first.read_text() == "Alex Example\n"
    result = import_cv(src, dest)
    assert result.stored_path == second and "updated" in result.extracted.text
    assert result.to_dict()["sha256"] == result.sha256


@pytest.mark.latex
def test_pdf_extraction_of_generated_cv(rendered_pdf):
    ex = extract_text(rendered_pdf)
    assert ex.kind == "pdf" and ex.pages == 1 and not ex.warnings
    assert ex.text.startswith("Alex Example")
    assert "Reduced" not in ex.text and "Cut the test suite run time" in ex.text
