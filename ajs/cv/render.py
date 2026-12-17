"""Render a resolved CV to PDF (optional), HTML (always) and plain text (always).

A PDF comes from LaTeX or from the optional browser module; both are optional for
users. ``engine="auto"`` tries pdflatex when it is on PATH, then the browser module
(headless Chromium prints cv.html, see :mod:`ajs.cv.pdf`), and otherwise produces
HTML only: the user prints it to PDF in their own browser and registers the file with
``ajs cv attach-pdf``. pdflatex runs in a temporary directory, without shell escape,
with a timeout; failures are reported with the relevant part of the log.

Output directory layout (``artifacts/cv/<cv_version_id>/``): cv.pdf (when a PDF
engine worked or a PDF was attached), cv.html, cv.txt, spec.json.
"""

from __future__ import annotations

import hashlib
import html as _html
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jinja2
from markupsafe import Markup

from .. import __version__
from ..paths import REPO_ROOT
from . import i18n
from .variant import ResolvedCV

TEMPLATES_DIR = REPO_ROOT / "templates" / "cv"
ENGINES = ("auto", "latex", "browser", "html")
PDF_FILE = "cv.pdf"


class RenderError(RuntimeError):
    """Rendering failed (missing template, unsupported characters, ...)."""


class LatexError(RenderError):
    def __init__(self, message: str, log_tail: str = "", log_path: Path | None = None):
        super().__init__(message + (f"\n{log_tail}" if log_tail else ""))
        self.log_tail = log_tail
        self.log_path = log_path


@dataclass
class RenderResult:
    out_dir: Path
    engine: str  # "latex" or "browser" when a PDF was produced, else "html"
    files: dict[str, Path] = field(default_factory=dict)  # pdf|html|txt|spec
    sha256: dict[str, str] = field(default_factory=dict)
    page_count: int | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def primary(self) -> str:
        return "pdf" if "pdf" in self.files else "html"

    @property
    def primary_sha256(self) -> str:
        return self.sha256[self.primary]

    def to_dict(self) -> dict:
        return {
            "out_dir": str(self.out_dir),
            "engine": self.engine,
            "files": {k: str(v) for k, v in self.files.items()},
            "sha256": dict(self.sha256),
            "primary": self.primary,
            "page_count": self.page_count,
            "warnings": list(self.warnings),
        }


# --------------------------------------------------------------------------- helpers


def latex_available() -> bool:
    return shutil.which("pdflatex") is not None


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write(path: Path, data: bytes) -> str:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    return sha256_bytes(data)


_TEX_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
    "<": r"\textless{}",
    ">": r"\textgreater{}",
    "|": r"\textbar{}",
    "\xa0": "~",
    "•": r"\textbullet{}",
    "…": r"\ldots{}",
    "€": r"\texteuro{}",
    "™": r"\texttrademark{}",
    "°": r"\textdegree{}",
    "×": r"$\times$",
    "→": r"$\rightarrow$",
    "−": "-",
    "\u200b": "",
    "\xad": "",
}
_TEX_RE = re.compile("|".join(re.escape(k) for k in _TEX_ESCAPES))
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
# Characters pdflatex (T1 + utf8 inputenc) handles: Latin-1, Latin Extended-A, common punctuation.
_TEX_SAFE_EXTRA = set("–—‘’‚“”„‹›«»′″·ȘșȚț") | set(_TEX_ESCAPES)


def tex_escape(value: Any) -> str:
    """Escape LaTeX special characters; ``**text**`` becomes bold."""
    s = str(value if value is not None else "")
    s = re.sub(r"\s*\n\s*", " ", s)
    parts = _BOLD_RE.split(s)
    out = []
    for n, part in enumerate(parts):
        esc = _TEX_RE.sub(lambda m: _TEX_ESCAPES[m.group(0)], part)
        out.append(f"\\textbf{{{esc}}}" if n % 2 else esc)
    return "".join(out)


def tex_url(value: Any) -> str:
    """Escape a URL for \\href: only characters that break the argument."""
    s = str(value or "")
    s = s.replace("\\", "").replace("{", "%7B").replace("}", "%7D")
    return s.replace("%", r"\%").replace("#", r"\#")


def href(url: str) -> str:
    url = (url or "").strip()
    if not url:
        return ""
    if re.match(r"^[a-z][a-z0-9+.-]*:", url, re.IGNORECASE):
        return url
    return f"https://{url}"


