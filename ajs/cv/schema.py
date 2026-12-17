"""Master CV model and validation.

The master CV (``$AJS_HOME/profile/master-cv.yaml``) is the single source of
professional facts. Every fact has a stable ``id`` and ``confirmed: bool``:
``true`` only after the candidate has confirmed the fact is true and that they
can talk about it in an interview. Facts extracted by an agent from an old CV
start as ``false``. Variants reference facts by id and may never add new ones.

``do_not_mention`` lists topics the candidate does not want in any document
(a former employer, a project, a health matter); variants and the claim audit
report every mention as an error.

Public API: ``read_master_yaml``, ``build_master``, ``validate_master``,
``load_master``, ``unconfirmed_facts``, ``candidate_summary``.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .issues import ERROR, INFO, WARNING, Issue, has_errors

SCHEMA_VERSION = 1
ID_RE = re.compile(r"^[a-z0-9][a-z0-9_.\-]{0,79}$")
CEFR_LEVELS = ("A1", "A2", "B1", "B2", "C1", "C2")
LANGUAGE_LEVELS = (*CEFR_LEVELS, "native")
SKILL_LEVELS = ("basic", "intermediate", "advanced", "expert")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
PRESENT_WORDS = {"present", "current", "now", "ongoing", "obecnie", "teraz", "heute", "aktuell"}

TOP_LEVEL_KEYS = {
    "schema_version",
    "person",
    "summaries",
    "experience",
    "projects",
    "education",
    "certifications",
    "skills",
    "languages",
    "links",
    "footer_notes",
    "do_not_mention",
}


class MasterCVError(ValueError):
    """The master CV cannot be read or has blocking validation errors."""

    def __init__(self, message: str, issues: list[Issue] | None = None):
        super().__init__(message)
        self.issues = issues or []


# --------------------------------------------------------------------------- dates


@dataclass(frozen=True, order=True)
class PartialDate:
    """A date with year precision or month precision (CVs rarely need days)."""

    year: int
    month: int | None = None

    def month_index(self, *, as_end: bool) -> int:
        """Months since year 0. Year-only dates count from July (start) / to June (end).

        That midpoint convention keeps "2019 - 2020" at roughly one year instead of
        guessing the most generous reading. Use YYYY-MM in the master CV for precision.
        """
        month = self.month if self.month is not None else (6 if as_end else 7)
        return self.year * 12 + (month - 1)

    def iso(self) -> str:
        return f"{self.year:04d}-{self.month:02d}" if self.month else f"{self.year:04d}"

    def display(self) -> str:
        return f"{self.month:02d}/{self.year:04d}" if self.month else f"{self.year:04d}"


PRESENT = "present"


def parse_date(value: Any, *, allow_present: bool = False) -> PartialDate | str | None:
    """Parse YYYY, YYYY-MM, YYYY/MM, MM/YYYY, MM.YYYY, a date object or ``present``.

    Returns ``None`` for empty values and the string ``"present"`` for ongoing
    ranges (only when ``allow_present``). Raises ``ValueError`` otherwise.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, _dt.datetime):
        value = value.date()
    if isinstance(value, _dt.date):
        return PartialDate(value.year, value.month)
    if isinstance(value, bool):
        raise ValueError(f"not a date: {value!r}")
    if isinstance(value, int):
        if 1900 <= value <= 2100:
            return PartialDate(value)
        raise ValueError(f"year out of range: {value}")
    text = str(value).strip()
    if text.lower() in PRESENT_WORDS:
        if allow_present:
            return PRESENT
        raise ValueError(f"'{text}' is only allowed as an end date")
    m = re.fullmatch(r"(\d{4})(?:[-/.](\d{1,2})(?:[-/.]\d{1,2})?)?", text)
    if m:
        year, month = int(m.group(1)), (int(m.group(2)) if m.group(2) else None)
    else:
        m = re.fullmatch(r"(\d{1,2})[/.](\d{4})", text)
        if not m:
            raise ValueError(f"unrecognized date {text!r} (use YYYY-MM or YYYY)")
        month, year = int(m.group(1)), int(m.group(2))
    if not 1900 <= year <= 2100:
        raise ValueError(f"year out of range: {year}")
    if month is not None and not 1 <= month <= 12:
        raise ValueError(f"month out of range: {month}")
    return PartialDate(year, month)


def months_between(start: PartialDate | None, end: PartialDate | str | None, today: _dt.date) -> set[int]:
    """Set of month indexes covered by a range (inclusive). Empty when start is unknown."""
    if not isinstance(start, PartialDate):
        return set()
    if end == PRESENT or end is None:
        end_idx = today.year * 12 + (today.month - 1)
    else:
        end_idx = end.month_index(as_end=True)
    start_idx = start.month_index(as_end=False)
    if end_idx < start_idx and isinstance(end, PartialDate):
        # e.g. "2019" to "2019-03": the midpoint convention inverts the range; use the exact bounds.
        start_idx = start.year * 12 + ((start.month or 1) - 1)
        end_idx = end.year * 12 + ((end.month or 12) - 1)
    if end_idx < start_idx:
        return set()
    return set(range(start_idx, end_idx + 1))


