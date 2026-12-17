"""Data model (SQLModel / SQLite).

Vocabulary fields are plain strings in the database; the allowed values live in
:mod:`ajs.labels` and are enforced by the services layer (and API schemas).
All datetimes are timezone-aware and stored in UTC (see :mod:`ajs.timeutil`).

The migrations in ``migrations/versions/`` (baseline 0001 plus later revisions) must
produce exactly this schema; a test compares the migrated schema with this metadata.
"""

from datetime import datetime
from typing import Any, Optional

from sqlalchemy import JSON, Column
from sqlmodel import Field, Relationship, SQLModel

from .timeutil import now_utc


# --------------------------------------------------------------------------- tags


class CompanyTag(SQLModel, table=True):
    __tablename__ = "company_tags"

    company_id: int = Field(foreign_key="companies.id", primary_key=True, ondelete="CASCADE")
    tag_id: int = Field(foreign_key="tags.id", primary_key=True, ondelete="CASCADE")


class OfferTag(SQLModel, table=True):
    __tablename__ = "offer_tags"

    offer_id: int = Field(foreign_key="offers.id", primary_key=True, ondelete="CASCADE")
    tag_id: int = Field(foreign_key="tags.id", primary_key=True, ondelete="CASCADE")


class Tag(SQLModel, table=True):
    __tablename__ = "tags"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True)
    kind: str = "other"

    companies: list["Company"] = Relationship(back_populates="tags", link_model=CompanyTag)
    offers: list["Offer"] = Relationship(back_populates="tags", link_model=OfferTag)


# ---------------------------------------------------------------------- companies


class Company(SQLModel, table=True):
    __tablename__ = "companies"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True)
    website: Optional[str] = None
    careers_url: Optional[str] = None
    linkedin_url: Optional[str] = None
    hq_country: Optional[str] = None
    hq_city: Optional[str] = None
    timezone: Optional[str] = None  # IANA name, e.g. "Europe/Berlin"
    size_bucket: Optional[str] = None
    employees_estimate: Optional[int] = None
    company_type: Optional[str] = None
    industry: Optional[str] = None
    tech_stack: Optional[str] = None
    financials: Optional[str] = None
    development_direction: Optional[str] = None
    reputation_summary: Optional[str] = None
    remote_policy: Optional[str] = None
    notes: Optional[str] = None
    # Corporate group: the per-company application limit counts the whole group when set.
    group_name: Optional[str] = Field(default=None, index=True)
    # The user's stop: while set, no new application, plan item or package for this company.
    # Changed only through ``ajs companies stop|resume`` (services.companies), never by --set.
    stop_reason: Optional[str] = None
    stopped_at: Optional[datetime] = None
    # Careers page catalogue (latest check; history in careers_snapshots).
    region: Optional[str] = None  # administrative region, free text
    locations: Optional[str] = None  # office cities, "; "-separated
    careers_system: Optional[str] = None  # e.g. "greenhouse", "lever", "own site", "none"
    careers_checked_at: Optional[datetime] = None
    open_total: Optional[int] = None  # open postings at the last check
    open_fit: Optional[int] = None  # of which matching the candidate's profile
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)

    tags: list[Tag] = Relationship(back_populates="companies", link_model=CompanyTag)


class CareersSnapshot(SQLModel, table=True):
    """One check of a company's careers page: how many postings are open and how many fit."""

    __tablename__ = "careers_snapshots"

    id: Optional[int] = Field(default=None, primary_key=True)
    company_id: int = Field(foreign_key="companies.id", index=True, ondelete="CASCADE")
    taken_at: datetime = Field(default_factory=now_utc, index=True)
    open_total: Optional[int] = None
    open_fit: Optional[int] = None
    method: str = "manual"  # api:<system> | html | browser | manual
    url: Optional[str] = None
    ok: bool = True  # False = could not count (blocked, page changed)
    note: Optional[str] = None
    fit_titles: Optional[list[str]] = Field(default=None, sa_column=Column(JSON))


# ------------------------------------------------------------------------- offers


