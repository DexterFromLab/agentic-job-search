"""Claim extraction and checking against the master CV.

Used by ``variant`` (rephrased text must not add facts) and ``audit`` (any
document: CV, cover letter, form answer). The checks are deliberately
conservative: a false alarm costs the user a glance, a missed inflated claim
can cost an interview.

What is checked per sentence:
- technologies / skills (built-in lexicon + every skill name and alias of the master CV),
- numbers, percentages and dates,
- "N years of experience" claims (against experience dates, per skill when a skill is named),
- certificates (known names/acronyms and generic "certified" wording),
- language levels (CEFR codes and level words in en/pl/de, paired with a language name),
- seniority / role words, employers of other roles (misattribution), unknown tech-like terms,
- risky phrases (configurable).
"""

from __future__ import annotations

import datetime as _dt
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Iterable

from . import lexicon as L
from .issues import ERROR, NEEDS_CONFIRMATION, WARNING, Issue
from .schema import PRESENT, MasterCV, PartialDate, months_between

# --------------------------------------------------------------------------- text utilities

TOKEN_RE = re.compile(r"(?:(?<![\w.])\.)?[^\W_](?:[\w+#]|[.\-/'’](?=[\w+#]))*\+*")
_WS = re.compile(r"\s+")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\xad", "").replace("’", "'").replace("‘", "'")
    return _WS.sub(" ", text).strip()


def fold(text: str) -> str:
    return normalize(text).lower()


_BULLET_PREFIX = re.compile(r"^\s*(?:[-*•·–—▪►]+|\d+[.)])\s+")
_SENT_SPLIT = re.compile(r"(?<=[.!?])[\"”)]?\s+(?=[\"“„(]?[A-ZÀ-ÖØ-ÞĄĆĘŁŃÓŚŹŻ0-9])")


def split_sentences(text: str) -> list[str]:
    """Split into sentences; bullet lines and wrapped lines of extracted PDFs are handled."""
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").split("\n")]
    paragraphs: list[str] = []
    buf = ""
    for ln in lines:
        stripped = ln.strip()
        if not stripped:
            if buf:
                paragraphs.append(buf)
                buf = ""
            continue
        is_bullet = bool(_BULLET_PREFIX.match(ln))
        content = _BULLET_PREFIX.sub("", ln).strip() if is_bullet else stripped
        if buf and not is_bullet and content[:1].islower() and not re.search(r"[.!?:;]$", buf):
            buf = (buf[:-1] + content) if buf.endswith("-") else f"{buf} {content}"
        else:
            if buf:
                paragraphs.append(buf)
            buf = content
    if buf:
        paragraphs.append(buf)
    out: list[str] = []
    for para in paragraphs:
        out.extend(s.strip() for s in _SENT_SPLIT.split(para) if s.strip())
    return out


# --------------------------------------------------------------------------- lexicon


@dataclass
class TermMatch:
    concept: str
    surface: str
    start: int
    end: int


_PL_SUFFIXES = ("ach", "ami", "owi", "iem", "ie", "ze", "em", "om", "a", "u", "y")


class Lexicon:
    """Maps surface forms to concept ids (``skill:<id>`` or ``tech:<name>``)."""

    def __init__(self) -> None:
        self._cs: dict[str, str] = {}
        self._ci: dict[str, str] = {}
        self.labels: dict[str, str] = {}
        self.max_words = 1

    @staticmethod
    def _key(name: str) -> str:
        return " ".join(m.group(0) for m in TOKEN_RE.finditer(normalize(name)))

    def lookup(self, surface: str) -> str | None:
        key = self._key(surface)
        if not key:
            return None
        return self._cs.get(key) or self._ci.get(key.lower())

    def add(self, concept: str, label: str, names: Iterable[str], case_sensitive: bool = False) -> None:
        self.labels.setdefault(concept, label)
        for name in names:
            key = self._key(name)
            if not key:
                continue
            self.max_words = max(self.max_words, key.count(" ") + 1)
            if case_sensitive:
                self._cs.setdefault(key, concept)
            else:
                self._ci.setdefault(key.lower(), concept)

    def find(self, text: str) -> list[TermMatch]:
        toks = list(TOKEN_RE.finditer(text))
        out: list[TermMatch] = []
        i = 0
        while i < len(toks):
            matched = False
            for n in range(min(self.max_words, len(toks) - i), 0, -1):
                group = toks[i : i + n]
                if any(text[a.end() : b.start()].strip() for a, b in zip(group, group[1:])):
                    continue
                surface = " ".join(t.group(0) for t in group)
                concept = self.lookup(surface) or (self._lookup_inflected(surface) if n == 1 else None)
                if concept:
                    out.append(TermMatch(concept, text[group[0].start() : group[-1].end()], group[0].start(), group[-1].end()))
                    i += n
                    matched = True
                    break
            if matched:
                continue
            tok = toks[i]
            if re.search(r"[/\-]", tok.group(0)):
                for part in re.finditer(r"[^/\-]+", tok.group(0)):
                    concept = self.lookup(part.group(0))
                    if concept:
                        s = tok.start() + part.start()
                        out.append(TermMatch(concept, part.group(0), s, s + len(part.group(0))))
            i += 1
        return out

    def _lookup_inflected(self, surface: str) -> str | None:
        for suffix in ("'s", "'s"):
            if surface.endswith(suffix):
                return self.lookup(surface[: -len(suffix)])
        if len(surface) < 5 or not surface.isalpha():
            return None
        for suffix in _PL_SUFFIXES:
            if surface.lower().endswith(suffix) and len(surface) - len(suffix) >= 3:
                concept = self.lookup(surface[: -len(suffix)])
                if concept:
                    return concept
        return None


