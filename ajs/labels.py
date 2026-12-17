"""Allowed values of vocabulary fields and their human-readable labels.

The dictionary keys are the single source of truth for validation (services, API
schemas via :func:`ajs.schemas.lit`): adding a value here accepts it everywhere.
Labels are plain English meant for non-technical users of the dashboard.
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


def label(kind: str, value: object) -> str:
    if value is None or value == "":
        return "—"
    return LABELS.get(kind, {}).get(str(value), str(value))


def allowed(kind: str) -> tuple[str, ...]:
    return tuple(LABELS[kind].keys())