def display_url(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", (url or "").strip()).rstrip("/")


def unsupported_latex_chars(text: str) -> list[str]:
    bad = []
    for ch in text:
        if ch in ("\n", "\t") or 32 <= ord(ch) < 0x0180 or ch in _TEX_SAFE_EXTRA:
            continue
        if ch not in bad:
            bad.append(ch)
    return bad


def _context(cv: ResolvedCV) -> dict:
    contact_items = []
    for kind, value in cv.contacts:
        if kind == "email":
            contact_items.append({"text": value, "href": f"mailto:{value}"})
        elif kind == "phone":
            contact_items.append({"text": value, "href": "tel:" + re.sub(r"[^\d+]", "", value)})
        else:
            contact_items.append({"text": value, "href": ""})
    for label, url in cv.links:
        shown = display_url(url)
        text = shown if (not label or display_url(label) == shown) else f"{label}: {shown}"
        contact_items.append({"text": text, "href": href(url)})
    return {
        "language": cv.language,
        "paper": cv.paper,
        "name": cv.name,
        "headline": cv.headline,
        "contact_items": contact_items,
        "summary": cv.summary,
        "sections": cv.sections,
        "headings": cv.headings,
        "skills": cv.skills,
        "entries": {
            "experience": cv.experience,
            "projects": cv.projects,
            "education": cv.education,
            "certifications": cv.certifications,
        },
        "languages": cv.languages,
        "footer_note": cv.footer_note,
        "cv_label": i18n.label(cv.language, "cv"),
    }


def _template_path(template_dir: Path, kind: str, name: str, suffix: str) -> Path:
    path = template_dir / kind / f"{name}.{suffix}.j2"
    if not path.is_file():
        raise RenderError(f"template not found: {path}")
    return path


def render_latex_source(cv: ResolvedCV, *, template_dir: Path | None = None) -> str:
    tdir = Path(template_dir or TEMPLATES_DIR)
    path = _template_path(tdir, "latex", cv.template, "tex")
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(path.parent)),
        block_start_string="((*",
        block_end_string="*))",
        variable_start_string="(((",
        variable_end_string=")))",
        comment_start_string="((#",
        comment_end_string="#))",
        trim_blocks=True,
        lstrip_blocks=True,
        autoescape=False,
        undefined=jinja2.StrictUndefined,
        keep_trailing_newline=True,
    )
    env.filters["tex"] = tex_escape
    env.filters["texurl"] = tex_url
    env.filters["href"] = href
    return env.get_template(path.name).render(**_context(cv))


def _markup(value: Any) -> Markup:
    escaped = _html.escape(str(value or ""), quote=False)
    return Markup(_BOLD_RE.sub(r"<strong>\1</strong>", escaped))


def render_html(cv: ResolvedCV, *, template_dir: Path | None = None) -> str:
    tdir = Path(template_dir or TEMPLATES_DIR)
    path = _template_path(tdir, "html", cv.template, "html")
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(path.parent)),
        autoescape=True,
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["markup"] = _markup
    env.filters["href"] = href
    return env.get_template(path.name).render(**_context(cv))


def _plain(value: str) -> str:
    return _BOLD_RE.sub(r"\1", value or "")


def render_text(cv: ResolvedCV) -> str:
    """Plain text version (also what an ATS should be able to read)."""
    ctx = _context(cv)
    lines = [cv.name]
    if cv.headline:
        lines.append(cv.headline)
    if ctx["contact_items"]:
        lines.append(" | ".join(i["text"] for i in ctx["contact_items"]))

    def heading(title: str) -> None:
        lines.extend(["", title, "-" * len(title)])

    for section in cv.sections:
        heading(cv.headings[section])
        if section == "summary":
            lines.append(_plain(cv.summary))
        elif section == "skills":
            lines.extend(f"{g.label}: {', '.join(g.items)}" for g in cv.skills)
        elif section in ("experience", "projects", "education", "certifications"):
            for n, e in enumerate(ctx["entries"][section]):
                if n:
                    lines.append("")
                lines.append(f"{e.title}, {e.org}" if e.org else e.title)
                meta = " | ".join(x for x in (e.dates, e.location, display_url(e.url)) if x)
                if meta:
                    lines.append(meta)
                if e.details:
                    lines.append(e.details)
                lines.extend(f"- {_plain(b)}" for b in e.bullets)
        elif section == "languages":
            lines.append(", ".join(f"{name} ({level})" for name, level in cv.languages))
    if cv.footer_note:
        lines.extend(["", cv.footer_note])
    return "\n".join(lines).rstrip() + "\n"


# --------------------------------------------------------------------------- LaTeX


def _log_excerpt(log: str, limit: int = 30) -> str:
    lines = log.splitlines()
    for n, line in enumerate(lines):
        if line.startswith("!") or re.match(r"^[^:\s]+\.tex:\d+:", line):
            return "\n".join(lines[n : n + 12])
    return "\n".join(lines[-limit:])