def _skill_case_sensitive(name: str, builtin_cs: dict[str, bool]) -> bool:
    key = name.lower()
    if key in builtin_cs:
        return builtin_cs[key]
    return len(name) <= 2


def build_lexicon(master: MasterCV) -> Lexicon:
    lex = Lexicon()
    builtin_cs: dict[str, bool] = {}
    for canonical, aliases, cs in L.TECHNOLOGIES:
        for n in (canonical, *aliases):
            builtin_cs.setdefault(n.lower(), cs)
    # master skills first: they own the concept when names overlap with the built-in list
    for s in master.skills:
        names = [s.name, *s.aliases, *(t.get("name", "") for t in s.translations.values())]
        concept = f"skill:{s.id}"
        for n in names:
            if n:
                lex.add(concept, s.name, [n], _skill_case_sensitive(n, builtin_cs))
    for canonical, aliases, cs in L.TECHNOLOGIES:
        names = (canonical, *aliases)
        owner = next((c for c in (lex.lookup(n) for n in names) if c), None)
        lex.add(owner or f"tech:{canonical}", canonical, names, cs)
    return lex


# --------------------------------------------------------------------------- numbers, dates, years

_MONTHS = (
    "jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|"
    "sty|lut|kwi|maj|cze|lip|sie|wrz|paź|paz|lis|gru|"
    "jän|jan|mär|mai|okt|dez"
)
DATE_RES = (
    re.compile(r"(?<![\w./])(0?[1-9]|1[0-2])\s?[./]\s?((?:19|20)\d{2})(?![\w])"),
    re.compile(r"(?<![\w./])((?:19|20)\d{2})[-/.](0[1-9]|1[0-2])(?![\w/.\-]?\d)"),
    re.compile(rf"(?i)(?<![\w])(?:{_MONTHS})[a-ząćęłńóśźżäöü]*\.?\s+((?:19|20)\d{{2}})(?![\w])"),
)

_NUM_WORD_RE = re.compile(r"(?i)(?<![\w\-])(" + "|".join(sorted(map(re.escape, L.NUMBER_WORDS), key=len, reverse=True)) + r")(?![\w\-])")
_NUM_RE = re.compile(
    r"(?<![\w.,/#])(?<![A-Za-z]-)"
    r"(\d+(?:\.\d+){2,}"  # version 1.2.3
    r"|\d{1,3}(?:[,.\xa0\u202f ]\d{3})+(?![\d])(?:,\d+)?"  # 1,500 / 1.500 / 1 500
    r"|\d+(?:[.,]\d+)?)"  # 40 / 3.5 / 3,5
)
_SUFFIX_RE = re.compile(r"\s?(%|percent\b|per cent\b|procent\w*|prozent\b|[kK](?![\w])|M(?![\w])|mln\b|million\w*|mio\b|x(?![\w])|\+)")

_YEAR_QUAL = {
    "plus": ("over", "more than", "ponad", "przeszło", "powyżej", "über", "mehr als", "seit über"),
    "almost": ("nearly", "almost", "close to", "prawie", "blisko", "niemal", "fast", "knapp"),
    "about": ("about", "around", "approximately", "approx.", "roughly", "około", "ok.", "rund", "etwa", "ca."),
}
_QUAL_ALT = "|".join(re.escape(q) for qs in _YEAR_QUAL.values() for q in sorted(qs, key=len, reverse=True))
_NUMW_ALT = "|".join(sorted(map(re.escape, L.NUMBER_WORDS), key=len, reverse=True))
YEARS_RE = re.compile(
    rf"(?i)(?<![\w])(?:(?P<qual>{_QUAL_ALT})\s+)?"
    rf"(?P<num>\d+(?:[.,]5)?|{_NUMW_ALT}|a|one|jeden|ein|eine|einem|einer)\s*(?P<plus>\+)?\s*(?:-\s*)?"
    r"(?P<unit>years?|yrs?|lat|lata|latami|latach|rok|roku|jahre|jahren|jahr|decades?|dekad[ayę]?|jahrzehnt\w*"
    r"|letni\w*|letnie\w*|jährig\w*)(?![\w])"
)


