"""Extract plain text from an existing CV so the agent can structure it.

Supported: PDF (pypdf, fallback to the ``pdftotext`` tool when present), DOCX
and ODT (zip + XML, no extra dependency), TXT/Markdown, HTML. Everything runs
locally: no network, no LLM. The extracted text is raw material; facts taken
from it enter the master CV with ``confirmed: false`` until the user confirms.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

MAX_XML_BYTES = 30 * 1024 * 1024
TEXT_SUFFIXES = {".txt", ".md", ".markdown", ".text"}
HTML_SUFFIXES = {".html", ".htm"}
SUPPORTED_SUFFIXES = {".pdf", ".docx", ".odt", *TEXT_SUFFIXES, *HTML_SUFFIXES}


class ImportError_(ValueError):
    """The file cannot be read or its format is not supported."""


@dataclass
class ExtractedText:
    path: Path
    kind: str  # pdf|docx|odt|text|html
    text: str
    extractor: str
    pages: int | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def word_count(self) -> int:
        return len(self.text.split())

    def to_dict(self) -> dict:
        return {
            "path": str(self.path),
            "kind": self.kind,
            "extractor": self.extractor,
            "pages": self.pages,
            "words": self.word_count,
            "warnings": list(self.warnings),
            "text": self.text,
        }


@dataclass
class ImportResult:
    stored_path: Path
    sha256: str
    extracted: ExtractedText

    def to_dict(self) -> dict:
        return {"stored_path": str(self.stored_path), "sha256": self.sha256, **self.extracted.to_dict()}


# --------------------------------------------------------------------------- PDF


def extract_pdf_text(path: str | Path) -> tuple[str, str, int | None, list[str]]:
    """Returns (text, extractor, page_count, warnings). Never raises for unreadable text layers."""
    p = Path(path)
    warnings: list[str] = []
    text, pages, extractor = "", None, "pypdf"
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(p))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception:  # noqa: BLE001
                warnings.append("PDF is encrypted")
        pages = len(reader.pages)
        text = "\n\n".join((page.extract_text() or "").strip() for page in reader.pages)
    except Exception as exc:  # noqa: BLE001 - fall back to pdftotext below
        warnings.append(f"pypdf could not read the file: {exc}")
    if len(text.split()) < 20 and shutil.which("pdftotext"):
        try:
            out = subprocess.run(
                ["pdftotext", "-enc", "UTF-8", str(p), "-"], capture_output=True, timeout=60, check=False
            ).stdout.decode("utf-8", "replace")
            if len(out.split()) > len(text.split()):
                text, extractor = out, "pdftotext"
        except (OSError, subprocess.TimeoutExpired) as exc:
            warnings.append(f"pdftotext failed: {exc}")
    if not text.strip():
        warnings.append("no text layer found (scanned image?): OCR is not supported, ask the user for a text version")
    return text.replace("\x0c", "\n").strip() + ("\n" if text.strip() else ""), extractor, pages, warnings


# --------------------------------------------------------------------------- DOCX / ODT

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TEXT_NS = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"


def _read_member(zf: zipfile.ZipFile, name: str) -> bytes:
    info = zf.getinfo(name)
    if info.file_size > MAX_XML_BYTES:
        raise ImportError_(f"{name} is too large ({info.file_size} bytes)")
    data = zf.read(name)
    if b"<!DOCTYPE" in data[:2048].upper() or b"<!ENTITY" in data[:4096].upper():
        raise ImportError_(f"{name} contains a DOCTYPE/ENTITY declaration; refusing to parse it")
    return data


def _docx_paragraphs(root: ET.Element) -> list[str]:
    paragraphs: list[str] = []

    def para_text(p: ET.Element, nested: list[ET.Element]) -> str:
        buf: list[str] = []

        def rec(el: ET.Element) -> None:
            for child in el:
                if child.tag == f"{W}p":
                    nested.append(child)
                    continue
                if child.tag == f"{W}t":
                    buf.append(child.text or "")
                elif child.tag == f"{W}tab":
                    buf.append("\t")
                elif child.tag in (f"{W}br", f"{W}cr"):
                    buf.append("\n")
                elif child.tag in (f"{W}delText", f"{W}instrText"):
                    continue
                rec(child)

        rec(p)
        return "".join(buf)

    def walk(el: ET.Element) -> None:
        for child in el:
            if child.tag == f"{W}p":
                nested: list[ET.Element] = []
                paragraphs.append(para_text(child, nested))
                for n in nested:
                    walk_para(n)
            elif child.tag == f"{W}tc":
                walk(child)
                paragraphs.append("")
            else:
                walk(child)

    def walk_para(p: ET.Element) -> None:
        nested: list[ET.Element] = []
        paragraphs.append(para_text(p, nested))
        for n in nested:
            walk_para(n)

    walk(root)
    return paragraphs


def extract_docx_text(path: str | Path) -> str:
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            if "word/document.xml" not in names:
                raise ImportError_("not a DOCX file (word/document.xml missing)")
            parts = sorted(n for n in names if re.fullmatch(r"word/header\d*\.xml", n))
            parts += ["word/document.xml"]
            parts += sorted(n for n in names if re.fullmatch(r"word/footer\d*\.xml", n))
            out: list[str] = []
            for name in parts:
                root = ET.fromstring(_read_member(zf, name))
                paras = _docx_paragraphs(root)
                out.append("\n".join(paras))
    except zipfile.BadZipFile as exc:
        raise ImportError_(f"not a valid DOCX (zip) file: {exc}") from exc
    except ET.ParseError as exc:
        raise ImportError_(f"DOCX XML could not be parsed: {exc}") from exc
    return _tidy("\n".join(out))


def extract_odt_text(path: str | Path) -> str:
    try:
        with zipfile.ZipFile(path) as zf:
            if "content.xml" not in zf.namelist():
                raise ImportError_("not an ODT file (content.xml missing)")
            root = ET.fromstring(_read_member(zf, "content.xml"))
    except zipfile.BadZipFile as exc:
        raise ImportError_(f"not a valid ODT (zip) file: {exc}") from exc
    except ET.ParseError as exc:
        raise ImportError_(f"ODT XML could not be parsed: {exc}") from exc
    paragraphs: list[str] = []

    def text_of(el: ET.Element) -> str:
        buf = [el.text or ""]
        for child in el:
            if child.tag == f"{TEXT_NS}tab":
                buf.append("\t")
            elif child.tag == f"{TEXT_NS}line-break":
                buf.append("\n")
            elif child.tag == f"{TEXT_NS}s":
                buf.append(" " * int(child.get(f"{TEXT_NS}c", "1")))
            elif child.tag not in (f"{TEXT_NS}p", f"{TEXT_NS}h"):
                buf.append(text_of(child))
            buf.append(child.tail or "")
        return "".join(buf)

    for el in root.iter():
        if el.tag in (f"{TEXT_NS}p", f"{TEXT_NS}h"):
            paragraphs.append(text_of(el))
    return _tidy("\n".join(paragraphs))


# --------------------------------------------------------------------------- text / HTML


class _HTMLText(HTMLParser):
    BLOCK = {"p", "div", "br", "li", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "header", "footer", "ul", "ol", "table"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")
            if tag == "li":
                self.parts.append("- ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self.skip = max(0, self.skip - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(re.sub(r"\s+", " ", data))


def html_to_text(markup: str) -> str:
    parser = _HTMLText()
    parser.feed(markup)
    return _tidy("".join(parser.parts))


def _decode(data: bytes, warnings: list[str]) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        warnings.append("file is not UTF-8; decoded as Latin-1, check special characters")
        return data.decode("latin-1")


def _tidy(text: str) -> str:
    lines = [re.sub(r"[ \t]+$", "", ln) for ln in text.replace("\r\n", "\n").split("\n")]
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()
    return out + "\n" if out else ""


# --------------------------------------------------------------------------- API


def extract_text(path: str | Path) -> ExtractedText:
    """Extract text from a CV file (pdf, docx, odt, txt, md, html)."""
    p = Path(path).expanduser()
    if not p.is_file():
        raise ImportError_(f"file not found: {p}")
    suffix = p.suffix.lower()
    warnings: list[str] = []
    if suffix == ".pdf":
        text, extractor, pages, warnings = extract_pdf_text(p)
        return ExtractedText(p, "pdf", text, extractor, pages, warnings)
    if suffix == ".docx":
        return ExtractedText(p, "docx", extract_docx_text(p), "docx-xml")
    if suffix == ".odt":
        return ExtractedText(p, "odt", extract_odt_text(p), "odt-xml")
    if suffix in TEXT_SUFFIXES:
        return ExtractedText(p, "text", _tidy(_decode(p.read_bytes(), warnings)), "plain", None, warnings)
    if suffix in HTML_SUFFIXES:
        return ExtractedText(p, "html", html_to_text(_decode(p.read_bytes(), warnings)), "html", None, warnings)
    if suffix in (".doc", ".rtf", ".pages"):
        raise ImportError_(f"'{suffix}' is not supported: save the file as DOCX or PDF and import it again")
    raise ImportError_(f"unsupported file type '{suffix}' (supported: {', '.join(sorted(SUPPORTED_SUFFIXES))})")


def copy_source(src: str | Path, dest_dir: str | Path) -> tuple[Path, str]:
    """Copy an original CV into the data home (``profile/sources``) without overwriting.

    Returns (stored path, sha256). An identical file already stored is reused.
    """
    s = Path(src).expanduser()
    data = s.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    d = Path(dest_dir).expanduser()
    d.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^\w.\-]+", "_", s.stem).strip("._") or "cv"
    target = d / f"{stem}{s.suffix.lower()}"
    n = 1
    while target.exists():
        if hashlib.sha256(target.read_bytes()).hexdigest() == digest:
            return target, digest
        n += 1
        target = d / f"{stem}-{n}{s.suffix.lower()}"
    target.write_bytes(data)
    return target, digest


def import_cv(src: str | Path, sources_dir: str | Path) -> ImportResult:
    """Copy the file into ``sources_dir`` and extract its text (for ``ajs cv import``)."""
    extracted_first = extract_text(src)  # fail before copying unsupported files
    stored, digest = copy_source(src, sources_dir)
    extracted_first.path = stored
    return ImportResult(stored, digest, extracted_first)
