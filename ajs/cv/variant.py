"""CV variants: a per-offer selection of master facts, optionally rephrased.

A variant spec (YAML or JSON) never contains new facts. It picks fact ids from
the master CV, orders them, and may rephrase bullet text. Rephrasing may not
add technologies, numbers, dates, titles, employers, certificates or higher
language levels; titles, employers and dates must match the master CV.

Spec format (all keys except ``language`` are optional)::

    schema_version: 1
    label: acme-backend            # free text, used in file names / lists
    offer_id: 42                   # offer this variant targets
    language: en                   # language of the offer (headings, dates)
    paper: a4                      # a4 | letter
    page_budget: 2                 # advisory only: reported by the ATS check, never forced
    template: classic
    headline: Backend Engineer     # default: person.headline
    summary: {id: sum-backend}     # or {id: ..., text: rephrased} or plain text
    sections: [summary, skills, experience, projects, education, certifications, languages]
    contacts: [location, phone, email]
    links: [link-github]
    experience:                    # omitted -> all confirmed roles with their confirmed bullets
      - id: exp-acme
        bullets:
          - b-acme-api
          - {id: b-acme-tests, text: "Rephrased text, same facts."}
    projects: [...]                # same shape as experience
    education: [edu-msc]           # ids, or {id, ...fields that must match the master}
    certifications: []             # [] hides the section
    languages: [lang-en, lang-pl]
    skills: [sk-python, sk-docker] # or [{label: Backend, items: [sk-python]}]
    show_skill_levels: false
    footer_note: note-consent
    headings: {experience: Work history}
    allow_unconfirmed: false       # true: unconfirmed facts become "needs_confirmation"
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import yaml

from . import i18n
from .claims import ClaimChecker, ClaimContext, Scope, fold
from .issues import ERROR, INFO, NEEDS_CONFIRMATION, WARNING, Issue, dedupe, has_errors
from .lexicon import CEFR_RANK
from .schema import (
    PRESENT,
    SKILL_LEVELS,
    MasterCV,
    PartialDate,
    avoided_mentions,
    fact_label,
    is_expired,
    localized,
    parse_date,
)

SPEC_KEYS = {
    "schema_version", "label", "offer_id", "language", "paper", "page_budget", "template", "headline", "summary",
    "sections", "contacts", "links", "experience", "projects", "education", "certifications", "languages", "skills",
    "show_skill_levels", "footer_note", "headings", "allow_unconfirmed", "notes",
}
DEFAULT_SECTIONS = ("summary", "skills", "experience", "projects", "education", "certifications", "languages")
CONTACT_KINDS = ("location", "phone", "email")
PAPERS = ("a4", "letter")
LANG_RE = re.compile(r"^[a-z]{2}(?:-[A-Za-z]{2})?$")


class VariantError(ValueError):
    def __init__(self, message: str, issues: list[Issue]):
        super().__init__(message)
        self.issues = issues


@dataclass
class ResolvedEntry:
    id: str
    title: str
    org: str = ""
    location: str = ""
    dates: str = ""
    url: str = ""
    details: str = ""
    bullets: list[str] = field(default_factory=list)
    bullet_ids: list[str] = field(default_factory=list)


@dataclass
class SkillGroup:
    label: str
    items: list[str]


@dataclass
class ResolvedCV:
    """Everything a renderer needs; contains only master facts (possibly rephrased)."""

    language: str
    name: str
    headline: str = ""
    label: str = ""
    offer_id: Any = None
    paper: str = "a4"
    page_budget: int | None = None
    template: str = "classic"
    contacts: list[tuple[str, str]] = field(default_factory=list)  # (kind, value)
    links: list[tuple[str, str]] = field(default_factory=list)  # (label, url)
    summary: str = ""
    sections: list[str] = field(default_factory=list)
    headings: dict[str, str] = field(default_factory=dict)
    skills: list[SkillGroup] = field(default_factory=list)
    experience: list[ResolvedEntry] = field(default_factory=list)
    projects: list[ResolvedEntry] = field(default_factory=list)
    education: list[ResolvedEntry] = field(default_factory=list)
    certifications: list[ResolvedEntry] = field(default_factory=list)
    languages: list[tuple[str, str]] = field(default_factory=list)  # (name, level label)
    footer_note: str = ""
    fact_ids: list[str] = field(default_factory=list)
    key_facts: list[str] = field(default_factory=list)
    spec: dict = field(default_factory=dict)
    master_sha256: str = ""
    issues: list[Issue] = field(default_factory=list)

    @property
    def email(self) -> str:
        return next((v for k, v in self.contacts if k == "email"), "")

    @property
    def phone(self) -> str:
        return next((v for k, v in self.contacts if k == "phone"), "")

    def to_dict(self) -> dict:
        d = asdict(self)
        d["issues"] = [i.to_dict() for i in self.issues]
        return d


# --------------------------------------------------------------------------- loading


def load_variant(source: str | Path | dict) -> dict:
    """Load a spec from a dict, a file path, or YAML/JSON text."""
    if isinstance(source, dict):
        return source
    text = None
    if isinstance(source, Path) or (isinstance(source, str) and "\n" not in source and len(source) < 4096 and Path(source).expanduser().is_file()):
        text = Path(source).expanduser().read_text(encoding="utf-8")
    else:
        text = str(source)
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise VariantError(f"variant spec is not valid YAML/JSON: {exc}", []) from exc
    if not isinstance(data, dict):
        raise VariantError("variant spec must be a mapping", [])
    return data


def spec_json(spec: dict) -> str:
    """Canonical JSON for storage (cv_versions.spec_json)."""
    return json.dumps(spec, sort_keys=True, ensure_ascii=False, default=str, indent=2)


# --------------------------------------------------------------------------- processing


def _dates_text(start, end, language: str, *, ongoing_if_missing: bool = False) -> str:
    s = start.display() if isinstance(start, PartialDate) else ""
    if end == PRESENT or (end is None and ongoing_if_missing and s):
        e = i18n.label(language, "present")
    else:
        e = end.display() if isinstance(end, PartialDate) else ""
    if s and e and s != e:
        return f"{s} – {e}"
    return s or e


class _Processor:
    def __init__(self, spec: dict, master: MasterCV, today: _dt.date | None):
        self.spec = spec
        self.master = master
        self.issues: list[Issue] = []
        self.allow_unconfirmed = bool(spec.get("allow_unconfirmed", False))
        self.ctx = ClaimContext(master, today)
        self.checker = ClaimChecker(self.ctx, allow_unconfirmed=self.allow_unconfirmed)
        self.used: list[str] = []
        self.language = "en"

    def add(self, sev: str, code: str, msg: str, path: str = "", fact_id: str | None = None) -> None:
        self.issues.append(Issue(sev, code, msg, path, fact_id))

    def use(self, fid: str, path: str) -> None:
        if fid in self.used:
            self.add(ERROR, "duplicate_fact", f"'{fid}' is selected more than once", path, fid)
            return
        self.used.append(fid)
        if not self.master.is_confirmed(fid):
            fact = self.master.fact(fid)
            parent_note = ""
            if fact and fact.parent_id and not self.master.is_confirmed(fact.parent_id):
                parent_note = f" (its parent '{fact.parent_id}' is unconfirmed)"
            if self.allow_unconfirmed:
                self.add(NEEDS_CONFIRMATION, "unconfirmed_fact", f"'{fid}' is not confirmed{parent_note}; ask the user before sending", path, fid)
            else:
                self.add(ERROR, "unconfirmed_fact", f"'{fid}' is not confirmed{parent_note}; confirm it in the master CV or set allow_unconfirmed", path, fid)

    def avoided(self, fid: str, path: str) -> bool:
        """Default selections skip facts that mention a do_not_mention topic."""
        fact = self.master.fact(fid)
        hits = avoided_mentions(fact_label(fact), self.master) if fact else []
        if hits:
            self.add(INFO, "skipped_do_not_mention", f"'{fid}' left out by default: mentions '{hits[0].phrase}' (do_not_mention)", path, fid)
        return bool(hits)

    def lookup(self, fid: Any, kind: str, path: str):
        if not isinstance(fid, str) or not fid:
            self.add(ERROR, "invalid_type", "expected a fact id", path)
            return None
        fact = self.master.fact(fid)
        if fact is None:
            self.add(ERROR, "unknown_id", f"'{fid}' does not exist in the master CV", path, fid)
            return None
        if fact.kind != kind:
            self.add(ERROR, "wrong_kind", f"'{fid}' is a {fact.kind}, expected a {kind}", path, fid)
            return None
        return fact

    def items(self, key: str) -> list[tuple[str, dict, str]] | None:
        """None when the key is absent (use defaults); [] when explicitly empty."""
        if key not in self.spec or self.spec[key] is None:
            return None
        raw = self.spec[key]
        if not isinstance(raw, list):
            self.add(ERROR, "invalid_type", f"'{key}' must be a list", key)
            return []
        out = []
        for n, item in enumerate(raw):
            path = f"{key}[{n}]"
            if isinstance(item, str):
                out.append((item, {"id": item}, path))
            elif isinstance(item, dict) and isinstance(item.get("id"), str):
                out.append((item["id"], item, path))
            else:
                self.add(ERROR, "invalid_type", "expected a fact id or a mapping with 'id'", path)
        return out

    def strict_keys(self, item: dict, allowed: set[str], path: str, fid: str) -> None:
        for k in item:
            if k not in allowed:
                self.add(ERROR, "unknown_field", f"'{k}' cannot be set in a variant (only facts from the master CV)", f"{path}.{k}", fid)

    def same_text(self, item: dict, key: str, obj: Any, attr: str, path: str, fid: str) -> None:
        if key not in item:
            return
        value = item[key]
        allowed = {fold(str(getattr(obj, attr, "") or ""))}
        for tr in (getattr(obj, "translations", None) or {}).values():
            if tr.get(attr):
                allowed.add(fold(tr[attr]))
        if fold(str(value or "")) not in allowed:
            self.add(ERROR, f"{key}_mismatch", f"{key} '{value}' differs from the master CV ('{getattr(obj, attr, '')}')", f"{path}.{key}", fid)

    def same_date(self, item: dict, key: str, master_value, path: str, fid: str) -> None:
        if key not in item:
            return
        try:
            value = parse_date(item[key], allow_present=True)
        except ValueError as exc:
            self.add(ERROR, "invalid_date", str(exc), f"{path}.{key}", fid)
            return
        mv = PRESENT if (master_value is None and key == "end" and self.master.fact(fid).kind == "experience") else master_value
        if value != mv:
            shown = mv.iso() if isinstance(mv, PartialDate) else mv
            self.add(ERROR, "date_mismatch", f"{key} '{item[key]}' differs from the master CV ('{shown}')", f"{path}.{key}", fid)

    def check_text(self, text: str, scope: Scope, path: str, fid: str | None) -> None:
        self.issues += self.checker.check(text, scope, path=path, fact_id=fid)

    # ---- sections
    def entries_with_bullets(self, key: str, kind: str) -> list[ResolvedEntry]:
        m = self.master
        lang = self.language
        items = self.items(key)
        source = m.experience if kind == "experience" else m.projects
        if items is None:
            items = []
            for obj in source:
                if not m.is_confirmed(obj.id):
                    self.add(INFO, "skipped_unconfirmed", f"'{obj.id}' left out by default: not confirmed", key, obj.id)
                elif not self.avoided(obj.id, key):
                    items.append((obj.id, {"id": obj.id}, f"{key}[{obj.id}]"))
        out: list[ResolvedEntry] = []
        starts = []
        for fid, item, path in items:
            fact = self.lookup(fid, kind, path)
            if fact is None:
                continue
            obj = fact.obj
            self.use(fid, path)
            if kind == "experience":
                self.strict_keys(item, {"id", "title", "org", "location", "start", "end", "bullets"}, path, fid)
                self.same_text(item, "title", obj, "title", path, fid)
                self.same_text(item, "org", obj, "org", path, fid)
                self.same_text(item, "location", obj, "location", path, fid)
                self.same_date(item, "start", obj.start, path, fid)
                self.same_date(item, "end", obj.end, path, fid)
                entry = ResolvedEntry(
                    id=fid,
                    title=localized(obj, "title", lang),
                    org=localized(obj, "org", lang),
                    location=localized(obj, "location", lang),
                    dates=_dates_text(obj.start, obj.end, lang),
                )
                if isinstance(obj.start, PartialDate):
                    starts.append((obj.start.year, obj.start.month or 1))
            else:
                self.strict_keys(item, {"id", "name", "note", "url", "start", "end", "bullets"}, path, fid)
                self.same_text(item, "name", obj, "name", path, fid)
                self.same_text(item, "note", obj, "note", path, fid)
                self.same_text(item, "url", obj, "url", path, fid)
                self.same_date(item, "start", obj.start, path, fid)
                self.same_date(item, "end", obj.end, path, fid)
                entry = ResolvedEntry(
                    id=fid,
                    title=localized(obj, "name", lang),
                    org=localized(obj, "note", lang),
                    url=obj.url,
                    dates=_dates_text(obj.start, obj.end, lang),
                )
            self.bullets(item, obj, entry, path)
            out.append(entry)
        if kind == "experience" and starts != sorted(starts, reverse=True):
            self.add(WARNING, "non_chronological", "roles are not in reverse-chronological order (recruiters and ATS expect it)", key)
        return out

    def bullets(self, item: dict, parent: Any, entry: ResolvedEntry, path: str) -> None:
        lang = self.language
        raw = item.get("bullets")
        if raw is None:
            chosen = []
            for b in parent.bullets:
                if not b.confirmed:
                    self.add(INFO, "skipped_unconfirmed", f"bullet '{b.id}' left out by default: not confirmed", path, b.id)
                elif not self.avoided(b.id, path):
                    chosen.append((b.id, {"id": b.id}, f"{path}.bullets[{b.id}]"))
        elif not isinstance(raw, list):
            self.add(ERROR, "invalid_type", "'bullets' must be a list", f"{path}.bullets", parent.id)
            return
        else:
            chosen = []
            for n, b in enumerate(raw):
                bpath = f"{path}.bullets[{n}]"
                if isinstance(b, str):
                    chosen.append((b, {"id": b}, bpath))
                elif isinstance(b, dict) and isinstance(b.get("id"), str):
                    chosen.append((b["id"], b, bpath))
                else:
                    self.add(ERROR, "invalid_type", "expected a bullet id or {id, text}", bpath)
        for bid, bitem, bpath in chosen:
            fact = self.lookup(bid, "bullet", bpath)
            if fact is None:
                continue
            if fact.parent_id != parent.id:
                self.add(ERROR, "bullet_parent_mismatch", f"bullet '{bid}' belongs to '{fact.parent_id}', not '{parent.id}'", bpath, bid)
                continue
            self.strict_keys(bitem, {"id", "text"}, bpath, bid)
            self.use(bid, bpath)
            bullet = fact.obj
            master_text = localized(bullet, "text", lang)
            text = master_text
            if "text" in bitem:
                new = bitem["text"]
                if not isinstance(new, str) or not new.strip():
                    self.add(ERROR, "invalid_type", "rephrased text must be non-empty text", f"{bpath}.text", bid)
                else:
                    text = new.strip()
                    known = {fold(bullet.text), *(fold(t.get("text", "")) for t in bullet.translations.values())}
                    if fold(text) not in known:
                        scope = Scope((bid, parent.id), role="bullet", duration_fact=parent.id)
                        self.check_text(text, scope, f"{bpath}.text", bid)
            entry.bullets.append(text)
            entry.bullet_ids.append(bid)

    def simple(self, key: str, kind: str, fields: dict[str, str], date_fields: tuple[str, ...]) -> list:
        m = self.master
        items = self.items(key)
        source = {
            "education": m.education,
            "certification": m.certifications,
            "language": m.languages,
            "link": m.links,
        }[kind]
        if items is None:
            items = []
            for obj in source:
                if kind != "link" and not m.is_confirmed(obj.id):
                    self.add(INFO, "skipped_unconfirmed", f"'{obj.id}' left out by default: not confirmed", key, obj.id)
                elif not self.avoided(obj.id, key):
                    items.append((obj.id, {"id": obj.id}, f"{key}[{obj.id}]"))
        out = []
        for fid, item, path in items:
            fact = self.lookup(fid, kind, path)
            if fact is None:
                continue
            allowed = {"id", *fields, *date_fields}
            if kind == "language":
                allowed.add("level")
            self.strict_keys(item, allowed, path, fid)
            for k, attr in fields.items():
                self.same_text(item, k, fact.obj, attr, path, fid)
            for k in date_fields:
                self.same_date(item, k, getattr(fact.obj, k), path, fid)
            if kind == "link":
                if fid in self.used:
                    self.add(ERROR, "duplicate_fact", f"'{fid}' is selected more than once", path, fid)
                else:
                    self.used.append(fid)
            else:
                self.use(fid, path)
            out.append((fact.obj, item, path))
        return out

    def languages(self) -> list[tuple[str, str]]:
        out = []
        for obj, item, path in self.simple("languages", "language", {"name": "name"}, ()):
            level = obj.level
            if "level" in item:
                raw = str(item["level"]).strip()
                want = raw.lower() if raw.lower() == "native" else raw.upper()
                if want not in CEFR_RANK:
                    self.add(ERROR, "language_level", f"unknown level '{raw}'", f"{path}.level", obj.id)
                elif CEFR_RANK[want] > CEFR_RANK.get(obj.level, 0):
                    self.add(ERROR, "language_level_inflated", f"{obj.name}: '{want}' is above the master CV level ({obj.level})", f"{path}.level", obj.id)
                elif want != obj.level:
                    self.add(WARNING, "language_level_lowered", f"{obj.name}: '{want}' is below the master CV level ({obj.level})", f"{path}.level", obj.id)
                    level = want
            out.append((localized(obj, "name", self.language), i18n.language_level_label(level, self.language)))
        return out

    def skills(self) -> list[SkillGroup]:
        m = self.master
        raw = self.spec.get("skills")
        show_levels = bool(self.spec.get("show_skill_levels", False))
        groups: list[tuple[str | None, list[tuple[Any, str]], str]] = []  # (label, [(item, path)], group path)
        if raw is None:
            for s in m.skills:
                if not m.is_confirmed(s.id):
                    self.add(INFO, "skipped_unconfirmed", f"skill '{s.id}' left out by default: not confirmed", "skills", s.id)
            by_cat: dict[str, list] = {}
            for s in m.skills:
                if m.is_confirmed(s.id) and not self.avoided(s.id, "skills"):
                    by_cat.setdefault(s.category or "", []).append((s.id, f"skills[{s.id}]"))
            groups = [
                (localized(m.skill_by_id(items[0][0]), "category", self.language) or None, items, "skills")
                for items in by_cat.values()
            ]
        elif not isinstance(raw, list):
            self.add(ERROR, "invalid_type", "'skills' must be a list", "skills")
        elif raw and all(isinstance(g, dict) and "items" in g for g in raw):
            for n, g in enumerate(raw):
                gpath = f"skills[{n}]"
                for k in g:
                    if k not in ("label", "items"):
                        self.add(ERROR, "unknown_field", f"'{k}' is not allowed in a skill group", f"{gpath}.{k}")
                label = g.get("label")
                if label is not None and not isinstance(label, str):
                    self.add(ERROR, "invalid_type", "group label must be text", f"{gpath}.label")
                    label = None
                if label:
                    self.check_text(label, Scope(role="label"), f"{gpath}.label", None)
                its = g.get("items")
                if not isinstance(its, list):
                    self.add(ERROR, "invalid_type", "'items' must be a list of skill ids", f"{gpath}.items")
                    continue
                groups.append((label, [(it, f"{gpath}.items[{k}]") for k, it in enumerate(its)], gpath))
        elif all(isinstance(g, (str, dict)) and not (isinstance(g, dict) and "items" in g) for g in raw):
            groups = [(None, [(it, f"skills[{k}]") for k, it in enumerate(raw)], "skills")]
        else:
            self.add(ERROR, "invalid_type", "'skills' must be a list of ids or a list of {label, items} groups, not both", "skills")

        out: list[SkillGroup] = []
        for label, items, _gpath in groups:
            resolved: list[tuple[str, str]] = []  # (category, display)
            for it, path in items:
                sid = it if isinstance(it, str) else (it.get("id") if isinstance(it, dict) else None)
                fact = self.lookup(sid, "skill", path)
                if fact is None:
                    continue
                s = fact.obj
                level = s.level
                if isinstance(it, dict):
                    self.strict_keys(it, {"id", "level"}, path, sid)
                    if "level" in it:
                        want = str(it["level"]).lower()
                        if want not in SKILL_LEVELS:
                            self.add(ERROR, "skill_level", f"unknown skill level '{want}'", f"{path}.level", sid)
                        elif s.level is None or SKILL_LEVELS.index(want) > SKILL_LEVELS.index(s.level):
                            self.add(ERROR, "skill_level_inflated", f"{s.name}: level '{want}' is not supported by the master CV ({s.level or 'no level'})", f"{path}.level", sid)
                        else:
                            level = want
                self.use(sid, path)
                display = localized(s, "name", self.language)
                if show_levels and level:
                    display = f"{display} ({level})"
                resolved.append((localized(s, "category", self.language), display))
            if not resolved:
                continue
            if label is None and raw is not None:
                # flat list: group by master category, keeping the given order
                by_cat: dict[str, list[str]] = {}
                for cat, disp in resolved:
                    by_cat.setdefault(cat or "", []).append(disp)
                for cat, disp in by_cat.items():
                    out.append(SkillGroup(cat or i18n.label(self.language, "other"), disp))
            else:
                out.append(SkillGroup(label or i18n.label(self.language, "other"), [d for _, d in resolved]))
        return out

    # ---- main
    def run(self) -> ResolvedCV:
        spec, m = self.spec, self.master
        for k in spec:
            if k not in SPEC_KEYS:
                self.add(ERROR, "unknown_field", f"unknown variant key '{k}'", k)
        if spec.get("schema_version", 1) != 1:
            self.add(ERROR, "schema_version", "unsupported variant schema_version (expected 1)", "schema_version")
        lang = spec.get("language")
        if not isinstance(lang, str) or not LANG_RE.match(lang.strip()):
            self.add(ERROR, "language", "'language' is required: the language of the offer, e.g. en, pl, de", "language")
            lang = "en"
        lang = lang.strip()
        self.language = lang
        if lang.split("-")[0].lower() not in i18n.SUPPORTED_LANGUAGES:
            self.add(INFO, "language_fallback", f"no built-in headings for '{lang}'; English headings are used unless 'headings' sets them", "language")
        paper = str(spec.get("paper", "a4")).lower()
        if paper not in PAPERS:
            self.add(ERROR, "paper", f"paper must be one of {', '.join(PAPERS)}", "paper")
            paper = "a4"
        budget = spec.get("page_budget")
        if budget is not None and (isinstance(budget, bool) or not isinstance(budget, int) or budget < 1):
            self.add(ERROR, "invalid_type", "page_budget must be a positive integer or null", "page_budget")
            budget = None
        for flag in ("allow_unconfirmed", "show_skill_levels"):
            if flag in spec and not isinstance(spec[flag], bool):
                self.add(ERROR, "invalid_type", f"'{flag}' must be true or false", flag)
        template = spec.get("template", "classic")
        if not isinstance(template, str) or not re.fullmatch(r"[a-z0-9_\-]+", template):
            self.add(ERROR, "invalid_type", "template must be a simple name such as 'classic'", "template")
            template = "classic"

        sections = spec.get("sections", list(DEFAULT_SECTIONS))
        if not isinstance(sections, list) or not all(isinstance(s, str) for s in sections):
            self.add(ERROR, "invalid_type", "'sections' must be a list of section names", "sections")
            sections = list(DEFAULT_SECTIONS)
        for s in sections:
            if s not in DEFAULT_SECTIONS:
                self.add(ERROR, "unknown_section", f"unknown section '{s}' (allowed: {', '.join(DEFAULT_SECTIONS)})", "sections")
        if len(set(sections)) != len(sections):
            self.add(ERROR, "duplicate_section", "a section is listed twice", "sections")
        sections = [s for s in dict.fromkeys(sections) if s in DEFAULT_SECTIONS]

        headings_raw = spec.get("headings") or {}
        if not isinstance(headings_raw, dict):
            self.add(ERROR, "invalid_type", "'headings' must map section -> text", "headings")
            headings_raw = {}
        for k in headings_raw:
            if k not in i18n.SECTIONS:
                self.add(ERROR, "unknown_section", f"unknown heading key '{k}'", f"headings.{k}")

        contacts_sel = spec.get("contacts", list(CONTACT_KINDS))
        if not isinstance(contacts_sel, list) or any(c not in CONTACT_KINDS for c in contacts_sel):
            self.add(ERROR, "invalid_type", f"'contacts' must be a list of {', '.join(CONTACT_KINDS)}", "contacts")
            contacts_sel = list(CONTACT_KINDS)
        p = m.person
        values = {"location": p.location, "phone": p.phone, "email": p.email}
        contacts = [(k, values[k]) for k in CONTACT_KINDS if k in contacts_sel and values[k]]
        if "email" not in contacts_sel or not p.email:
            self.add(WARNING, "no_email", "the CV shows no e-mail address", "contacts")

        headline = spec.get("headline")
        if headline is None:
            headline = p.headline
        elif not isinstance(headline, str):
            self.add(ERROR, "invalid_type", "headline must be text", "headline")
            headline = p.headline
        else:
            headline = headline.strip()
            if fold(headline) != fold(p.headline):
                self.check_text(headline, Scope(role="headline"), "headline", None)
        if not headline:
            self.add(WARNING, "no_headline", "no headline: set one that matches the offer's role", "headline")

        summary = self.summary()

        experience = self.entries_with_bullets("experience", "experience") if "experience" in sections else []
        projects = self.entries_with_bullets("projects", "project") if "projects" in sections else []
        education = []
        if "education" in sections:
            for obj, _item, _path in self.simple(
                "education", "education", {"degree": "degree", "institution": "institution", "field": "field_of_study", "location": "location", "details": "details"}, ("start", "end")
            ):
                deg = localized(obj, "degree", lang)
                fos = localized(obj, "field_of_study", lang)
                education.append(
                    ResolvedEntry(
                        id=obj.id,
                        title=f"{deg}, {fos}" if fos else deg,
                        org=localized(obj, "institution", lang),
                        location=localized(obj, "location", lang),
                        dates=_dates_text(obj.start, obj.end, lang),
                        details=localized(obj, "details", lang),
                    )
                )
        certifications = []
        if "certifications" in sections:
            for obj, _item, _path in self.simple("certifications", "certification", {"name": "name", "issuer": "issuer"}, ("date", "expires")):
                dates = obj.date.display() if isinstance(obj.date, PartialDate) else ""
                if isinstance(obj.expires, PartialDate):
                    expired = is_expired(obj, self.ctx.today)
                    dates = f"{dates} ({i18n.label(lang, 'expired' if expired else 'expires')} {obj.expires.display()})".strip()
                    if expired:
                        self.add(WARNING, "certificate_expired", f"'{obj.name}' expired in {obj.expires.display()}; it is shown as expired, leave it out if the offer needs a current one", "certifications", obj.id)
                certifications.append(ResolvedEntry(id=obj.id, title=localized(obj, "name", lang), org=obj.issuer, dates=dates, url=obj.url))
        languages = self.languages() if "languages" in sections else []
        skills = self.skills() if "skills" in sections else []
        links = [(lk.label, lk.url) for lk, _i, _p in self.simple("links", "link", {"label": "label", "url": "url"}, ())]

        footer = ""
        fn = spec.get("footer_note")
        if fn is not None:
            fact = self.lookup(fn, "footer_note", "footer_note")
            if fact is not None:
                footer = fact.obj.text
                if fact.obj.language and fact.obj.language != lang.split("-")[0].lower():
                    self.add(WARNING, "footer_language", f"footer note '{fn}' is in '{fact.obj.language}', the CV is in '{lang}'", "footer_note", fn)

        present = {
            "summary": bool(summary),
            "skills": bool(skills),
            "experience": bool(experience),
            "projects": bool(projects),
            "education": bool(education),
            "certifications": bool(certifications),
            "languages": bool(languages),
        }
        if "experience" in sections and not experience:
            self.add(WARNING, "no_experience", "the variant has no experience entries", "experience")

        key_facts = [p.name] + ([p.email] if p.email and "email" in contacts_sel else [])
        for e in experience:
            key_facts += [e.title, e.org]
        key_facts += [e.title for e in projects] + [e.org for e in education] + [e.title for e in certifications]
        key_facts += [item for g in skills for item in g.items]

        offer_id = spec.get("offer_id")
        if offer_id is not None and (isinstance(offer_id, bool) or not isinstance(offer_id, (int, str))):
            self.add(ERROR, "invalid_type", "offer_id must be an integer or text", "offer_id")

        resolved = ResolvedCV(
            language=lang,
            name=p.name,
            headline=headline or "",
            label=str(spec.get("label") or ""),
            offer_id=offer_id,
            paper=paper,
            page_budget=budget,
            template=template,
            contacts=contacts,
            links=links,
            summary=summary,
            sections=[s for s in sections if present.get(s)],
            headings=i18n.headings(lang, {k: v for k, v in headings_raw.items() if isinstance(v, str)}),
            skills=skills,
            experience=experience,
            projects=projects,
            education=education,
            certifications=certifications,
            languages=languages,
            footer_note=footer,
            fact_ids=list(self.used),
            key_facts=[k for k in dict.fromkeys(key_facts) if k],
            spec=spec,
            master_sha256=m.sha256,
        )
        self.check_do_not_mention(resolved)
        return resolved

    def check_do_not_mention(self, cv: ResolvedCV) -> None:
        """Every visible text of the variant, against the master's do_not_mention list."""
        if not self.master.do_not_mention:
            return
        pieces: list[tuple[str, str, str | None]] = [(cv.headline, "headline", None), (cv.summary, "summary", None)]
        for key in ("experience", "projects", "education", "certifications"):
            for e in getattr(cv, key):
                pieces.append((" ".join([e.title, e.org, e.location, e.details]), key, e.id))
                pieces += [(b, key, bid) for b, bid in zip(e.bullets, e.bullet_ids)]
        pieces += [(item, "skills", None) for g in cv.skills for item in [g.label, *g.items]]
        pieces += [(name, "languages", None) for name, _level in cv.languages]
        pieces += [(f"{label} {url}", "links", None) for label, url in cv.links]
        pieces.append((cv.footer_note, "footer_note", None))
        for text, path, fid in pieces:
            for avoid in avoided_mentions(text or "", self.master):
                why = f" ({avoid.reason})" if avoid.reason else ""
                where = f"'{fid}'" if fid else f"the {path.replace('_', ' ')}"
                self.add(ERROR, "do_not_mention", f"{where} mentions '{avoid.phrase}', which the candidate does not want in any document{why}; leave it out", path, fid)

    def summary(self) -> str:
        raw = self.spec.get("summary")
        lang = self.language
        if raw is None:
            for s in self.master.summaries:
                if self.master.is_confirmed(s.id) and (s.language in ("", lang.split("-")[0]) or lang.split("-")[0] in s.translations):
                    self.used.append(s.id)
                    text = localized(s, "text", lang)
                    self.check_text(text, Scope(role="summary"), "summary", s.id)
                    return text
            return ""
        if isinstance(raw, str):
            text = raw.strip()
            if text:
                self.check_text(text, Scope(role="summary"), "summary", None)
            return text
        if not isinstance(raw, dict):
            self.add(ERROR, "invalid_type", "'summary' must be text or {id, text}", "summary")
            return ""
        for k in raw:
            if k not in ("id", "text"):
                self.add(ERROR, "unknown_field", f"'{k}' is not allowed in 'summary'", f"summary.{k}")
        text = ""
        sid = raw.get("id")
        if sid is not None:
            fact = self.lookup(sid, "summary", "summary.id")
            if fact is not None:
                self.use(sid, "summary.id")
                text = localized(fact.obj, "text", lang)
                if fact.obj.language and fact.obj.language != lang.split("-")[0] and "text" not in raw and lang.split("-")[0] not in fact.obj.translations:
                    self.add(WARNING, "summary_language", f"summary '{sid}' is in '{fact.obj.language}', the CV is in '{lang}'", "summary.id", sid)
        if "text" in raw:
            if not isinstance(raw["text"], str) or not raw["text"].strip():
                self.add(ERROR, "invalid_type", "summary text must be non-empty text", "summary.text")
            else:
                text = raw["text"].strip()
        if text:
            self.check_text(text, Scope(role="summary"), "summary", sid if isinstance(sid, str) else None)
        return text