def _decimal(text: str) -> Decimal | None:
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def _canon(value: Decimal) -> str:
    value = value.normalize()
    s = format(value, "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


@dataclass
class NumberToken:
    value: str  # canonical
    surface: str
    start: int
    end: int
    percent: bool = False


def _blank(text: str, spans: Iterable[tuple[int, int]]) -> str:
    chars = list(text)
    for a, b in spans:
        for i in range(a, min(b, len(chars))):
            chars[i] = " "
    return "".join(chars)


_MONTH_FULL = (
    "january|february|march|april|may|june|july|august|september|october|november|december|"
    "stycznia|lutego|marca|kwietnia|maja|czerwca|lipca|sierpnia|września|października|listopada|grudnia|"
    "januar|februar|märz|april|mai|juni|juli|august|september|oktober|november|dezember"
)
# Things that are not claims: contact data, links, full calendar dates (letter date, availability).
NEUTRAL_RES = (
    re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    re.compile(r"(?i)(?:https?://|www\.)[^\s,;)]+"),
    re.compile(r"(?<![\w@])(?:[A-Za-z0-9-]+\.)+(?:com|org|net|io|dev|ai|app|eu|pl|de|uk|me|co|info)(?:/[^\s,;)]*)?(?![\w])"),
    re.compile(r"(?<![\w+])\+\d[\d \-()]{6,}\d"),
    re.compile(r"(?<![\w./])\d{1,2}[./-]\d{1,2}[./-](?:19|20)\d{2}(?![\w])"),
    re.compile(r"(?<![\w./])(?:19|20)\d{2}-\d{2}-\d{2}(?![\w])"),
    re.compile(rf"(?i)(?<![\w])\d{{1,2}}\.?\s+(?:{_MONTH_FULL})(?:\s+(?:19|20)\d{{2}})?(?![\w])"),
    re.compile(rf"(?i)(?<![\w])(?:{_MONTH_FULL})\s+\d{{1,2}}(?:st|nd|rd|th)?,?(?:\s+(?:19|20)\d{{2}})?(?![\w])"),
)


def neutral_spans(text: str) -> list[tuple[int, int]]:
    return [(m.start(), m.end()) for rx in NEUTRAL_RES for m in rx.finditer(text)]


def find_dates(text: str) -> list[tuple[int, int, int]]:
    """(start, end, year) of month-precision dates and month-name dates."""
    out = []
    for rx in DATE_RES:
        for m in rx.finditer(text):
            year = next(int(g) for g in m.groups() if g and len(g) == 4)
            out.append((m.start(), m.end(), year))
    return out


def find_numbers(text: str, skip: Iterable[tuple[int, int]] = ()) -> list[NumberToken]:
    work = _blank(text, skip)
    out: list[NumberToken] = []
    for m in _NUM_RE.finditer(work):
        raw = m.group(1)
        end = m.end()
        nxt = work[end : end + 1]
        sm = _SUFFIX_RE.match(work, end)
        suffix = sm.group(1) if sm else ""
        if not sm and nxt and (nxt.isalpha() or nxt == "_"):
            continue  # alphanumeric token such as 3D, 5G, 2nd
        if re.fullmatch(r"\d+(?:\.\d+){2,}", raw):
            value = raw
        else:
            if re.fullmatch(r"\d{1,3}(?:[,.\xa0\u202f ]\d{3})+(?:,\d+)?", raw):
                body, _, frac = raw.partition(",") if re.search(r",\d{1,2}$", raw) else (raw, "", "")
                num = re.sub(r"[,.\xa0\u202f ]", "", body) + (f".{frac}" if frac else "")
            else:
                num = raw.replace(",", ".")
            dec = _decimal(num)
            if dec is None:
                continue
            low = suffix.lower()
            if low == "k":
                dec *= 1000
            elif suffix == "M" or low.startswith(("mln", "million", "mio")):
                dec *= 1_000_000
            value = _canon(dec)
        stop = sm.end() if sm else end
        out.append(NumberToken(value, text[m.start() : stop].strip(), m.start(), stop, "%" in suffix or "proz" in suffix.lower() or "cent" in suffix.lower() or "procent" in suffix.lower()))
    for m in _NUM_WORD_RE.finditer(work):
        out.append(NumberToken(str(L.NUMBER_WORDS[m.group(1).lower()]), m.group(1), m.start(), m.end()))
    return sorted(out, key=lambda n: n.start)


def numbers_in(text: str) -> set[str]:
    values = {n.value for n in find_numbers(text)}
    for _, _, year in find_dates(text):
        values.add(str(year))
    return values


@dataclass
class YearsClaim:
    years: float
    qualifier: str  # exact|plus|over|almost|about
    surface: str
    start: int
    end: int


def find_years_claims(text: str) -> list[YearsClaim]:
    out = []
    for m in YEARS_RE.finditer(text):
        raw = m.group("num").lower()
        unit = m.group("unit").lower()
        if raw in ("a", "one", "jeden", "ein", "eine", "einem", "einer"):
            n = 1.0
        elif raw in L.NUMBER_WORDS:
            n = float(L.NUMBER_WORDS[raw])
        else:
            n = float(raw.replace(",", "."))
            if 1900 <= n <= 2100:
                continue  # a calendar year ("w 2021 roku", "im Jahr 2020"), not a duration
        if unit.startswith(("decade", "dekad", "jahrzehnt")):
            n *= 10
        if unit.startswith(("letni", "jährig")) and not raw[0].isdigit():
            continue  # "pięcioletni" style words are not matched as a whole; skip partial matches
        if raw in ("a", "ein", "eine") and not unit.startswith(("decade", "dekad", "jahrzehnt", "year", "jahr")):
            continue
        qual = (m.group("qual") or "").lower()
        if m.group("plus"):
            q = "plus"
        elif qual in _YEAR_QUAL["plus"]:
            q = "over"
        elif qual in _YEAR_QUAL["almost"]:
            q = "almost"
        elif qual in _YEAR_QUAL["about"]:
            q = "about"
        else:
            q = "exact"
        out.append(YearsClaim(n, q, m.group(0).strip(), m.start(), m.end()))
    return out


def years_supported(claim: YearsClaim, months: float) -> bool:
    need = claim.years * 12
    if claim.qualifier == "plus":
        return months >= need
    if claim.qualifier == "over":
        return months > need
    if claim.qualifier == "almost":
        return months >= need - 11
    return months >= need - 6  # exact / about: allow rounding


# --------------------------------------------------------------------------- languages and certificates

_CEFR_RE = re.compile(r"(?<![\w])([ABCabc][12])(\+)?(?![\w])")
_LEVEL_RE = re.compile(
    r"(?i)(?<![\w\-])(" + "|".join(sorted(map(re.escape, L.LEVEL_WORDS), key=len, reverse=True)) + r")(?![\w\-])"
)
_CLAUSE_SEP = re.compile(r"[,;|•·\n]|\s(?:and|i|oraz|und|&)\s")


@dataclass
class LanguageClaim:
    language: str  # canonical key
    surface: str  # language name as written
    level_rank: float
    level_surface: str


class LanguageMatcher:
    def __init__(self, master: MasterCV):
        self.names: dict[str, str] = {}  # surface (cs or folded) -> canonical
        cs_names, ci_names = [], []
        for canonical, forms in L.LANGUAGE_NAMES.items():
            for f in forms:
                (cs_names if f[:1].isupper() else ci_names).append((f, canonical))
        self.master_langs: dict[str, object] = {}
        builtin_lookup = {f.lower(): c for c, forms in L.LANGUAGE_NAMES.items() for f in forms}
        for lang in master.languages:
            forms = [lang.name, *(t.get("name", "") for t in lang.translations.values())]
            canonical = next((builtin_lookup[f.lower()] for f in forms if f and f.lower() in builtin_lookup), fold(lang.name))
            self.master_langs[canonical] = lang
            for f in forms:
                if f:
                    (cs_names if f[:1].isupper() else ci_names).append((f, canonical))
        self.cs = {f: c for f, c in cs_names}
        self.ci = {f.lower(): c for f, c in ci_names}
        alts_cs = "|".join(sorted(map(re.escape, self.cs), key=len, reverse=True)) or "(?!)"
        alts_ci = "|".join(sorted(map(re.escape, self.ci), key=len, reverse=True)) or "(?!)"
        self._cs_re = re.compile(rf"(?<![\w])({alts_cs})(?![\w])")
        self._ci_re = re.compile(rf"(?i)(?<![\w])({alts_ci})(?![\w])")

    def find(self, text: str) -> list[LanguageClaim]:
        claims: list[LanguageClaim] = []
        pos = 0
        for sep in [*_CLAUSE_SEP.finditer(text), None]:
            end = sep.start() if sep else len(text)
            clause = text[pos:end]
            pos = sep.end() if sep else len(text)
            langs = [(m.start(), m.group(1), self.cs[m.group(1)]) for m in self._cs_re.finditer(clause)]
            langs += [(m.start(), m.group(1), self.ci[m.group(1).lower()]) for m in self._ci_re.finditer(clause)]
            if not langs:
                continue
            levels = []
            for m in _CEFR_RE.finditer(clause):
                rank = L.CEFR_RANK[m.group(1).upper()] + (0.5 if m.group(2) else 0)
                levels.append((m.start(), m.group(0), rank))
            for m in _LEVEL_RE.finditer(clause):
                levels.append((m.start(), m.group(1), float(L.LEVEL_WORDS[m.group(1).lower()])))
            best: dict[str, LanguageClaim] = {}
            for lpos, lsurf, rank in levels:
                # nearest language name; ties go to the preceding one ("Polish (native)")
                target = min(langs, key=lambda x: (abs(x[0] - lpos), x[0] > lpos))
                cur = best.get(target[2])
                if cur is None or rank > cur.level_rank:
                    best[target[2]] = LanguageClaim(target[2], target[1], rank, lsurf)
            claims.extend(best.values())
        return claims


_CERT_CS = [c for c in L.CERTIFICATES if c.replace("-", "").replace("+", "").isupper() or len(c) <= 5]
_CERT_CI = [c for c in L.CERTIFICATES if c not in _CERT_CS]
_CERT_RE_CS = re.compile(r"(?<![\w])(" + "|".join(sorted(map(re.escape, _CERT_CS), key=len, reverse=True)) + r")(?![\w])")
_CERT_RE_CI = re.compile(r"(?i)(?<![\w])(" + "|".join(sorted(map(re.escape, _CERT_CI), key=len, reverse=True)) + r")(?![\w])")
_CERT_WORD_RE = re.compile(r"(?i)(?<![\w])(" + "|".join(L.CERTIFICATE_WORDS) + r")\w*")


def find_certificate_terms(text: str) -> list[str]:
    return [m.group(1) for m in _CERT_RE_CS.finditer(text)] + [m.group(1) for m in _CERT_RE_CI.finditer(text)]


_SENIORITY_RE = re.compile(
    r"(?i)(?<![\w])(senior|principal|staff (?:engineer|developer|scientist)|head of|chief \w+|cto|vp"
    r"|(?:team|tech|technical|engineering) lead|lead (?:engineer|developer|architect|designer|scientist|analyst)"
    r"|(?:project|product|engineering|team|delivery|program|programme|it|qa|development|technical|general) manager"
    r"|architect|director|starszy|kierownik\w*|dyrektor\w*|\w*leiter\w*|leitende\w*)(?![\w])"
)

_ACRONYM_STOP = {
    "I", "A", "OK", "IT", "CV", "US", "USA", "UK", "EU", "PL", "DE", "HR", "PHD", "MSC", "BSC", "MBA", "MA", "BA",
    "API", "APIS", "UI", "UX", "II", "III", "IV", "VI", "VII", "VIII", "IX", "X", "ID", "FAQ", "PDF", "Q1", "Q2", "Q3", "Q4",
}
_TECHLIKE_RE = re.compile(r"(?<![\w.])(?:[A-Za-z]*[a-z][A-Z][A-Za-z0-9]*|[A-Z][A-Z0-9]{1,5}s?|[A-Za-z]+\.(?:js|io|ai|net)|[A-Za-z]+[#+]+)(?![\w])")


# --------------------------------------------------------------------------- context


@dataclass
class FactEvidence:
    fact_id: str
    kind: str
    text: str
    concepts: set[str]
    numbers: set[str]
    confirmed: bool
    months: set[int] = field(default_factory=set)


class ClaimContext:
    """Everything the checks need to know about the master CV, computed once."""

    def __init__(self, master: MasterCV, today: _dt.date | None = None):
        self.master = master
        self.today = today or _dt.date.today()
        self.lexicon = build_lexicon(master)
        self.languages = LanguageMatcher(master)
        self.evidence: dict[str, FactEvidence] = {}
        for fid, fact in master.facts.items():
            text = fact_text(fact.obj, fact.kind)
            concepts = {m.concept for m in self.lexicon.find(text)}
            for sid in getattr(fact.obj, "skills", []) or []:
                concepts.add(self._skill_concept(sid))
            if fact.kind == "skill":
                concepts.add(f"skill:{fid}")
            nums = numbers_in(text)
            months: set[int] = set()
            for attr in ("start", "end", "date", "expires"):
                d = getattr(fact.obj, attr, None)
                if isinstance(d, PartialDate):
                    nums.add(str(d.year))
            if fact.kind in ("experience", "project"):
                months = months_between(fact.obj.start, fact.obj.end, self.today)
                if fact.obj.end == PRESENT or (fact.obj.end is None and fact.obj.start is not None):
                    nums.add(str(self.today.year))
            confirmed = True if fact.kind in ("footer_note", "link") else master.is_confirmed(fid)
            self.evidence[fid] = FactEvidence(fid, fact.kind, text, concepts, nums, confirmed, months)

        self.confirmed_concepts: set[str] = set()
        self.unconfirmed_concepts: set[str] = set()
        self.confirmed_numbers: set[str] = set()
        self.unconfirmed_numbers: set[str] = set()
        self.corpus_text = ""
        parts = []
        for ev in self.evidence.values():
            (self.confirmed_concepts if ev.confirmed else self.unconfirmed_concepts).update(ev.concepts)
            (self.confirmed_numbers if ev.confirmed else self.unconfirmed_numbers).update(ev.numbers)
            parts.append(ev.text)
        p = master.person
        person_text = " ".join([p.name, p.headline, p.location, p.email, p.phone, *(lk.url for lk in master.links)])
        self.confirmed_numbers |= numbers_in(person_text)
        self.corpus_text = fold(" \n".join(parts + [person_text]))
        self.unconfirmed_concepts -= self.confirmed_concepts
        self.unconfirmed_numbers -= self.confirmed_numbers

        # months of experience in total and per concept (confirmed roles only)
        self.total_months: set[int] = set()
        self.concept_months: dict[str, set[int]] = {}
        for exp in master.experience:
            if not master.is_confirmed(exp.id):
                continue
            months = self.evidence[exp.id].months
            self.total_months |= months
            concepts = set(self.evidence[exp.id].concepts)
            for b in exp.bullets:
                if master.is_confirmed(b.id):
                    concepts |= self.evidence[b.id].concepts
            for c in concepts:
                self.concept_months.setdefault(c, set()).update(months)
        self.skill_years: dict[str, float] = {
            f"skill:{s.id}": s.years for s in master.skills if s.years is not None and s.confirmed
        }
        self.confirmed_titles = " ".join(fold(e.title) for e in master.experience if master.is_confirmed(e.id))
        self.confirmed_certs = [c for c in master.certifications if c.confirmed]
        self.unconfirmed_certs = [c for c in master.certifications if not c.confirmed]

    def _skill_concept(self, skill_id: str) -> str:
        skill = self.master.skill_by_id(skill_id)
        if skill is None:
            return f"skill:{skill_id}"
        return self.lexicon.lookup(skill.name) or f"skill:{skill_id}"

    def label(self, concept: str) -> str:
        return self.lexicon.labels.get(concept, concept.split(":", 1)[-1])

    def months_for_concept(self, concept: str) -> float:
        months = float(len(self.concept_months.get(concept, ())))
        if concept in self.skill_years:
            months = max(months, self.skill_years[concept] * 12)
        return months


def fact_text(obj: object, kind: str) -> str:
    fields = {
        "bullet": ("text",),
        "summary": ("text",),
        "experience": ("title", "org", "location", "employment_type"),
        "project": ("name", "note", "url"),
        "education": ("degree", "field_of_study", "institution", "location", "details"),
        "certification": ("name", "issuer", "url"),
        "skill": ("name", "category"),
        "language": ("name",),
        "footer_note": ("text",),
        "link": ("label", "url"),
    }.get(kind, ())
    parts = [str(getattr(obj, f, "") or "") for f in fields]
    parts += list(getattr(obj, "metrics", []) or [])
    parts += list(getattr(obj, "aliases", []) or [])
    for tr in (getattr(obj, "translations", None) or {}).values():
        parts += [str(v) for v in tr.values()]
    return "\n".join(p for p in parts if p)


# --------------------------------------------------------------------------- scope + checks


@dataclass
class Scope:
    """What a text is allowed to rely on.

    ``fact_ids`` empty -> global scope (all confirmed facts of the master CV).
    Otherwise only those facts (a bullet and its role), with the rest of the
    master CV giving "moved from another fact" warnings instead of errors.
    """

    fact_ids: tuple[str, ...] = ()
    role: str = "text"  # text|headline|summary|bullet|label
    duration_fact: str | None = None  # experience/project id that bounds "N years" claims

    @property
    def is_global(self) -> bool:
        return not self.fact_ids


def _contains_word(haystack_folded: str, needle: str) -> bool:
    n = fold(needle)
    return bool(n) and re.search(r"(?<![\w])" + re.escape(n) + r"(?![\w])", haystack_folded) is not None


class ClaimChecker:
    def __init__(
        self,
        ctx: ClaimContext,
        *,
        allow_unconfirmed: bool = False,
        risky_phrases=None,
        include_default_phrases: bool = True,
        allowed_numbers: Iterable[str] = (),
        allowed_terms: Iterable[str] = (),
    ):
        self.ctx = ctx
        self.allow_unconfirmed = allow_unconfirmed
        self.risky = normalize_risky_phrases(risky_phrases, include_default_phrases)
        self.allowed_numbers: set[str] = set()
        for n in allowed_numbers:
            self.allowed_numbers |= {t.value for t in find_numbers(str(n))} or {str(n)}
        self.allowed_terms = {fold(t) for t in allowed_terms if str(t).strip()}

    @property
    def unconfirmed_severity(self) -> str:
        return NEEDS_CONFIRMATION if self.allow_unconfirmed else ERROR

    def check(self, text: str, scope: Scope, *, path: str = "", fact_id: str | None = None) -> list[Issue]:
        issues: list[Issue] = []
        for sentence in split_sentences(text):
            issues += self._sentence(sentence, scope, path, fact_id)
        return issues

    # ---- per sentence
    def _sentence(self, sentence: str, scope: Scope, path: str, fact_id: str | None) -> list[Issue]:
        ctx = self.ctx
        out: list[Issue] = []
        s = _blank(sentence, neutral_spans(sentence))  # same length; contacts/links/full dates blanked

        def add(sev: str, code: str, msg: str, term: str | None = None) -> None:
            if term and fold(term) in self.allowed_terms:
                return
            out.append(Issue(sev, code, msg, path, fact_id, sentence, term))

        if scope.is_global:
            scope_concepts = ctx.confirmed_concepts
            scope_numbers = ctx.confirmed_numbers
            scope_text = ctx.corpus_text
        else:
            evs = [ctx.evidence[f] for f in scope.fact_ids if f in ctx.evidence]
            scope_concepts = set().union(*(e.concepts for e in evs)) if evs else set()
            scope_numbers = set().union(*(e.numbers for e in evs)) if evs else set()
            scope_text = fold(" \n".join(e.text for e in evs))

        terms = ctx.lexicon.find(s)
        # technologies
        for t in terms:
            label = ctx.label(t.concept)
            if t.concept in scope_concepts:
                continue
            if not scope.is_global and t.concept in ctx.confirmed_concepts:
                add(WARNING, "technology_moved", f"'{t.surface}' is not part of the referenced master fact (it is confirmed elsewhere); check the attribution", t.surface)
            elif t.concept in ctx.confirmed_concepts:
                continue
            elif t.concept in ctx.unconfirmed_concepts or (
                t.concept.startswith("skill:") and not ctx.master.is_confirmed(t.concept.split(":", 1)[1])
            ):
                add(self.unconfirmed_severity, "unconfirmed_technology", f"'{label}' appears only in unconfirmed master facts", t.surface)
            else:
                add(ERROR, "unsupported_technology", f"'{t.surface}' is not in the master CV (no confirmed skill or fact mentions it)", t.surface)

        # years of experience
        claims = find_years_claims(s)
        skip_spans = [(c.start, c.end) for c in claims] + [(t.start, t.end) for t in terms]
        for idx, c in enumerate(claims):
            # each claim owns the technologies between the previous and the next claim
            lo = claims[idx - 1].end if idx else 0
            hi = claims[idx + 1].start if idx + 1 < len(claims) else len(s)
            region = [t for t in terms if lo <= t.start < hi]
            out += self._years(c, sentence, scope, region, path, fact_id)

        # dates and numbers
        dates = find_dates(s)
        allowed_years = scope_numbers
        for a, b, year in dates:
            if str(year) not in allowed_years and year < ctx.today.year:
                if scope.is_global and str(year) in ctx.unconfirmed_numbers:
                    add(self.unconfirmed_severity, "unconfirmed_date", f"date '{s[a:b].strip()}' appears only in unconfirmed facts", s[a:b].strip())
                else:
                    add(ERROR, "unsupported_date", f"date '{s[a:b].strip()}' does not match any date in the referenced master fact", s[a:b].strip())
        skip_spans += [(a, b) for a, b, _ in dates]
        cefr_spans = [(m.start(), m.end()) for m in _CEFR_RE.finditer(s)]
        for n in find_numbers(s, skip_spans + cefr_spans):
            if n.value in scope_numbers or n.value in self.allowed_numbers:
                continue
            if re.fullmatch(r"(19|20)\d\d", n.value) and int(n.value) >= ctx.today.year:
                continue  # current or future year: availability, letter dates
            if scope.is_global and n.value in ctx.unconfirmed_numbers:
                add(self.unconfirmed_severity, "unconfirmed_number", f"'{n.surface}' appears only in unconfirmed master facts", n.surface)
            elif not scope.is_global and n.value in ctx.confirmed_numbers:
                add(ERROR, "unsupported_number", f"'{n.surface}' is not in the referenced master fact (it appears in another fact)", n.surface)
            else:
                add(ERROR, "unsupported_number", f"'{n.surface}' is not supported by the master CV", n.surface)

        # certificates
        cert_terms = find_certificate_terms(s)
        for term in cert_terms:
            if not scope.is_global and _contains_word(scope_text, term):
                continue
            if any(_contains_word(fold(f"{c.name} {c.issuer}"), term) or _contains_word(fold(term), c.name) for c in ctx.confirmed_certs):
                continue
            if any(_contains_word(fold(f"{c.name} {c.issuer}"), term) for c in ctx.unconfirmed_certs):
                add(self.unconfirmed_severity, "unconfirmed_certificate", f"certificate '{term}' is not confirmed in the master CV", term)
            else:
                add(ERROR, "unsupported_certificate", f"certificate '{term}' is not in the master CV", term)
        for c in ctx.unconfirmed_certs:
            if c.name and _contains_word(fold(s), c.name):
                add(self.unconfirmed_severity, "unconfirmed_certificate", f"certificate '{c.name}' is not confirmed in the master CV", c.name)
        word = _CERT_WORD_RE.search(s)
        if word and not cert_terms and len(s.split()) >= 3:
            named = any(c.name and _contains_word(fold(s), c.name) for c in ctx.master.certifications)
            in_scope = not scope.is_global and _CERT_WORD_RE.search(scope_text)
            if not named and not in_scope:
                if not ctx.confirmed_certs:
                    add(ERROR, "certificate_claim", f"'{word.group(0)}' suggests a certificate, but the master CV has no confirmed certifications", word.group(0))
                else:
                    add(WARNING, "certificate_claim", f"'{word.group(0)}' does not name a confirmed certification; check it", word.group(0))

        # language levels
        for lc in ctx.languages.find(s):
            lang = ctx.languages.master_langs.get(lc.language)
            if lang is None:
                add(ERROR, "unsupported_language", f"language '{lc.surface}' is not in the master CV", lc.surface)
                continue
            master_rank = L.CEFR_RANK.get(lang.level, 0)
            if not lang.confirmed:
                add(self.unconfirmed_severity, "unconfirmed_language", f"language '{lang.name}' is not confirmed in the master CV", lc.surface)
            if lc.level_rank > master_rank:
                add(ERROR, "language_level_inflated", f"'{lc.level_surface}' for {lang.name} is above the master CV level ({lang.level})", lc.level_surface)

        # seniority / role words
        for m in _SENIORITY_RE.finditer(s):
            word_ = m.group(1)
            if _contains_word(scope_text, word_) or _contains_word(ctx.confirmed_titles, word_):
                continue
            code = "seniority_claim" if scope.role in ("headline", "summary", "text", "label") else "role_claim"
            add(WARNING, code, f"'{word_}' is not in any confirmed job title; keep it only if the user confirms it", word_)

        # employers of other roles inside a fact-scoped rephrase
        if not scope.is_global:
            for exp in ctx.master.experience:
                if exp.id in scope.fact_ids or len(exp.org) < 3:
                    continue
                if _contains_word(fold(s), exp.org) and not _contains_word(scope_text, exp.org):
                    add(WARNING, "org_mismatch", f"mentions '{exp.org}', which belongs to another role", exp.org)

        # unknown technology-like terms (CamelCase, ACRONYMS, *.js)
        term_spans = [(t.start, t.end) for t in terms]
        letters = [ch for ch in s if ch.isalpha()]
        heading_like = bool(letters) and all(ch.isupper() for ch in letters)
        for m in ([] if heading_like else _TECHLIKE_RE.finditer(s)):
            tok = m.group(0)
            if tok.upper() in _ACRONYM_STOP or _CEFR_RE.fullmatch(tok) or any(a <= m.start() < b for a, b in term_spans):
                continue
            if any(tok in ct for ct in cert_terms) or _contains_word(scope_text, tok):
                continue
            if _contains_word(ctx.corpus_text, tok):
                if not scope.is_global:
                    add(WARNING, "term_moved", f"'{tok}' comes from another master fact, not the referenced one; check the attribution", tok)
                continue
            add(WARNING, "new_term", f"'{tok}' looks like a technology or name that the master CV does not mention", tok)

        out += self.risky_in(sentence, path, fact_id)
        return out

    def _years(self, c: YearsClaim, s: str, scope: Scope, terms: list[TermMatch], path: str, fact_id: str | None) -> list[Issue]:
        ctx = self.ctx
        out: list[Issue] = []
        if not scope.is_global and scope.duration_fact:
            months = len(ctx.evidence[scope.duration_fact].months) if scope.duration_fact in ctx.evidence else 0
            if months == 0:
                out.append(Issue(WARNING, "years_unverifiable", f"'{c.surface}' cannot be checked: the role/project has no dates", path, fact_id, s, c.surface))
            elif not years_supported(c, months):
                out.append(Issue(ERROR, "years_claim_unsupported", f"'{c.surface}' exceeds the duration of this role ({months / 12:.1f} years)", path, fact_id, s, c.surface))
            return out
        known = [t for t in terms if t.concept in ctx.confirmed_concepts]
        if not known:
            months = len(ctx.total_months)
            if not years_supported(c, months):
                out.append(Issue(ERROR, "years_claim_unsupported", f"'{c.surface}' exceeds confirmed experience in the master CV ({months / 12:.1f} years)", path, fact_id, s, c.surface))
            return out
        nearest = min(known, key=lambda t: (t.start < c.end, abs(t.start - c.end)))
        for t in known:
            months = ctx.months_for_concept(t.concept)
            if years_supported(c, months):
                continue
            sev = ERROR if t is nearest else WARNING
            out.append(Issue(sev, "years_claim_unsupported", f"'{c.surface}' with {ctx.label(t.concept)}: confirmed roles using it cover {months / 12:.1f} years", path, fact_id, s, c.surface))
        return out

    def risky_in(self, s: str, path: str = "", fact_id: str | None = None) -> list[Issue]:
        out = []
        folded = fold(s)
        for phrase, reason, severity in self.risky:
            if not _contains_word(folded, phrase):
                continue
            if phrase in ("expert in", "ekspert", "experte") and self._expert_confirmed(s):
                continue
            out.append(Issue(severity, "risky_phrase", f"'{phrase}': {reason}", path, fact_id, s, phrase))
        # "fluent"/"native" without a language next to them
        if not self.ctx.languages.find(s):
            if re.search(r"(?i)(?<![\w-])(fluent|fluently|biegł\w*|płynn\w*|fließend)(?![\w-])", s):
                non_native = [lg for lg in self.ctx.master.languages if lg.level != "native"]
                if any(L.CEFR_RANK.get(lg.level, 0) < 5 for lg in non_native):
                    out.append(Issue(WARNING, "risky_phrase", "'fluent' while a foreign language in the master CV is below C1; say the level instead", path, fact_id, s, "fluent"))
            if re.search(r"(?i)(?<![\w-])(native speaker|ojczyst\w*|muttersprach\w*)(?![\w-])", s):
                if not any(lg.level == "native" for lg in self.ctx.master.languages):
                    out.append(Issue(WARNING, "risky_phrase", "'native' but no language is native in the master CV", path, fact_id, s, "native"))
        return out

    def _expert_confirmed(self, s: str) -> bool:
        for t in self.ctx.lexicon.find(s):
            if t.concept.startswith("skill:"):
                skill = self.ctx.master.skill_by_id(t.concept.split(":", 1)[1])
                if skill and skill.confirmed and skill.level == "expert":
                    return True
        return False


def normalize_risky_phrases(user: Iterable | None, include_defaults: bool = True) -> list[tuple[str, str, str]]:
    """Accepts strings or dicts {phrase, reason?, severity?}; returns (phrase, reason, severity)."""
    out: list[tuple[str, str, str]] = []
    if include_defaults:
        out += [(p, r, WARNING) for p, r in L.RISKY_PHRASES]
    for item in user or ():
        if isinstance(item, str) and item.strip():
            out.append((fold(item), "on the user's list of phrases to avoid", WARNING))
        elif isinstance(item, dict) and str(item.get("phrase", "")).strip():
            sev = item.get("severity", WARNING)
            out.append((fold(str(item["phrase"])), str(item.get("reason") or "on the user's list of phrases to avoid"), sev if sev in (ERROR, WARNING, NEEDS_CONFIRMATION) else WARNING))
    seen, uniq = set(), []
    for p in out:
        if p[0] not in seen:
            seen.add(p[0])
            uniq.append(p)
    return uniq