# --------------------------------------------------------------------------- model


@dataclass
class Bullet:
    id: str
    text: str
    skills: list[str] = field(default_factory=list)  # resolved skill ids
    metrics: list[str] = field(default_factory=list)
    confirmed: bool = False
    evidence: str | None = None
    translations: dict[str, dict[str, str]] = field(default_factory=dict)
    parent_id: str | None = None


@dataclass
class Experience:
    id: str
    title: str
    org: str
    location: str = ""
    start: PartialDate | None = None
    end: PartialDate | str | None = None  # PRESENT or None = ongoing
    employment_type: str = ""
    skills: list[str] = field(default_factory=list)
    bullets: list[Bullet] = field(default_factory=list)
    confirmed: bool = False
    evidence: str | None = None
    translations: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass
class Project:
    id: str
    name: str
    note: str = ""
    url: str = ""
    start: PartialDate | None = None
    end: PartialDate | str | None = None
    skills: list[str] = field(default_factory=list)
    bullets: list[Bullet] = field(default_factory=list)
    confirmed: bool = False
    evidence: str | None = None
    translations: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass
class Education:
    id: str
    degree: str
    institution: str
    field_of_study: str = ""
    location: str = ""
    start: PartialDate | None = None
    end: PartialDate | None = None
    details: str = ""
    confirmed: bool = False
    evidence: str | None = None
    translations: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass
class Certification:
    id: str
    name: str
    issuer: str = ""
    date: PartialDate | None = None
    expires: PartialDate | None = None
    url: str = ""
    confirmed: bool = False
    evidence: str | None = None
    translations: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass
class Skill:
    id: str
    name: str
    category: str = ""
    level: str | None = None
    years: float | None = None
    aliases: list[str] = field(default_factory=list)
    confirmed: bool = False
    evidence: str | None = None
    translations: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass
class Language:
    id: str
    name: str
    level: str
    confirmed: bool = False
    evidence: str | None = None
    translations: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass
class Summary:
    id: str
    text: str
    language: str = ""
    confirmed: bool = False
    evidence: str | None = None
    translations: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass
class Link:
    id: str
    label: str
    url: str


@dataclass
class FooterNote:
    id: str
    text: str
    language: str = ""


@dataclass
class Avoid:
    """A ``do_not_mention`` entry: a topic that must not appear in any document."""

    phrase: str
    reason: str = ""
    aliases: list[str] = field(default_factory=list)

    @property
    def phrases(self) -> list[str]:
        return [p for p in (self.phrase, *self.aliases) if p]


@dataclass
class Person:
    name: str = ""
    headline: str = ""
    location: str = ""
    email: str = ""
    phone: str = ""


@dataclass
class Fact:
    """Index entry: any object that can be referenced by id."""

    id: str
    kind: str  # summary|experience|bullet|project|education|certification|skill|language|link|footer_note
    obj: Any
    path: str
    parent_id: str | None = None


@dataclass
class FactRef:
    """A fact listed by ``unconfirmed_facts``."""

    id: str
    kind: str
    label: str
    path: str
    parent_id: str | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if v is not None}


