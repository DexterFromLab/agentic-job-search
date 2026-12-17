"""Master CV, per-offer variants, renderers, ATS check and claim audit.

Pure library: no database access. The CLI (``ajs cv ...``) and services wire
these functions to ``cv_versions`` rows and ``$AJS_HOME/artifacts/cv/<id>/``.

Typical flow::

    master = load_master(paths.master_cv_file)            # MasterCVError on errors
    spec = load_variant("spec.yaml")
    issues = validate_variant(spec, master)               # list[Issue]
    cv = resolve_variant(spec, master)                    # VariantError on errors
    result = render_cv(cv, out_dir, engine="auto")        # cv.pdf?, cv.html, cv.txt, spec.json
    ats = check_pdf(result.files["pdf"], cv)              # when a PDF exists
    audit = audit_resolved(cv, master)                    # or audit_file(sent_pdf, master)
"""

from .ats import ATSReport, Check, check_pdf
from .audit import AuditReport, audit_file, audit_resolved, audit_text
from .importer import ExtractedText, ImportError_, ImportResult, copy_source, extract_text, import_cv
from .issues import ERROR, INFO, NEEDS_CONFIRMATION, WARNING, Issue, count_by_severity, has_errors
from .render import (
    LatexError,
    LetterResult,
    RenderError,
    RenderResult,
    latex_available,
    render_cover_letter,
    render_cv,
    render_html,
    render_latex_source,
    render_text,
)
from .schema import (
    FactRef,
    MasterCV,
    MasterCVError,
    build_master,
    candidate_summary,
    file_sha256,
    load_master,
    read_master_yaml,
    unconfirmed_facts,
    validate_master,
)
from .variant import ResolvedCV, VariantError, load_variant, resolve_variant, spec_json, validate_variant

__all__ = [
    "ATSReport", "AuditReport", "Check", "ERROR", "ExtractedText", "FactRef", "INFO", "ImportError_", "ImportResult",
    "Issue", "LatexError", "LetterResult", "MasterCV", "MasterCVError", "NEEDS_CONFIRMATION", "RenderError",
    "RenderResult", "ResolvedCV", "VariantError", "WARNING", "audit_file", "audit_resolved", "audit_text",
    "build_master", "candidate_summary", "check_pdf", "copy_source", "count_by_severity", "extract_text", "file_sha256", "has_errors",
    "import_cv", "latex_available", "load_master", "load_variant", "read_master_yaml", "render_cover_letter",
    "render_cv", "render_html", "render_latex_source", "render_text", "resolve_variant", "spec_json",
    "unconfirmed_facts", "validate_master", "validate_variant",
]
