"""Allowed values of vocabulary fields and their human-readable labels.

The dictionary keys are the single source of truth for validation (services, API
schemas via :func:`ajs.schemas.lit`): adding a value here accepts it everywhere.
Labels are plain English meant for non-technical users of the dashboard. The maps
after ``LABELS`` (autonomy, policies, connections, claim-audit reasons, CV sections)
are display texts only and never used for validation.
"""

from __future__ import annotations

LABELS: dict[str, dict[str, str]] = {
    "company_type": {
        "product": "Product company",
        "services": "Services / consultancy",
        "staffing": "Staffing / contracting",
        "agency": "Recruitment agency",
        "corporation": "Corporation",
        "startup": "Startup",
        "research": "Research / R&D",
        "public": "Public sector",
        "nonprofit": "Non-profit",
        "other": "Other",
    },
    "size_bucket": {
        "1-10": "1–10",
        "11-50": "11–50",
        "51-200": "51–200",
        "201-500": "201–500",
        "501-1000": "501–1000",
        "1001-5000": "1001–5000",
        "5001+": "5001+",
    },
    "source": {
        "job_board": "Job board",
        "linkedin": "LinkedIn",
        "company_site": "Company careers page",
        "greenhouse": "Greenhouse",
        "lever": "Lever",
        "ashby": "Ashby",
        "workable": "Workable",
        "smartrecruiters": "SmartRecruiters",
        "recruitee": "Recruitee",
        "personio": "Personio",
        "remote_board": "Remote jobs board",
        "referral": "Referral",
        "recruiter_outreach": "Recruiter reached out",
        "synthetic": "Example data",
        "other": "Other",
    },
    "seniority": {
        "intern": "Intern",
        "junior": "Junior",
        "mid": "Mid",
        "senior": "Senior",
        "lead": "Lead",
        "staff": "Staff",
        "principal": "Principal",
        "manager": "Manager",
        "director": "Director",
        "other": "Other",
    },
    "remote_mode": {
        "remote": "Remote",
        "hybrid": "Hybrid",
        "onsite": "On-site",
    },
    "contract_type": {
        "employment": "Employment contract",
        "fixed_term": "Fixed-term contract",
        "contractor": "Contractor",
        "b2b": "B2B (own business)",
        "freelance": "Freelance",
        "internship": "Internship",
        "other": "Other",
    },
    "salary_period": {
        "hour": "hour",
        "day": "day",
        "month": "month",
        "year": "year",
    },
    "salary_basis": {
        "net": "net",
        "gross": "gross",
    },
    "triage_status": {
        "new": "New",
        "shortlisted": "Shortlisted",
        "applied": "Applied",
        "skipped": "Skipped",
        "archived": "Archived",
    },
    "live_status": {
        "unknown": "Not checked",
        "live": "Still open",
        "expired": "Closed",
        "blocked": "Could not check",
    },
    "status": {
        "draft": "Draft",
        "applied": "Sent",
        "responded": "Got a reply",
        "screening": "Screening",
        "technical": "Technical interview",
        "final": "Final interview",
        "offer": "Offer",
        "accepted": "Accepted",
        "rejected": "Rejected",
        "withdrawn": "Withdrawn",
        "ghosted": "No reply",
    },
    "channel": {
        "email": "E-mail",
        "form": "Online form",
        "job_board": "Job board",
        "linkedin": "LinkedIn",
        "referral": "Referral",
        "recruiter": "Through a recruiter",
        "other": "Other",
    },
    "event_type": {
        "status_change": "Status change",
        "email_in": "E-mail received",
        "email_out": "E-mail sent",
        "call": "Phone call",
        "interview": "Interview",
        "note": "Note",
        "follow_up": "Follow-up",
        "submission_unconfirmed": "Sending not confirmed",
    },
    "actor": {
        "agent": "Claude",
        "user": "You",
        "dashboard": "Dashboard",
        "automation": "Browser automation",
        "system": "System",
    },
    "interview_kind": {
        "screening": "Screening",
        "hr": "HR",
        "technical": "Technical",
        "final": "Final",
        "other": "Other",
    },
    "interview_format": {
        "video": "Video call",
        "phone": "Phone",
        "onsite": "In person",
    },
    "note_kind": {
        "opinion": "Opinions",
        "news": "News",
        "financials": "Finances",
        "tech": "Technology",
        "direction": "Direction",
        "hiring": "Hiring",
        "other": "Other",
    },
    "reliability": {
        "low": "low",
        "medium": "medium",
        "high": "high",
    },
    "flag_kind": {
        "green": "Good sign",
        "red": "Warning sign",
    },
    "tag_kind": {
        "domain": "Domain",
        "industry": "Industry",
        "tech": "Technology",
        "other": "Other",
    },
    "grade": {
        "A": "Strong match",
        "B": "Good match",
        "C": "Possible match",
        "X": "Not a fit",
    },
    "decision_status": {
        "pending": "Waiting for you",
        "answered": "Answered",
        "cancelled": "Cancelled",
    },
    "answered_via": {
        "chat": "In the chat",
        "dashboard": "In the dashboard",
    },
    "rule_kind": {
        "preference": "Preference",
        "policy": "Policy",
        "lesson": "Lesson learned",
    },
    "rule_status": {
        "active": "Active",
        "superseded": "Replaced",
        "retired": "Retired",
    },
    "rule_origin": {
        "user_correction": "Your correction",
        "onboarding": "Onboarding",
        "review": "Review",
        "other": "Other",
    },
    "run_kind": {
        "search_scan": "Search for new offers",
        "mail_check": "Mailbox check",
        "liveness_check": "Check that postings are still open",
        "other": "Other",
    },
    "mail_provider": {
        "gmail": "Gmail",
        "manual": "Entered by hand",
        "other": "Other",
    },
    "mail_kind": {
        "rejection": "Rejection",
        "invitation": "Invitation",
        "acknowledgement": "Confirmation of receipt",
        "question": "Question",
        "offer": "Job offer",
        "security": "Security / account",
        "other": "Other",
    },
    "cv_kind": {
        "base": "Base CV",
        "variant": "Tailored CV",
    },
    "audit_status": {
        "not_run": "Not checked",
        "clean": "No problems",
        "flagged": "Needs attention",
        "accepted_by_user": "Accepted by you",
    },
    "approval_scope": {
        "user_submits": "You send it yourself",
        "automation_submits": "Browser automation sends it",
    },
    "submission_method": {
        "automation": "Browser automation",
        "user": "Sent by you",
        "email": "E-mail",
    },
    "submission_result": {
        "confirmed": "Confirmed",
        "unconfirmed": "Not confirmed",
        "failed": "Failed",
    },
}


