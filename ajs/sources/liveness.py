"""Is a job offer still open? Evidence-based, conservative classification.

Order of evidence (methodology R4, R5):

1. The URL belongs to a supported public job board (Greenhouse, Lever, Ashby, Workable,
   SmartRecruiters, Recruitee, Personio): ask the board's API. The job's own system is
   the authority; an aggregator's "active until" date is not evidence.
2. Otherwise load the page: 404/410 -> expired; 401/403/429, a bot challenge or a login
   page -> blocked; 5xx or a network error -> unknown.
3. On a page that loads, a "position closed" phrase (English, Polish, German) counts only
   when it stands in a prominent place (title, main headings, an alert or notice box,
   meta title/description) or when the page clearly does not show the job title.
   Footers, navigation, sidebars, "similar jobs" blocks and hidden elements are ignored,
   and a phrase in a conditional or "other roles" sentence never counts.
4. ``live`` needs positive evidence: the job's board lists it, or the page shows the
   job title and no closed notice. Anything less is ``unknown``: unknown is better than wrong.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from . import ADAPTERS, http, match_url
from .base import LiveResult
from .http import BlockedError, Response, SourceError, looks_like_challenge
from .pagetext import PageView, parse_page

MIN_TEXT = 200  # characters of visible body text below which a page is treated as script-rendered
PROMINENT_CHARS = 400  # alert boxes can wrap a lot; only their beginning counts as prominent
# Professional networks: their pages are opened by the user only, never fetched automatically.
MANUAL_ONLY_SOURCES = {"linkedin"}
MANUAL_ONLY_HOSTS = ("linkedin.com", "xing.com")


def is_manual_only_url(url: str) -> bool:
    """Professional networks whose terms forbid bots: never fetched, opened, filled or submitted automatically."""
    host = (urlsplit(url or "").hostname or "").lower().rstrip(".")
    return any(host == h or host.endswith("." + h) for h in MANUAL_ONLY_HOSTS)

_NOUN_EN = r"(?:job|position|role|vacancy|posting|job posting|job ad|job advert|opening|opportunity|listing|requisition)"
_NOUN_PL = r"(?:oferta(?: pracy)?|ogłoszenie|rekrutacja|nabór)"
_NOUN_DE = r"(?:stelle|stellenanzeige|stellenausschreibung|ausschreibung|position|anzeige|stellenangebot|vakanz)"

# Phrases that state the job is closed. Matched on lower-cased text with collapsed spaces.
CLOSED_PHRASES: list[re.Pattern[str]] = [
    re.compile(p)
    for p in (
        # English
        r"\bno longer (?:accepting|taking|receiving|considering) (?:new )?(?:applications|applicants|candidates|cvs|resumes)\b",
        rf"\b(?:this|the|that) {_NOUN_EN} (?:is |has )?no longer (?:available|active|open|online|exists?|listed|accepting applications)\b",
        rf"\b{_NOUN_EN} (?:is|has been|was|has) (?:now )?(?:closed|filled|expired|removed|deactivated|archived|taken down|unpublished)\b",
        r"\bapplications? (?:are|is|have been|has been) (?:now )?closed\b",
        r"\bapplications? closed\b",
        r"\b(?:the )?(?:application )?(?:deadline|closing date) (?:has|for applications has) (?:now )?passed\b",
        rf"\b{_NOUN_EN} you(?: are|'re) looking for (?:is no longer available|no longer exists|has been (?:removed|closed|filled)|could not be found|was not found|is not available)\b",
        rf"\bwe(?:'re| are) no longer (?:hiring|recruiting|accepting applications) for this {_NOUN_EN}\b",
        rf"\bthis {_NOUN_EN} (?:has )?expired\b",
        # Polish
        r"\b(?:oferta|ogłoszenie) (?:pracy )?(?:jest )?(?:już )?nieaktualn[ae]\b",
        r"\b(?:oferta|ogłoszenie) (?:pracy )?(?:wygasł[oa]|został[oa] (?:zamknięt[ea]|zakończon[ea]|usunięt[ea]|wycofan[ea])|jest zamknięt[ea])\b",
        r"\b(?:oferta|ogłoszenie) (?:pracy )?nie jest już (?:aktualn[ea]|dostępn[ea]|aktywn[ea])\b",
        r"\b(?:oferta|ogłoszenie) (?:pracy )?nie istnieje\b",
        r"\brekrutacja (?:na to stanowisko )?(?:została |jest )?(?:już )?(?:zakończona|zamknięta)\b",
        r"\brekrutacja (?:się )?zakończyła\b",
        r"\bnabór (?:został |jest )?(?:już )?(?:zakończony|zamknięty)\b",
        r"\bnie przyjmujemy już (?:zgłoszeń|aplikacji|cv|kandydatur)\b",
        r"\bstanowisko (?:zostało )?(?:już )?obsadzone\b",
        # German
        rf"\b(?:diese |die )?{_NOUN_DE} (?:ist|wurde) (?:bereits |leider )*(?:besetzt|vergeben)\b",
        rf"\b(?:diese |die )?{_NOUN_DE} ist (?:leider |bereits )*nicht mehr (?:verfügbar|aktiv|online|ausgeschrieben|vakant|aktuell|gültig|zu besetzen)\b",
        rf"\b{_NOUN_DE} ist (?:leider |bereits )*(?:abgelaufen|beendet|geschlossen|deaktiviert)\b",
        r"\bbewerbungsfrist ist (?:bereits |leider )*(?:abgelaufen|vorbei|beendet)\b",
        r"\bkeine (?:weiteren )?bewerbungen mehr\b",
        r"\bnehmen keine (?:weiteren |neuen )?bewerbungen\b",
    )
]

# Weak signals: count only in a prominent place (title, heading, alert box).
PROMINENT_ONLY_PHRASES: list[re.Pattern[str]] = [
    re.compile(p)
    for p in (
        r"\b(?:page|job|position|posting|vacancy) not found\b",
        r"\bthis page (?:does not|doesn't) exist\b",
        rf"\b{_NOUN_EN} (?:closed|expired|filled|unavailable)\b",
        r"^\s*(?:error )?404\b",
        r"\b(?:seite|stelle|stellenanzeige) (?:wurde )?nicht gefunden\b",
        r"\bnie znaleziono (?:strony|oferty|ogłoszenia)\b",
        r"\bstrona nie (?:istnieje|została znaleziona)\b",
    )
]

# Words that turn a phrase into a conditional or a statement about other jobs.
_CONTEXT_EXCLUDE = re.compile(
    r"\b(?:other|others|similar|some|if|when|once|unless|whether|after|until|before|will|may|might|"
    r"inne|innych|innej|inny|podobne|jeśli|jeżeli|gdy|kiedy|zanim|"
    r"andere|anderen|anderer|ähnliche|falls|wenn|sobald|nachdem|bevor|wird)\b"
)
_SENTENCE_END = re.compile(r"[.!?;\n|•]")
_LOGIN_PATH = re.compile(r"/(?:login|log-in|signin|sign-in|sign_in|auth|sso|account/login|users/sign_in)(?:/|$|\?)", re.I)


def _normalize(text: str) -> str:
    text = text.replace("’", "'").replace(" ", " ")
    return re.sub(r"[ \t]+", " ", text.lower())


def find_closed_phrase(text: str, *, prominent: bool = False) -> str | None:
    """The first closed phrase in ``text`` whose sentence is not conditional or about other jobs."""
    if not text:
        return None
    low = _normalize(text)
    patterns = CLOSED_PHRASES + (PROMINENT_ONLY_PHRASES if prominent else [])
    for pattern in patterns:
        for match in pattern.finditer(low):
            start = max(low.rfind(c, 0, match.start()) for c in ".!?;\n|•") + 1
            start = max(start, match.start() - 100)
            tail = _SENTENCE_END.search(low, match.end())
            end = min(tail.start() if tail else len(low), match.end() + 100)
            context = low[start : match.start()] + " " + low[match.end() : end]
            if _CONTEXT_EXCLUDE.search(context):
                continue
            return match.group(0).strip()
    return None


def _title_key(text: str) -> str:
    from ..services.offers import normalize_title

    return normalize_title(text)


def title_shown(title: str | None, view: PageView) -> bool | None:
    """Does the page show the job title? ``None`` when no title was given."""
    if not title or not title.strip():
        return None
    wanted = _title_key(title)
    if not wanted:
        return None
    main = " ".join([view.title, *view.headings, *view.meta])
    haystack = f" {_title_key(main + ' ' + view.body)} "
    if f" {wanted} " in haystack:
        return True
    tokens = [t for t in wanted.split() if len(t) >= 3]
    heading_words = set(_title_key(main).split())
    return bool(tokens) and sum(t in heading_words for t in tokens) / len(tokens) >= 0.8


def _same_page(requested: str, final: str) -> bool:
    a, b = urlsplit(requested), urlsplit(final)
    return (a.hostname or "").lower() == (b.hostname or "").lower() and a.path.rstrip("/") == b.path.rstrip("/")


def classify_page(resp: Response, *, url: str, title: str | None = None) -> LiveResult:
    """Classify a loaded job page (see the module docstring for the rules)."""
    status = resp.status
    if status in (401, 403, 429) or looks_like_challenge(resp):
        reason = "a bot challenge" if looks_like_challenge(resp) else f"HTTP {status}"
        return LiveResult("blocked", f"the site refused access ({reason}); not worked around", status)
    if status in (404, 410):
        return LiveResult("expired", f"HTTP {status} at the job URL", status)
    if status >= 500:
        return LiveResult("unknown", f"server error (HTTP {status}); try again later", status)
    if not 200 <= status < 300:
        return LiveResult("unknown", f"unexpected HTTP {status}", status)
    moved = not _same_page(url, resp.url)
    if moved and _LOGIN_PATH.search(urlsplit(resp.url).path + "/"):
        return LiveResult("blocked", f"redirected to a login page ({resp.url[:100]}); the user can open it", status)

    view = parse_page(resp.text())
    shown = title_shown(title, view)
    for place, texts in (("page title", [view.title]), ("heading", view.headings), ("notice box", view.alerts), ("page summary", view.meta)):
        for text in texts:
            phrase = find_closed_phrase(text[:PROMINENT_CHARS], prominent=True)
            if phrase:
                return LiveResult("expired", f"the {place} says \"{phrase}\"", status)

    enough_text = len(view.body) >= MIN_TEXT
    phrase = find_closed_phrase(view.body)
    if phrase:
        if shown is False and enough_text:
            return LiveResult("expired", f"the page says \"{phrase}\" and does not show the job title", status)
        if shown:
            why = "but also shows the job title; check it in a browser"
        elif shown is None:
            why = "outside the heading; without the job title this is not counted"
        else:
            why = "but the page has almost no text without JavaScript; check it in a browser"
        return LiveResult("unknown", f"the page mentions \"{phrase}\" {why}", status)

    where = f" after a redirect to {resp.url[:100]}" if moved else ""
    if shown:
        return LiveResult("live", f"the page shows the job title and no closed notice{where}", status)
    if not enough_text:
        return LiveResult("unknown", f"the page has almost no text without JavaScript{where}; check it in a browser", status)
    if shown is False:
        return LiveResult("unknown", f"the page loads{where} but does not show the job title (moved or closed?)", status)
    return LiveResult("unknown", f"the page loads{where} with no closed notice; without the job title this is not proof", status)


def check(
    url: str | None,
    source: str | None = None,
    *,
    title: str | None = None,
    timeout: float = http.DEFAULT_TIMEOUT,
    fetch_json: http.FetchJson | None = None,
    fetch_text: http.FetchText | None = None,
) -> LiveResult:
    """Liveness of one job URL. ``title`` (the offer's title) makes page checks much more reliable."""
    if not url or not re.match(r"^https?://", url.strip(), re.I):
        return LiveResult("unknown", "no http(s) URL to check", None, "none")
    url = url.strip()
    host = (urlsplit(url).hostname or "").lower()
    if source in MANUAL_ONLY_SOURCES or any(host == h or host.endswith("." + h) for h in MANUAL_ONLY_HOSTS):
        return LiveResult("unknown", "professional-network page: not checked automatically; the user can open it", None, "none")
    ref = match_url(url)
    if ref is not None:
        result = ADAPTERS[ref.kind].check_job(ref, timeout=timeout, fetch_json=fetch_json, fetch_text=fetch_text)
        if result is not None:
            return result
    get = fetch_text or http.fetch_text
    try:
        resp = get(url, timeout=timeout)
    except BlockedError as exc:
        return LiveResult("blocked", f"the site refused access ({exc.message}); not worked around", exc.status)
    except SourceError as exc:
        return LiveResult("unknown", f"could not load the page: {exc.message}", exc.status)
    result = classify_page(resp, url=url, title=title)
    if ref is not None:
        result.evidence += f" ({ref.kind} board inconclusive, page checked)"
    elif source in ADAPTERS:
        result.evidence += f" (not a {source} board URL; page checked)"
    return result


def summarize(results: list[dict[str, Any]]) -> dict[str, int]:
    counts = {status: 0 for status in ("live", "expired", "blocked", "unknown")}
    for row in results:
        if row.get("status") in counts:
            counts[row["status"]] += 1
    return counts