class Offer(SQLModel, table=True):
    __tablename__ = "offers"

    id: Optional[int] = Field(default=None, primary_key=True)
    # End client (None = confidential) and intermediary (agency / staffing company).
    company_id: Optional[int] = Field(default=None, foreign_key="companies.id", index=True, ondelete="SET NULL")
    agency_id: Optional[int] = Field(default=None, foreign_key="companies.id", index=True, ondelete="SET NULL")
    # Manually linked repost of another offer (kept for history; dedup on add never inserts a copy).
    duplicate_of_id: Optional[int] = Field(default=None, foreign_key="offers.id", ondelete="SET NULL")
    title: str = Field(index=True)
    url: Optional[str] = Field(default=None, index=True)  # normalized (no tracking parameters)
    source: str = "other"
    category: Optional[str] = None  # free text, e.g. "backend", "data", "nursing"
    seniority: Optional[str] = None
    description: Optional[str] = None
    responsibilities: Optional[str] = None
    requirements: Optional[str] = None
    tech_stack: Optional[str] = None
    location: Optional[str] = None
    country: Optional[str] = None
    language: Optional[str] = None  # language of the posting, e.g. "en"
    remote_mode: Optional[str] = None
    timezone: Optional[str] = None
    work_hours_note: Optional[str] = None
    contract_type: Optional[str] = None
    salary_min: Optional[float] = None
    salary_max: Optional[float] = None
    salary_currency: Optional[str] = None
    salary_period: Optional[str] = None  # as published; missing = not stated (never assumed)
    salary_basis: Optional[str] = None
    # Derived: period and currency conversion only (no taxes), in profile.compensation.currency.
    salary_monthly_min: Optional[float] = None
    salary_monthly_max: Optional[float] = None
    salary_monthly_currency: Optional[str] = None
    # Derived: the period the monthly values assume when the posting states none, inferred from the
    # size of the amounts only when unambiguous (hour, month or year). NULL = stated or unknown.
    salary_period_inferred: Optional[str] = None
    triage_status: str = "new"
    posted_at: Optional[datetime] = None
    deadline_at: Optional[datetime] = None
    found_at: datetime = Field(default_factory=now_utc)
    external_id: Optional[str] = None  # id in the source system (ATS job id)
    fingerprint: Optional[str] = Field(default=None, index=True)  # normalized company|title|location
    content_hash: Optional[str] = None  # sha256 of the posting text, to notice edits
    live_status: str = "unknown"
    last_checked_at: Optional[datetime] = None
    notes: Optional[str] = None
    # The user's reason for planning this offer despite its evaluation (grade, blockers). Null = none.
    user_exception: Optional[str] = None
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)

    tags: list[Tag] = Relationship(back_populates="offers", link_model=OfferTag)


class ResearchNote(SQLModel, table=True):
    __tablename__ = "research_notes"

    id: Optional[int] = Field(default=None, primary_key=True)
    company_id: Optional[int] = Field(default=None, foreign_key="companies.id", index=True, ondelete="CASCADE")
    offer_id: Optional[int] = Field(default=None, foreign_key="offers.id", index=True, ondelete="CASCADE")
    kind: str = "other"
    title: Optional[str] = None
    content: str
    source_url: Optional[str] = None
    source_name: Optional[str] = None
    published_at: Optional[datetime] = None  # publication date of the source, when shown
    reliability: str = "medium"
    collected_at: datetime = Field(default_factory=now_utc)
    created_at: datetime = Field(default_factory=now_utc)


class Flag(SQLModel, table=True):
    __tablename__ = "flags"

    id: Optional[int] = Field(default=None, primary_key=True)
    kind: str  # green / red
    text: str
    source: Optional[str] = None
    offer_id: Optional[int] = Field(default=None, foreign_key="offers.id", index=True, ondelete="CASCADE")
    company_id: Optional[int] = Field(default=None, foreign_key="companies.id", index=True, ondelete="CASCADE")
    created_at: datetime = Field(default_factory=now_utc)


class Recruiter(SQLModel, table=True):
    __tablename__ = "recruiters"

    id: Optional[int] = Field(default=None, primary_key=True)
    name: str = Field(index=True)
    role: Optional[str] = None
    company_id: Optional[int] = Field(default=None, foreign_key="companies.id", index=True, ondelete="SET NULL")
    email: Optional[str] = None
    phone: Optional[str] = None
    linkedin_url: Optional[str] = None
    notes: Optional[str] = None  # professional information only
    style: Optional[str] = None
    first_contact_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class Evaluation(SQLModel, table=True):
    """Fit evaluation of an offer. The latest row per offer is the current evaluation."""

    __tablename__ = "evaluations"

    id: Optional[int] = Field(default=None, primary_key=True)
    offer_id: int = Field(foreign_key="offers.id", index=True, ondelete="CASCADE")
    grade: str  # A | B | C | X
    score: Optional[int] = None  # 0-100
    reasons: Optional[str] = None
    strengths: Optional[str] = None
    gaps: Optional[str] = None
    hard_blockers: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    cv_track: Optional[str] = None
    evaluator: Optional[str] = None
    rubric_version: Optional[str] = None
    # sha256 of the profile exclusions the evaluator worked with (NULL = not recorded). When it
    # differs from the current exclusions, `ajs plan build` lists the offer as needing re-evaluation.
    exclusions_sha256: Optional[str] = None
    created_at: datetime = Field(default_factory=now_utc)