# ----------------------------------------------------------------------------------------------
# Plain-language texts for the dashboard that are NOT vocabulary values (never used for validation).

# policies.autonomy: (short name, explanation). Used on Approvals, Settings and Profile.
AUTONOMY_TEXT: dict[str, tuple[str, str]] = {
    "prepare_only": (
        "I send every application myself",
        "The assistant prepares the CV, the letter and the answers. You open the form, attach the files and send it.",
    ),
    "fill_forms": (
        "The assistant may fill in forms, I send them",
        "The assistant may also open the application form in a browser window on this computer and fill it in. "
        "It never clicks the final send button: you check every field and send it yourself.",
    ),
    "submit_with_approval": (
        "The assistant may send applications I approved",
        "The assistant may also send an application for you, but only one you approved on the Approvals page, "
        "exactly as approved, once. Any change to the CV, letter, answers or link needs a new approval. "
        "It stops and asks you at a captcha, a login, a question it cannot answer or a new consent.",
    ),
}

# Profile page, "Your settings": policy key -> label shown to the user.
POLICY_LABELS: dict[str, str] = {
    "autonomy": "Who sends applications",
    "min_grade_to_apply": "Apply only to",
    "max_open_applications_per_company": "Open applications per company",
    "reapply_cooldown_days": "Re-applying for the same role",
    "followup_after_days": "Follow-up reminder",
    "ghosted_after_days": "Treat as “no reply”",
    "cv_max_pages": "CV length",
    "optional_consents": "Optional consent boxes on forms",
}
POLICY_VALUES: dict[str, dict[str, str]] = {
    "min_grade_to_apply": {
        "A": "strong matches only (grade A)",
        "B": "good or strong matches (grade B or better)",
        "C": "possible, good or strong matches (grade C or better)",
    },
    "optional_consents": {
        "ask": "ask me each time",
        "accept": "tick them",
        "decline": "leave them unticked",
    },
}
# Numeric policies: (text with {n}, text when empty or zero).
POLICY_NUMBERS: dict[str, tuple[str, str]] = {
    "max_open_applications_per_company": ("at most {n}", "no limit"),
    "reapply_cooldown_days": ("not sooner than after {n} days", "no waiting time"),
    "followup_after_days": ("remind me after {n} days without a reply", "off"),
    "ghosted_after_days": ("after {n} days without a reply", "never"),
    "cv_max_pages": ("up to {n} pages", "no fixed limit (decided per offer)"),
}