def compile_latex(source: str, *, timeout: float = 90, pdflatex: str | None = None) -> tuple[bytes, str]:
    """Compile LaTeX source in a temporary directory. Returns (pdf bytes, log text)."""
    exe = pdflatex or shutil.which("pdflatex")
    if not exe:
        raise LatexError("pdflatex is not installed (use engine='html' or install a TeX distribution)")
    with tempfile.TemporaryDirectory(prefix="ajs-cv-") as tmp:
        tex = Path(tmp) / "cv.tex"
        tex.write_text(source, encoding="utf-8")
        cmd = [exe, "-interaction=nonstopmode", "-halt-on-error", "-no-shell-escape", "-file-line-error", tex.name]
        try:
            proc = subprocess.run(cmd, cwd=tmp, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired as exc:
            raise LatexError(f"pdflatex timed out after {timeout:g} s") from exc
        except OSError as exc:
            raise LatexError(f"cannot run pdflatex: {exc}") from exc
        log_path = tex.with_suffix(".log")
        log = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else proc.stdout.decode("utf-8", "replace")
        pdf = tex.with_suffix(".pdf")
        if proc.returncode != 0 or not pdf.exists():
            raise LatexError(f"pdflatex failed (exit code {proc.returncode})", _log_excerpt(log))
        return pdf.read_bytes(), log


def pdf_page_count(path: Path) -> int | None:
    try:
        from pypdf import PdfReader

        return len(PdfReader(str(path)).pages)
    except Exception:  # noqa: BLE001 - a broken PDF is reported by the ATS check
        return None


# --------------------------------------------------------------------------- main entry


def render_cv(
    cv: ResolvedCV,
    out_dir: str | Path,
    *,
    engine: str = "auto",
    template_dir: Path | None = None,
    timeout: float = 90,
    keep_tex: bool = False,
) -> RenderResult:
    """Write cv.html, cv.txt, spec.json and (a PDF engine available) cv.pdf into ``out_dir``.

    engine: ``auto`` (PDF from LaTeX, else from the browser module, else HTML only),
    ``latex`` (raises LatexError when the PDF cannot be produced), ``browser`` (raises
    BrowserPdfError) or ``html``.
    """
    if engine not in ENGINES:
        raise RenderError(f"unknown engine '{engine}' (use {', '.join(ENGINES)})")
    out = Path(out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    result = RenderResult(out_dir=out, engine="html")

    html_text = render_html(cv, template_dir=template_dir)
    result.files["html"] = out / "cv.html"
    result.sha256["html"] = _write(result.files["html"], html_text.encode("utf-8"))

    txt = render_text(cv)
    result.files["txt"] = out / "cv.txt"
    result.sha256["txt"] = _write(result.files["txt"], txt.encode("utf-8"))

    for stale in (PDF_FILE, "cv.tex", "latex.log"):
        (out / stale).unlink(missing_ok=True)

    pdf_bytes: bytes | None = None
    want_latex = engine == "latex" or (engine == "auto" and latex_available())
    if want_latex:
        try:
            source = render_latex_source(cv, template_dir=template_dir)
            bad = unsupported_latex_chars(txt)
            if bad:
                raise LatexError(
                    "characters not supported by the pdflatex template: " + " ".join(repr(c) for c in bad[:10])
                    + " (use engine='html' or 'browser' for this language/script)"
                )
            if keep_tex:
                _write(out / "cv.tex", source.encode("utf-8"))
            pdf_bytes, _log = compile_latex(source, timeout=timeout)
            result.engine = "latex"
        except LatexError as exc:
            if engine == "latex":
                if exc.log_tail:
                    (out / "latex.log").write_text(exc.log_tail, encoding="utf-8")
                raise
            result.warnings.append(f"LaTeX PDF not produced: {str(exc).splitlines()[0]}")

    from . import pdf as _pdf

    want_browser = engine == "browser" or (engine == "auto" and pdf_bytes is None and _pdf.browser_available())
    if want_browser:
        try:
            pdf_bytes = _pdf.print_html_to_pdf(result.files["html"], paper=cv.paper, timeout=timeout)
            result.engine = "browser"
        except _pdf.BrowserPdfError as exc:
            if engine == "browser":
                raise
            result.warnings.append(f"browser PDF not produced: {exc}")

    if engine == "auto" and pdf_bytes is None:
        missing = [] if want_latex else ["pdflatex not found"]
        if not want_browser:
            missing.append("browser module not installed")
        result.warnings.append(
            ("; ".join(missing) + ": " if missing else "")
            + "produced HTML only (print cv.html to PDF in a browser and register it with `ajs cv attach-pdf`)"
        )

    if pdf_bytes is not None:
        result.files["pdf"] = out / PDF_FILE
        result.sha256["pdf"] = _write(result.files["pdf"], pdf_bytes)
        result.page_count = pdf_page_count(result.files["pdf"])
        if cv.page_budget and result.page_count and result.page_count > cv.page_budget:
            result.warnings.append(f"{result.page_count} pages, budget {cv.page_budget} (advisory: shorten the selection, never the font)")

    resolved = cv.to_dict()
    resolved.pop("spec", None)
    record = {
        "generator": f"agentic-job-search {__version__}",
        "engine": result.engine,
        "master_sha256": cv.master_sha256,
        "spec": cv.spec,
        "resolved": resolved,
    }
    result.files["spec"] = out / "spec.json"
    data = json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True, default=str).encode("utf-8")
    result.sha256["spec"] = _write(result.files["spec"], data)
    return result


# --------------------------------------------------------------------------- cover letter


@dataclass
class LetterResult:
    out_dir: Path
    files: dict[str, Path]
    sha256: dict[str, str]
    markdown: str

    def to_dict(self) -> dict:
        return {"out_dir": str(self.out_dir), "files": {k: str(v) for k, v in self.files.items()}, "sha256": dict(self.sha256)}


def _inline_md(text: str) -> str:
    s = _html.escape(text, quote=False)
    s = _BOLD_RE.sub(r"<strong>\1</strong>", s)
    s = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])", r"<em>\1</em>", s)
    return s