# ------------------------------------------------------------------- CV versions


class CvVersion(SQLModel, table=True):
    __tablename__ = "cv_versions"

    id: Optional[int] = Field(default=None, primary_key=True)
    label: str
    kind: str = "variant"  # base | variant
    language: Optional[str] = None
    offer_id: Optional[int] = Field(default=None, foreign_key="offers.id", index=True, ondelete="SET NULL")
    spec_json: Optional[dict[str, Any]] = Field(default=None, sa_column=Column(JSON))
    master_sha256: Optional[str] = None
    pdf_path: Optional[str] = None
    html_path: Optional[str] = None
    text_path: Optional[str] = None
    sha256: Optional[str] = None
    page_count: Optional[int] = None
    ats_ok: Optional[bool] = None
    audit_status: str = "not_run"
    audit_json: Optional[dict[str, Any]] = Field(default=None, sa_column=Column(JSON))
    locked_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=now_utc)


# ------------------------------------------------------------------- applications


class Application(SQLModel, table=True):
    __tablename__ = "applications"

    id: Optional[int] = Field(default=None, primary_key=True)
    offer_id: int = Field(foreign_key="offers.id", index=True, ondelete="CASCADE")
    status: str = "draft"
    applied_at: Optional[datetime] = None
    channel: Optional[str] = None
    cv_version_id: Optional[int] = Field(default=None, foreign_key="cv_versions.id", ondelete="SET NULL")
    expected_salary_text: Optional[str] = None
    mail_thread_id: Optional[str] = None
    next_action: Optional[str] = None
    next_action_at: Optional[datetime] = None
    notes: Optional[str] = None
    # Text to paste into the application form; every "## Title" section is a separate field.
    cover_text: Optional[str] = None
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class ApplicationEvent(SQLModel, table=True):
    """Application history. Every status change leaves an entry here."""

    __tablename__ = "application_events"

    id: Optional[int] = Field(default=None, primary_key=True)
    application_id: int = Field(foreign_key="applications.id", index=True, ondelete="CASCADE")
    at: datetime = Field(default_factory=now_utc, index=True)
    type: str = "note"
    from_status: Optional[str] = None
    to_status: Optional[str] = None
    summary: Optional[str] = None
    recruiter_id: Optional[int] = Field(default=None, foreign_key="recruiters.id", ondelete="SET NULL")
    message_id: Optional[str] = None
    calendar_event_id: Optional[str] = None
    actor: str = "system"  # agent | user | dashboard | automation | system
    created_at: datetime = Field(default_factory=now_utc)


class Interview(SQLModel, table=True):
    __tablename__ = "interviews"

    id: Optional[int] = Field(default=None, primary_key=True)
    application_id: int = Field(foreign_key="applications.id", index=True, ondelete="CASCADE")
    scheduled_at: datetime = Field(index=True)
    # Never guessed: unknown stays NULL until the invitation says otherwise.
    duration_min: Optional[int] = None
    kind: str = "other"
    format: Optional[str] = None
    interviewers: Optional[str] = None
    recruiter_id: Optional[int] = Field(default=None, foreign_key="recruiters.id", ondelete="SET NULL")
    meeting_link: Optional[str] = None
    calendar_event_id: Optional[str] = None
    impressions: Optional[str] = None
    outcome: Optional[str] = None
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class MailMessage(SQLModel, table=True):
    """A recruitment e-mail that was read and classified (idempotent by message_id)."""

    __tablename__ = "mail_messages"

    id: Optional[int] = Field(default=None, primary_key=True)
    provider: str = "manual"
    thread_id: Optional[str] = Field(default=None, index=True)
    message_id: str = Field(unique=True)
    received_at: Optional[datetime] = None
    sender: Optional[str] = None
    subject: Optional[str] = None
    kind: str = "other"
    application_id: Optional[int] = Field(default=None, foreign_key="applications.id", index=True, ondelete="SET NULL")
    summary: Optional[str] = None
    recorded_at: datetime = Field(default_factory=now_utc)