INTEGRATION_LABELS: dict[str, str] = {
    "email": "Recruitment e-mails",
    "browser": "Filling in forms in a browser",
    "web_search": "Searching the web",
}
INTEGRATION_VALUES: dict[str, dict[str, str]] = {
    "email": {
        "none": "not connected: you paste or forward them in the chat",
        "manual": "you paste them into the chat",
        "gmail_mcp": "read from your Gmail (connected in Claude Code)",
    },
    "browser": {"disabled": "off", "enabled": "on (optional browser module)"},
    "web_search": {"enabled": "Claude may search the web", "disabled": "off"},
}

# Claim audit findings (codes from ajs.cv.audit / ajs.cv.claims) in plain words.
# The words or numbers that were found are listed after a colon.
AUDIT_REASONS: dict[str, str] = {
    "unconfirmed_fact": "You have not confirmed this yet",
    "unknown_id": "This is not among your CV facts",
    "unconfirmed_number": "Numbers you have not confirmed yet",
    "unsupported_number": "Numbers that are not in your confirmed CV facts",
    "unconfirmed_technology": "Skills you have not confirmed yet",
    "unsupported_technology": "Skills that are not in your confirmed CV facts",
    "unconfirmed_date": "Dates you have not confirmed yet",
    "unsupported_date": "Dates that do not match your CV facts",
    "unconfirmed_certificate": "Certificates you have not confirmed yet",
    "unsupported_certificate": "Certificates that are not in your CV facts",
    "certificate_claim": "Sounds like a certificate your CV facts do not list",
    "unconfirmed_language": "Languages you have not confirmed yet",
    "unsupported_language": "Languages that are not in your CV facts",
    "language_level_inflated": "A language level higher than the one in your CV",
    "years_claim_unsupported": "More years of experience than your confirmed jobs show",
    "years_unverifiable": "Years of experience that cannot be checked (the job has no dates)",
    "do_not_mention": "Something you asked never to mention",
    "risky_phrase": "Wording that may overstate things",
    "contact_mismatch": "Contact details that differ from your CV",
    "seniority_claim": "Job-title words that are not in your confirmed jobs",
    "role_claim": "Job-title words that are not in your confirmed jobs",
    "org_mismatch": "An employer that belongs to another job",
    "new_term": "Names that your CV facts do not mention",
    "technology_moved": "Taken from another job or project: check it belongs here",
    "term_moved": "Taken from another job or project: check it belongs here",
}

# Master CV sections on the "Your CV" page, in display order: fact kind -> heading.
CV_SECTIONS: dict[str, str] = {
    "summary": "Summary",
    "experience": "Jobs",
    "project": "Projects",
    "education": "Education",
    "certification": "Certificates",
    "skill": "Skills",
    "language": "Languages",
    "link": "Links",
}


def label(kind: str, value: object) -> str:
    if value is None or value == "":
        return "—"
    return LABELS.get(kind, {}).get(str(value), str(value))


def plural(count: object, singular: str, plural_form: str | None = None) -> str:
    """``plural(1, "draft")`` -> "1 draft"; ``plural(0, "consent")`` -> "0 consents"."""
    try:
        n = int(count)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        n = 0
    return f"{n} {singular if n == 1 else (plural_form or singular + 's')}"


def policy_text(key: str, value: object) -> str:
    """A policy value in plain words (Profile page)."""
    if key == "autonomy":
        return AUTONOMY_TEXT.get(str(value), (str(value), ""))[0]
    if key in POLICY_NUMBERS:
        some, none = POLICY_NUMBERS[key]
        return none if value in (None, "", 0) else some.format(n=value)
    if key in POLICY_VALUES:
        return POLICY_VALUES[key].get(str(value), str(value))
    return "not set" if value in (None, "") else str(value)


def integration_text(key: str, value: object) -> str:
    """A connection setting in plain words (Profile page)."""
    return INTEGRATION_VALUES.get(key, {}).get(str(value), "not set" if value in (None, "") else str(value))


def allowed(kind: str) -> tuple[str, ...]:
    return tuple(LABELS[kind].keys())