def _process(spec: dict, master: MasterCV, today: _dt.date | None) -> tuple[ResolvedCV, list[Issue]]:
    if not isinstance(spec, dict):
        raise VariantError("variant spec must be a mapping", [Issue(ERROR, "invalid_type", "variant spec must be a mapping")])
    proc = _Processor(spec, master, today)
    resolved = proc.run()
    issues = dedupe(proc.issues)
    resolved.issues = [i for i in issues if i.severity != ERROR]
    return resolved, issues


def validate_variant(spec: dict, master: MasterCV, *, today: _dt.date | None = None) -> list[Issue]:
    """All issues of a variant spec against the master CV (errors block rendering)."""
    return _process(spec, master, today)[1]


def resolve_variant(spec: dict, master: MasterCV, *, today: _dt.date | None = None) -> ResolvedCV:
    """Validate and resolve. Raises VariantError when there is any error-level issue.

    ``needs_confirmation`` issues (allow_unconfirmed: true) do not block; they are
    kept in ``resolved.issues`` so the caller can ask the user before sending.
    """
    resolved, issues = _process(spec, master, today)
    if has_errors(issues):
        errors = [i for i in issues if i.severity == ERROR]
        raise VariantError(f"variant has {len(errors)} error(s): " + "; ".join(i.message for i in errors[:5]), issues)
    return resolved