_LIST_ITEM = re.compile(r"^\s*[-*]\s+")


def markdown_to_html(md: str) -> str:
    """Minimal Markdown for letters: paragraphs, hard breaks, headings, lists, bold, italic."""
    blocks = re.split(r"\n\s*\n", md.strip())
    out = []
    for block in blocks:
        lines = block.split("\n")
        if all(_LIST_ITEM.match(ln) for ln in lines):
            items = "".join("<li>" + _inline_md(_LIST_ITEM.sub("", ln)) + "</li>" for ln in lines)
            out.append(f"<ul>{items}</ul>")
            continue
        m = re.match(r"^(#{1,3})\s+(.*)$", block)
        if m and len(lines) == 1:
            level = len(m.group(1))
            out.append(f"<h{level}>{_inline_md(m.group(2))}</h{level}>")
            continue
        parts = []
        for n, ln in enumerate(lines):
            hard = ln.endswith("  ") or ln.endswith("\\")
            text = _inline_md(ln.rstrip(" \\"))
            parts.append(text + ("<br>" if hard and n < len(lines) - 1 else (" " if n < len(lines) - 1 else "")))
        out.append(f"<p>{''.join(parts)}</p>")
    return "\n".join(out)


def markdown_to_text(md: str) -> str:
    s = _BOLD_RE.sub(r"\1", md)
    s = re.sub(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])", r"\1", s)
    s = re.sub(r"^#{1,3}\s+", "", s, flags=re.MULTILINE)
    s = re.sub(r"[ \\]+$", "", s, flags=re.MULTILINE)
    return s.strip() + "\n"


def render_cover_letter(
    context: dict,
    out_dir: str | Path,
    *,
    template_path: str | Path | None = None,
    template_dir: Path | None = None,
    language: str = "en",
    paper: str = "a4",
) -> LetterResult:
    """Render letter.md, letter.html and letter.txt from the cover-letter template.

    The text comes from ``context`` (see the template header); run the claim
    audit (``ajs.cv.audit.audit_text``) on the result before it is sent.
    """
    tdir = Path(template_dir or TEMPLATES_DIR)
    path = Path(template_path) if template_path else tdir / "letters" / "cover-letter.md.j2"
    if not path.is_file():
        raise RenderError(f"template not found: {path}")
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(path.parent)), undefined=jinja2.StrictUndefined, autoescape=False)
    ctx = {"recipient": "", "footer_note": "", **context}
    try:
        md = env.get_template(path.name).render(**ctx).strip() + "\n"
    except jinja2.UndefinedError as exc:
        raise RenderError(f"cover letter context is missing a value: {exc}") from exc
    html_tpl = _template_path(tdir, "html", "letter", "html")
    page_env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(html_tpl.parent)), autoescape=True)
    sender = context.get("sender") or {}
    title = f"{sender.get('name', '')} - {context.get('subject', '')}".strip(" -")
    page = page_env.get_template(html_tpl.name).render(body=Markup(markdown_to_html(md)), title=title, language=language, paper=paper)

    out = Path(out_dir).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    files = {"md": out / "letter.md", "html": out / "letter.html", "txt": out / "letter.txt"}
    sha = {
        "md": _write(files["md"], md.encode("utf-8")),
        "html": _write(files["html"], page.encode("utf-8")),
        "txt": _write(files["txt"], markdown_to_text(md).encode("utf-8")),
    }
    return LetterResult(out, files, sha, md)