@dataclass
class MasterCV:
    schema_version: int
    person: Person
    summaries: list[Summary]
    experience: list[Experience]
    projects: list[Project]
    education: list[Education]
    certifications: list[Certification]
    skills: list[Skill]
    languages: list[Language]
    links: list[Link]
    footer_notes: list[FooterNote]
    raw: dict
    do_not_mention: list[Avoid] = field(default_factory=list)
    facts: dict[str, Fact] = field(default_factory=dict)
    source_path: Path | None = None

    @property
    def sha256(self) -> str:
        """Hash of the parsed content (comments and formatting do not change it)."""
        canonical = json.dumps(self.raw, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def fact(self, fact_id: str) -> Fact | None:
        return self.facts.get(fact_id)

    def is_confirmed(self, fact_id: str) -> bool:
        """A bullet counts as confirmed only when its parent role/project is confirmed too."""
        fact = self.facts.get(fact_id)
        if fact is None:
            return False
        own = bool(getattr(fact.obj, "confirmed", True))
        if fact.parent_id:
            return own and self.is_confirmed(fact.parent_id)
        return own

    def skill_by_id(self, skill_id: str) -> Skill | None:
        fact = self.facts.get(skill_id)
        return fact.obj if fact and fact.kind == "skill" else None


def localized(obj: Any, field_name: str, language: str | None) -> str:
    """Value of ``field_name`` in ``language`` when the fact provides a translation."""
    value = getattr(obj, field_name, "") or ""
    lang = (language or "").lower().split("-")[0]
    tr = getattr(obj, "translations", None) or {}
    if lang and isinstance(tr.get(lang), dict):
        alt = tr[lang].get(field_name)
        if alt is None and field_name in _YAML_NAMES:  # translations may use the YAML key
            alt = tr[lang].get(_YAML_NAMES[field_name])
        if isinstance(alt, str) and alt.strip():
            return alt.strip()
    return value


_YAML_NAMES = {"field_of_study": "field"}


def fact_label(fact: Fact) -> str:
    o = fact.obj
    if fact.kind == "experience":
        return f"{o.title} @ {o.org}"
    if fact.kind in ("bullet", "summary", "footer_note"):
        return o.text
    if fact.kind == "education":
        return f"{o.degree}, {o.institution}"
    if fact.kind == "language":
        return f"{o.name} {o.level}"
    if fact.kind == "link":
        return o.label
    return getattr(o, "name", fact.id)


# --------------------------------------------------------------------------- reading


def read_master_yaml(path: str | Path) -> dict:
    """Read the YAML file. Raises MasterCVError for unreadable / non-mapping files."""
    p = Path(path).expanduser()
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as exc:
        raise MasterCVError(f"cannot read master CV {p}: {exc}") from exc
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise MasterCVError(f"master CV {p} is not valid YAML: {exc}") from exc
    if data is None:
        data = {}
    if not isinstance(data, dict):
        raise MasterCVError(f"master CV {p} must be a YAML mapping at the top level")
    return data


class _Builder:
    def __init__(self, data: dict):
        self.data = data
        self.issues: list[Issue] = []
        self.facts: dict[str, Fact] = {}
        self.pending_skill_refs: list[tuple[list[str], list[Any], str, str]] = []

    # ---- helpers
    def add(self, severity: str, code: str, message: str, path: str = "", fact_id: str | None = None) -> None:
        self.issues.append(Issue(severity, code, message, path, fact_id))

    def text(self, item: dict, key: str, path: str, *, required: bool = False, fact_id: str | None = None) -> str:
        value = item.get(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            if required:
                self.add(ERROR, "missing_field", f"'{key}' is required", f"{path}.{key}", fact_id)
            return ""
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            self.add(ERROR, "invalid_type", f"'{key}' must be text", f"{path}.{key}", fact_id)
            return ""
        return str(value).strip()

    def section(self, key: str) -> list:
        value = self.data.get(key)
        if value is None:
            return []
        if not isinstance(value, list):
            self.add(ERROR, "invalid_type", f"'{key}' must be a list", key)
            return []
        return value

    def item_id(self, item: Any, path: str) -> str | None:
        if not isinstance(item, dict):
            self.add(ERROR, "invalid_type", "entry must be a mapping", path)
            return None
        raw = item.get("id")
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            self.add(ERROR, "missing_id", "every fact needs a stable 'id'", path)
            return None
        fid = str(raw).strip()
        if not ID_RE.match(fid):
            self.add(ERROR, "invalid_id", f"id '{fid}' must use lowercase letters, digits, '-', '_' or '.'", path, fid)
            return None
        if fid in self.facts:
            self.add(ERROR, "duplicate_id", f"id '{fid}' is already used by {self.facts[fid].path}", path, fid)
            return None
        return fid

    def confirmed(self, item: dict, path: str, fid: str) -> bool:
        if "confirmed" not in item:
            self.add(WARNING, "confirmed_missing", "'confirmed' not set; treated as false", path, fid)
            return False
        value = item["confirmed"]
        if not isinstance(value, bool):
            self.add(ERROR, "invalid_confirmed", "'confirmed' must be true or false", f"{path}.confirmed", fid)
            return False
        return value

    def evidence(self, item: dict, path: str, fid: str) -> str | None:
        value = item.get("evidence")
        if value is None:
            return None
        if not isinstance(value, (str, list)):
            self.add(WARNING, "invalid_type", "'evidence' should be text or a list of text", f"{path}.evidence", fid)
            return None
        return "; ".join(str(v) for v in value) if isinstance(value, list) else value.strip()

    def translations(self, item: dict, path: str, fid: str) -> dict[str, dict[str, str]]:
        value = item.get("translations")
        if value is None:
            return {}
        if not isinstance(value, dict) or not all(isinstance(v, dict) for v in value.values()):
            self.add(ERROR, "invalid_type", "'translations' must map language -> {field: text}", f"{path}.translations", fid)
            return {}
        return {str(k).lower(): {str(f): str(t) for f, t in v.items() if t is not None} for k, v in value.items()}

    def date(self, item: dict, key: str, path: str, fid: str, *, allow_present: bool = False, required: bool = False):
        if key not in item or item.get(key) in (None, ""):
            if required:
                self.add(ERROR, "missing_field", f"'{key}' is required", f"{path}.{key}", fid)
            return None
        try:
            return parse_date(item[key], allow_present=allow_present)
        except ValueError as exc:
            self.add(ERROR, "invalid_date", str(exc), f"{path}.{key}", fid)
            return None

    def check_range(self, start, end, path: str, fid: str) -> None:
        if isinstance(start, PartialDate) and isinstance(end, PartialDate):
            if (end.year, end.month or 12) < (start.year, start.month or 1):
                self.add(ERROR, "invalid_range", "end date is before start date", path, fid)
        today = _dt.date.today()
        if isinstance(start, PartialDate) and (start.year, start.month or 1) > (today.year, today.month):
            self.add(WARNING, "future_date", "start date is in the future", path, fid)

    def unknown_keys(self, item: dict, allowed: set[str], path: str, fid: str | None) -> None:
        for key in item:
            if key not in allowed:
                self.add(WARNING, "unknown_field", f"unknown field '{key}' (typo?)", f"{path}.{key}", fid)

    def str_list(self, item: dict, key: str, path: str, fid: str) -> list[str]:
        value = item.get(key)
        if value is None:
            return []
        if isinstance(value, str):
            return [value.strip()] if value.strip() else []
        if not isinstance(value, list) or not all(isinstance(v, (str, int, float)) for v in value):
            self.add(ERROR, "invalid_type", f"'{key}' must be a list of text", f"{path}.{key}", fid)
            return []
        return [str(v).strip() for v in value if str(v).strip()]

    def register(self, fid: str, kind: str, obj: Any, path: str, parent: str | None = None) -> None:
        self.facts[fid] = Fact(fid, kind, obj, path, parent)

    # ---- sections
    def bullets(self, item: dict, path: str, parent_id: str) -> list[Bullet]:
        raw = item.get("bullets")
        if raw is None:
            return []
        if not isinstance(raw, list):
            self.add(ERROR, "invalid_type", "'bullets' must be a list", f"{path}.bullets", parent_id)
            return []
        out = []
        for n, b in enumerate(raw):
            bpath = f"{path}.bullets[{n}]"
            bid = self.item_id(b, bpath)
            if bid is None:
                continue
            self.unknown_keys(b, {"id", "text", "skills", "metrics", "confirmed", "evidence", "translations"}, bpath, bid)
            bullet = Bullet(
                id=bid,
                text=self.text(b, "text", bpath, required=True, fact_id=bid),
                metrics=self.str_list(b, "metrics", bpath, bid),
                confirmed=self.confirmed(b, bpath, bid),
                evidence=self.evidence(b, bpath, bid),
                translations=self.translations(b, bpath, bid),
                parent_id=parent_id,
            )
            self.pending_skill_refs.append((self.str_list(b, "skills", bpath, bid), bullet.skills, f"{bpath}.skills", bid))
            self.register(bid, "bullet", bullet, bpath, parent_id)
            out.append(bullet)
        return out

    def build(self) -> MasterCV:
        d = self.data
        for key in d:
            if key not in TOP_LEVEL_KEYS:
                self.add(ERROR, "unknown_section", f"unknown top-level key '{key}'", key)
        version = d.get("schema_version")
        if version is None:
            self.add(WARNING, "schema_version_missing", f"schema_version not set; assuming {SCHEMA_VERSION}", "schema_version")
            version = SCHEMA_VERSION
        elif version != SCHEMA_VERSION:
            self.add(ERROR, "schema_version", f"unsupported schema_version {version!r} (expected {SCHEMA_VERSION})", "schema_version")

        # person
        p = d.get("person") or {}
        if not isinstance(p, dict):
            self.add(ERROR, "invalid_type", "'person' must be a mapping", "person")
            p = {}
        self.unknown_keys(p, {"name", "headline", "location", "contacts"}, "person", None)
        contacts = p.get("contacts") or {}
        if not isinstance(contacts, dict):
            self.add(ERROR, "invalid_type", "'person.contacts' must be a mapping (email, phone)", "person.contacts")
            contacts = {}
        self.unknown_keys(contacts, {"email", "phone"}, "person.contacts", None)
        person = Person(
            name=self.text(p, "name", "person", required=True),
            headline=self.text(p, "headline", "person"),
            location=self.text(p, "location", "person"),
            email=self.text(contacts, "email", "person.contacts"),
            phone=self.text(contacts, "phone", "person.contacts"),
        )
        if not person.email:
            self.add(WARNING, "missing_email", "no e-mail address: recruiters and ATS expect one", "person.contacts.email")
        elif not EMAIL_RE.match(person.email):
            self.add(ERROR, "invalid_email", "e-mail address looks malformed", "person.contacts.email")
        if not person.headline:
            self.add(INFO, "missing_headline", "no default headline; each variant must set one", "person.headline")

        # skills first: bullets reference them
        skills: list[Skill] = []
        names_seen: dict[str, str] = {}
        for n, s in enumerate(self.section("skills")):
            path = f"skills[{n}]"
            sid = self.item_id(s, path)
            if sid is None:
                continue
            self.unknown_keys(
                s, {"id", "name", "category", "level", "years", "aliases", "confirmed", "evidence", "translations"}, path, sid
            )
            level = self.text(s, "level", path, fact_id=sid) or None
            if level and level.lower() not in SKILL_LEVELS:
                self.add(WARNING, "skill_level", f"level '{level}' is not one of {', '.join(SKILL_LEVELS)}", f"{path}.level", sid)
            years = s.get("years")
            if years is not None and (isinstance(years, bool) or not isinstance(years, (int, float)) or years < 0):
                self.add(ERROR, "invalid_type", "'years' must be a non-negative number", f"{path}.years", sid)
                years = None
            skill = Skill(
                id=sid,
                name=self.text(s, "name", path, required=True, fact_id=sid),
                category=self.text(s, "category", path, fact_id=sid),
                level=level.lower() if level else None,
                years=float(years) if years is not None else None,
                aliases=self.str_list(s, "aliases", path, sid),
                confirmed=self.confirmed(s, path, sid),
                evidence=self.evidence(s, path, sid),
                translations=self.translations(s, path, sid),
            )
            key = skill.name.lower()
            if key and key in names_seen:
                self.add(WARNING, "duplicate_skill", f"skill name '{skill.name}' also used by '{names_seen[key]}'", path, sid)
            names_seen.setdefault(key, sid)
            if not skill.category:
                self.add(INFO, "skill_category_missing", "no category; it will be listed under 'Other'", path, sid)
            self.register(sid, "skill", skill, path)
            skills.append(skill)

        summaries = []
        for n, s in enumerate(self.section("summaries")):
            path = f"summaries[{n}]"
            fid = self.item_id(s, path)
            if fid is None:
                continue
            self.unknown_keys(s, {"id", "text", "language", "confirmed", "evidence", "translations"}, path, fid)
            obj = Summary(
                id=fid,
                text=self.text(s, "text", path, required=True, fact_id=fid),
                language=self.text(s, "language", path, fact_id=fid).lower(),
                confirmed=self.confirmed(s, path, fid),
                evidence=self.evidence(s, path, fid),
                translations=self.translations(s, path, fid),
            )
            self.register(fid, "summary", obj, path)
            summaries.append(obj)

        experience = []
        exp_keys = {
            "id", "title", "org", "location", "start", "end", "employment_type", "skills", "bullets",
            "confirmed", "evidence", "translations",
        }
        for n, e in enumerate(self.section("experience")):
            path = f"experience[{n}]"
            fid = self.item_id(e, path)
            if fid is None:
                continue
            self.unknown_keys(e, exp_keys, path, fid)
            obj = Experience(
                id=fid,
                title=self.text(e, "title", path, required=True, fact_id=fid),
                org=self.text(e, "org", path, required=True, fact_id=fid),
                location=self.text(e, "location", path, fact_id=fid),
                start=self.date(e, "start", path, fid, required=True),
                end=self.date(e, "end", path, fid, allow_present=True),
                employment_type=self.text(e, "employment_type", path, fact_id=fid),
                confirmed=self.confirmed(e, path, fid),
                evidence=self.evidence(e, path, fid),
                translations=self.translations(e, path, fid),
            )
            if obj.end is None:
                obj.end = PRESENT
            self.check_range(obj.start, obj.end, path, fid)
            self.register(fid, "experience", obj, path)
            self.pending_skill_refs.append((self.str_list(e, "skills", path, fid), obj.skills, f"{path}.skills", fid))
            obj.bullets = self.bullets(e, path, fid)
            if not obj.bullets:
                self.add(INFO, "no_bullets", "role has no bullets", path, fid)
            experience.append(obj)

        projects = []
        prj_keys = {"id", "name", "note", "url", "start", "end", "skills", "bullets", "confirmed", "evidence", "translations"}
        for n, e in enumerate(self.section("projects")):
            path = f"projects[{n}]"
            fid = self.item_id(e, path)
            if fid is None:
                continue
            self.unknown_keys(e, prj_keys, path, fid)
            obj = Project(
                id=fid,
                name=self.text(e, "name", path, required=True, fact_id=fid),
                note=self.text(e, "note", path, fact_id=fid),
                url=self.text(e, "url", path, fact_id=fid),
                start=self.date(e, "start", path, fid),
                end=self.date(e, "end", path, fid, allow_present=True),
                confirmed=self.confirmed(e, path, fid),
                evidence=self.evidence(e, path, fid),
                translations=self.translations(e, path, fid),
            )
            self.check_range(obj.start, obj.end, path, fid)
            self.register(fid, "project", obj, path)
            self.pending_skill_refs.append((self.str_list(e, "skills", path, fid), obj.skills, f"{path}.skills", fid))
            obj.bullets = self.bullets(e, path, fid)
            projects.append(obj)

        education = []
        edu_keys = {
            "id", "degree", "field", "institution", "location", "start", "end", "details",
            "confirmed", "evidence", "translations",
        }
        for n, e in enumerate(self.section("education")):
            path = f"education[{n}]"
            fid = self.item_id(e, path)
            if fid is None:
                continue
            self.unknown_keys(e, edu_keys, path, fid)
            obj = Education(
                id=fid,
                degree=self.text(e, "degree", path, required=True, fact_id=fid),
                institution=self.text(e, "institution", path, required=True, fact_id=fid),
                field_of_study=self.text(e, "field", path, fact_id=fid),
                location=self.text(e, "location", path, fact_id=fid),
                start=self.date(e, "start", path, fid),
                end=self.date(e, "end", path, fid),
                details=self.text(e, "details", path, fact_id=fid),
                confirmed=self.confirmed(e, path, fid),
                evidence=self.evidence(e, path, fid),
                translations=self.translations(e, path, fid),
            )
            self.check_range(obj.start, obj.end, path, fid)
            self.register(fid, "education", obj, path)
            education.append(obj)

        certifications = []
        for n, e in enumerate(self.section("certifications")):
            path = f"certifications[{n}]"
            fid = self.item_id(e, path)
            if fid is None:
                continue
            self.unknown_keys(
                e, {"id", "name", "issuer", "date", "expires", "url", "confirmed", "evidence", "translations"}, path, fid
            )
            obj = Certification(
                id=fid,
                name=self.text(e, "name", path, required=True, fact_id=fid),
                issuer=self.text(e, "issuer", path, fact_id=fid),
                date=self.date(e, "date", path, fid),
                expires=self.date(e, "expires", path, fid),
                url=self.text(e, "url", path, fact_id=fid),
                confirmed=self.confirmed(e, path, fid),
                evidence=self.evidence(e, path, fid),
                translations=self.translations(e, path, fid),
            )
            today = _dt.date.today()
            if isinstance(obj.expires, PartialDate) and (obj.expires.year, obj.expires.month or 12) < (today.year, today.month):
                self.add(WARNING, "certificate_expired", "certificate has expired", path, fid)
            self.register(fid, "certification", obj, path)
            certifications.append(obj)

        languages = []
        for n, e in enumerate(self.section("languages")):
            path = f"languages[{n}]"
            fid = self.item_id(e, path)
            if fid is None:
                continue
            self.unknown_keys(e, {"id", "name", "level", "confirmed", "evidence", "translations"}, path, fid)
            level = self.text(e, "level", path, required=True, fact_id=fid)
            norm = level.lower() if level.lower() == "native" else level.upper()
            if level and norm not in LANGUAGE_LEVELS:
                self.add(ERROR, "language_level", f"level '{level}' must be one of {', '.join(LANGUAGE_LEVELS)}", f"{path}.level", fid)
            obj = Language(
                id=fid,
                name=self.text(e, "name", path, required=True, fact_id=fid),
                level=norm,
                confirmed=self.confirmed(e, path, fid),
                evidence=self.evidence(e, path, fid),
                translations=self.translations(e, path, fid),
            )
            self.register(fid, "language", obj, path)
            languages.append(obj)

        links = []
        for n, e in enumerate(self.section("links")):
            path = f"links[{n}]"
            fid = self.item_id(e, path)
            if fid is None:
                continue
            self.unknown_keys(e, {"id", "label", "url"}, path, fid)
            obj = Link(fid, self.text(e, "label", path, fact_id=fid), self.text(e, "url", path, required=True, fact_id=fid))
            if obj.url and not re.match(r"^(https?://)?[\w.-]+\.[a-z]{2,}(/\S*)?$", obj.url, re.IGNORECASE):
                self.add(WARNING, "invalid_url", "URL looks malformed", f"{path}.url", fid)
            obj.label = obj.label or re.sub(r"^https?://", "", obj.url).rstrip("/")
            self.register(fid, "link", obj, path)
            links.append(obj)

        footer_notes = []
        for n, e in enumerate(self.section("footer_notes")):
            path = f"footer_notes[{n}]"
            fid = self.item_id(e, path)
            if fid is None:
                continue
            self.unknown_keys(e, {"id", "text", "language"}, path, fid)
            obj = FooterNote(fid, self.text(e, "text", path, required=True, fact_id=fid), self.text(e, "language", path).lower())
            self.register(fid, "footer_note", obj, path)
            footer_notes.append(obj)

        do_not_mention = self.avoid_list()

        self.resolve_skill_refs(skills)

        unconfirmed = sum(
            1 for f in self.facts.values() if f.kind not in ("link", "footer_note") and not getattr(f.obj, "confirmed", True)
        )
        if unconfirmed:
            self.add(INFO, "unconfirmed_facts", f"{unconfirmed} fact(s) not confirmed yet; variants cannot use them without confirmation")

        return MasterCV(
            schema_version=int(version) if isinstance(version, int) else SCHEMA_VERSION,
            person=person,
            summaries=summaries,
            experience=experience,
            projects=projects,
            education=education,
            certifications=certifications,
            skills=skills,
            languages=languages,
            links=links,
            footer_notes=footer_notes,
            raw=self.data,
            do_not_mention=do_not_mention,
            facts=self.facts,
        )

    def avoid_list(self) -> list[Avoid]:
        """``do_not_mention``: plain strings or {phrase, reason?, aliases?}."""
        out: list[Avoid] = []
        for n, e in enumerate(self.section("do_not_mention")):
            path = f"do_not_mention[{n}]"
            if isinstance(e, str):
                if e.strip():
                    out.append(Avoid(e.strip()))
                continue
            if not isinstance(e, dict):
                self.add(ERROR, "invalid_type", "entry must be text or {phrase, reason, aliases}", path)
                continue
            self.unknown_keys(e, {"phrase", "reason", "aliases"}, path, None)
            phrase = self.text(e, "phrase", path, required=True)
            if phrase:
                out.append(Avoid(phrase, self.text(e, "reason", path), self.str_list(e, "aliases", path, None)))
        for avoid in out:
            for fact in self.facts.values():
                if fact.kind in ("link", "footer_note"):
                    continue
                if any(_mentions(fact_label(fact), p) for p in avoid.phrases):
                    self.add(
                        INFO,
                        "do_not_mention_in_master",
                        f"'{fact.id}' mentions '{avoid.phrase}' (do_not_mention); variants must leave it out",
                        fact.path,
                        fact.id,
                    )
        return out

    def resolve_skill_refs(self, skills: list[Skill]) -> None:
        by_key: dict[str, str] = {}
        for s in skills:
            by_key.setdefault(s.id, s.id)
            for name in (s.name, *s.aliases):
                by_key.setdefault(name.lower(), s.id)
        for refs, target, path, fid in self.pending_skill_refs:
            for ref in refs:
                sid = by_key.get(ref) or by_key.get(ref.lower())
                if sid is None:
                    self.add(ERROR, "unknown_skill_ref", f"skill '{ref}' is not defined in 'skills' (by id, name or alias)", path, fid)
                elif sid not in target:
                    target.append(sid)


def build_master(data: dict) -> tuple[MasterCV, list[Issue]]:
    """Parse a raw mapping into a MasterCV, collecting every issue on the way."""
    if not isinstance(data, dict):
        raise MasterCVError("master CV must be a mapping")
    b = _Builder(data)
    master = b.build()
    return master, b.issues


def validate_master(data: dict | MasterCV) -> list[Issue]:
    """Validate a raw master CV mapping (or an already loaded MasterCV)."""
    raw = data.raw if isinstance(data, MasterCV) else data
    if not isinstance(raw, dict):
        return [Issue(ERROR, "invalid_type", "master CV must be a mapping")]
    return build_master(raw)[1]


def load_master(path: str | Path, *, strict: bool = True) -> MasterCV:
    """Read and parse the master CV. With ``strict`` any error raises MasterCVError.

    The returned object carries non-blocking issues in ``master.issues``.
    """
    data = read_master_yaml(path)
    master, issues = build_master(data)
    master.source_path = Path(path).expanduser()
    if strict and has_errors(issues):
        errors = [i for i in issues if i.severity == ERROR]
        summary = "; ".join(f"{i.path or '-'}: {i.message}" for i in errors[:5])
        raise MasterCVError(f"master CV has {len(errors)} error(s): {summary}", issues)
    master.issues = issues  # type: ignore[attr-defined]
    return master


def unconfirmed_facts(master: MasterCV) -> list[FactRef]:
    """Facts that are not (effectively) confirmed, in document order."""
    out = []
    for fact in master.facts.values():
        if fact.kind in ("link", "footer_note"):
            continue
        if not master.is_confirmed(fact.id):
            out.append(FactRef(fact.id, fact.kind, fact_label(fact), fact.path, fact.parent_id))
    return out


def _fold(text: str) -> str:
    import unicodedata

    decomposed = unicodedata.normalize("NFKD", text.replace("ł", "l").replace("Ł", "L"))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def _mentions(text: str, phrase: str) -> bool:
    """Whole-word, case- and accent-insensitive match."""
    needle = _fold(phrase).strip()
    return bool(needle) and re.search(r"(?<![\w])" + re.escape(needle) + r"(?![\w])", _fold(text)) is not None


def is_expired(cert: Certification, today: _dt.date | None = None) -> bool:
    """True when the certificate's expiry month (December for a year-only date) has passed."""
    if not isinstance(cert.expires, PartialDate):
        return False
    today = today or _dt.date.today()
    last = cert.expires.year * 12 + ((cert.expires.month or 12) - 1)
    return last < today.year * 12 + (today.month - 1)


def avoided_mentions(text: str, master: MasterCV) -> list[Avoid]:
    """``do_not_mention`` entries that ``text`` mentions."""
    return [a for a in master.do_not_mention if any(_mentions(text, p) for p in a.phrases)]


# ------------------------------------------------------------------ evaluator summary

_SUMMARY_LIMIT = 6000


def _years_text(months: int) -> str:
    years = months / 12  # rounded down: an evaluator should never see more than the facts give
    return str(int(years)) if years >= 2 else f"{int(years * 10) / 10:.1f}".rstrip("0").rstrip(".")


def candidate_summary(master_data: dict | MasterCV, *, today: _dt.date | None = None, limit: int = _SUMMARY_LIMIT) -> str:
    """Compact plain-text summary of the confirmed facts, for offer evaluators.

    No name or contact details, no links, no evidence notes; unconfirmed facts and
    ``do_not_mention`` topics are left out. Works on a raw mapping (as read from
    YAML) even when the master CV has validation errors.
    """
    if isinstance(master_data, MasterCV):
        master = master_data
    elif isinstance(master_data, dict):
        try:
            master = build_master(master_data)[0]
        except MasterCVError:
            return ""
    else:
        return ""
    today = today or _dt.date.today()
    ok = master.is_confirmed

    def clean(text: str) -> str:
        return "" if avoided_mentions(text, master) else " ".join(text.split())

    def dates(start: Any, end: Any) -> str:
        a = start.display() if isinstance(start, PartialDate) else ""
        b = "present" if end in (None, PRESENT) else (end.display() if isinstance(end, PartialDate) else "")
        return f"{a} - {b}" if a else ""

    lines: list[str] = []
    if master.person.headline and clean(master.person.headline):
        lines.append(f"Headline: {clean(master.person.headline)}")
    summary = next((s for s in master.summaries if ok(s.id) and s.language in ("", "en") and clean(s.text)), None)
    summary = summary or next((s for s in master.summaries if ok(s.id) and clean(s.text)), None)
    if summary:
        lines.append(f"Summary: {clean(summary.text)}")

    months: set[int] = set()
    roles: list[str] = []
    for e in master.experience:
        if not ok(e.id):
            continue
        months |= months_between(e.start, e.end, today)  # hidden topics still count as experience
        if not clean(f"{e.title} {e.org}"):
            continue
        head = f"- {e.title}, {e.org}"
        span = dates(e.start, e.end)
        if span:
            head += f" ({span})"
        bullets = [clean(b.text) for b in e.bullets if ok(b.id) and clean(b.text)]
        roles.append(head + (": " + " | ".join(bullets) if bullets else ""))
    if roles:
        total = f" (about {_years_text(len(months))} years in confirmed roles)" if months else ""
        lines.append(f"Experience{total}:")
        lines += roles

    projects = []
    for pr in master.projects:
        if not ok(pr.id) or not clean(pr.name):
            continue
        bullets = [clean(b.text) for b in pr.bullets if ok(b.id) and clean(b.text)]
        note = f" [{pr.note}]" if pr.note else ""
        projects.append(f"- {pr.name}{note}" + (": " + " | ".join(bullets) if bullets else ""))
    if projects:
        lines.append("Projects:")
        lines += projects

    education = [
        f"{e.degree}{', ' + e.field_of_study if e.field_of_study else ''}, {e.institution}"
        + (f" ({e.end.year})" if isinstance(e.end, PartialDate) else "")
        for e in master.education
        if ok(e.id) and clean(f"{e.degree} {e.institution}")
    ]
    if education:
        lines.append("Education: " + "; ".join(education))

    certs = []
    for c in master.certifications:
        if not ok(c.id) or not clean(c.name):
            continue
        text = c.name + (f" ({c.issuer})" if c.issuer else "")
        if isinstance(c.date, PartialDate):
            text += f", {c.date.year}"
        if isinstance(c.expires, PartialDate):
            text += f", {'EXPIRED' if is_expired(c, today) else 'valid until'} {c.expires.display()}"
        certs.append(text)
    if certs:
        lines.append("Certifications: " + "; ".join(certs))

    skills = []
    for sk in master.skills:
        if not ok(sk.id) or not clean(sk.name):
            continue
        extra = [x for x in (sk.level, f"{sk.years:g} years" if sk.years else "") if x]
        skills.append(sk.name + (f" ({', '.join(extra)})" if extra else ""))
    if skills:
        lines.append("Skills: " + ", ".join(skills))
    langs = [f"{lg.name} {lg.level}" for lg in master.languages if ok(lg.id)]
    if langs:
        lines.append("Languages: " + ", ".join(langs))
    hidden = len(unconfirmed_facts(master))
    if hidden:
        lines.append(f"Not shown: {hidden} fact(s) the candidate has not confirmed yet.")
    text = "\n".join(lines)
    if len(text) > limit:
        text = text[: limit - 1].rsplit("\n", 1)[0] + "\n(truncated)"
    return text


def file_sha256(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()