# ------------------------------------------------- packages, approvals, submissions


class ApplicationPackage(SQLModel, table=True):
    """Exactly what would be sent: CV, letter, answers and target URL, sealed by package_hash."""

    __tablename__ = "application_packages"

    id: Optional[int] = Field(default=None, primary_key=True)
    application_id: int = Field(foreign_key="applications.id", index=True, ondelete="CASCADE")
    cv_version_id: Optional[int] = Field(default=None, foreign_key="cv_versions.id", ondelete="SET NULL")
    cv_sha256: Optional[str] = None
    letter_path: Optional[str] = None
    letter_sha256: Optional[str] = None
    answers: Optional[dict[str, Any]] = Field(default=None, sa_column=Column(JSON))
    answers_sha256: Optional[str] = None
    target_url: Optional[str] = None
    package_hash: str = Field(index=True)
    created_at: datetime = Field(default_factory=now_utc)
    superseded_at: Optional[datetime] = None


class Approval(SQLModel, table=True):
    """Created only by the dashboard approval route (see docs/approval-gate.md)."""

    __tablename__ = "approvals"

    id: Optional[int] = Field(default=None, primary_key=True)
    package_id: int = Field(foreign_key="application_packages.id", index=True, ondelete="CASCADE")
    package_hash: str
    scope: str  # user_submits | automation_submits
    approved_at: datetime = Field(default_factory=now_utc)
    approved_via: str  # no default: only the dashboard handler sets it, so a row built elsewhere fails or names its origin
    consumed_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    note: Optional[str] = None


class Submission(SQLModel, table=True):
    __tablename__ = "submissions"

    id: Optional[int] = Field(default=None, primary_key=True)
    application_id: int = Field(foreign_key="applications.id", index=True, ondelete="CASCADE")
    package_id: Optional[int] = Field(default=None, foreign_key="application_packages.id", ondelete="SET NULL")
    approval_id: Optional[int] = Field(default=None, foreign_key="approvals.id", ondelete="SET NULL")
    method: str  # automation | user | email
    started_at: datetime = Field(default_factory=now_utc)
    finished_at: Optional[datetime] = None
    result: Optional[str] = None  # confirmed | unconfirmed | failed
    evidence_dir: Optional[str] = None
    detail: Optional[str] = None


# ------------------------------------------------- decisions, rules, session notes


class Decision(SQLModel, table=True):
    """A question for the user; the answer is recorded with where it was given."""

    __tablename__ = "decisions"

    id: Optional[int] = Field(default=None, primary_key=True)
    question: str
    context: Optional[str] = None
    options: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    recommendation: Optional[str] = None
    rationale: Optional[str] = None
    status: str = Field(default="pending", index=True)
    answer: Optional[str] = None
    entity_type: Optional[str] = None  # e.g. "offer", "application", "plan", "package"
    entity_id: Optional[int] = None
    created_at: datetime = Field(default_factory=now_utc)
    answered_at: Optional[datetime] = None
    answered_via: Optional[str] = None  # chat | dashboard


class LocalRule(SQLModel, table=True):
    """A local preference, policy or lesson. Never deleted: superseded or retired with history."""

    __tablename__ = "local_rules"

    id: Optional[int] = Field(default=None, primary_key=True)
    kind: str  # preference | policy | lesson
    text: str
    reason: Optional[str] = None
    status: str = Field(default="active", index=True)
    supersedes_id: Optional[int] = Field(default=None, foreign_key="local_rules.id", ondelete="SET NULL")
    origin: str = "other"
    review_at: Optional[datetime] = None  # rules valid "until ..." are reviewed when due
    created_at: datetime = Field(default_factory=now_utc)
    updated_at: datetime = Field(default_factory=now_utc)


class SessionNote(SQLModel, table=True):
    __tablename__ = "session_notes"

    id: Optional[int] = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=now_utc, index=True)
    summary: str
    next_steps: Optional[str] = None
    open_items: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))


class RunLog(SQLModel, table=True):
    """Routine checks (search scans, mailbox checks, liveness checks), also when nothing new was found."""

    __tablename__ = "run_log"

    id: Optional[int] = Field(default=None, primary_key=True)
    kind: str = Field(index=True)  # search_scan / mail_check / liveness_check / other
    source: Optional[str] = None
    started_at: datetime = Field(default_factory=now_utc)
    finished_at: datetime = Field(default_factory=now_utc, index=True)
    items_seen: Optional[int] = None
    items_new: Optional[int] = None
    note: Optional[str] = None
