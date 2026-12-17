"""HTTP for public job-board APIs and job pages: polite, paced, no evasion.

Rules (methodology R1, R3):

- one honest User-Agent that names the project; no browser impersonation, no cookies, no login;
- at most one request per host every :data:`MIN_INTERVAL` seconds (one process, sequential);
- HTTP 5xx: a small number of retries with backoff; HTTP 429: retried only when the server
  asks for a short wait (``Retry-After`` up to :data:`RETRY_AFTER_CAP` seconds), then the
  host counts as blocked;
- HTTP 401/403, a bot challenge or a persistent 429 raise :class:`BlockedError` and the host is
  not contacted again in this process. Nothing here changes identity, switches endpoints,
  solves challenges or otherwise works around a refusal.

Only the standard library is used (``urllib``), so the runtime has no HTTP dependency.
Adapters and the liveness check receive :func:`fetch_json` / :func:`fetch_text` as
injectable functions, which keeps their parsing testable without a network.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import re
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Protocol
from urllib.parse import urlsplit

USER_AGENT = "agentic-job-search (+https://github.com/DexterFromLab/agentic-job-search)"
DEFAULT_TIMEOUT = 20
MIN_INTERVAL = 2.0  # seconds between two requests to the same host
MAX_RETRIES = 2
RETRY_AFTER_CAP = 30.0
MAX_BODY = 8 * 1024 * 1024

ACCEPT_JSON = "application/json"
ACCEPT_HTML = "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5"
ACCEPT_XML = "application/xml,text/xml;q=0.9,*/*;q=0.5"


class SourceError(Exception):
    """Base class: the source could not give a usable answer."""

    def __init__(self, message: str, *, url: str | None = None, status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.url = url
        self.status = status


class BlockedError(SourceError):
    """Access refused (401/403, persistent 429, bot challenge, login wall). Never work around it."""


class NotFoundError(SourceError):
    """HTTP 404 or 410: the board or the job does not exist (any more)."""


class FetchError(SourceError):
    """Network failure, server error or a response that cannot be read."""


@dataclass
class Response:
    status: int
    url: str  # final URL after redirects
    body: bytes
    headers: dict[str, str] = field(default_factory=dict)  # lower-case names

    def text(self) -> str:
        match = re.search(r"charset=([\w\-]+)", self.headers.get("content-type", ""), re.I)
        encoding = match.group(1) if match else "utf-8"
        try:
            return self.body.decode(encoding, errors="replace")
        except LookupError:
            return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.text())


class FetchJson(Protocol):
    def __call__(self, url: str, *, timeout: float = DEFAULT_TIMEOUT) -> Any: ...


class FetchText(Protocol):
    def __call__(self, url: str, *, timeout: float = DEFAULT_TIMEOUT, accept: str = ACCEPT_HTML) -> Response: ...


# ------------------------------------------------------------------ run state


class Pacer:
    """Keeps at least ``interval`` seconds between two requests to the same host."""

    def __init__(self, interval: float = MIN_INTERVAL) -> None:
        self.interval = interval
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()

    def wait(self, host: str, sleep: Callable[[float], None] = time.sleep) -> None:
        with self._lock:
            last = self._last.get(host)
            now = time.monotonic()
            delay = 0.0 if last is None else self.interval - (now - last)
            if delay > 0:
                sleep(delay)
            self._last[host] = time.monotonic()

    def reset(self) -> None:
        with self._lock:
            self._last.clear()


PACER = Pacer()
# Hosts that refused access in this process: host -> reason. They are not contacted again.
BLOCKED_HOSTS: dict[str, str] = {}
# Board listings already loaded in this run (liveness of several jobs on one board = one request).
RUN_CACHE: dict[str, Any] = {}


def reset_run_state() -> None:
    """Forget pacing, blocked hosts and cached listings (a new run; used by tests)."""
    PACER.reset()
    BLOCKED_HOSTS.clear()
    RUN_CACHE.clear()


# ------------------------------------------------------------- bot challenges

_CHALLENGE_MARKERS = (
    b"cf-chl-",
    b"/cdn-cgi/challenge-platform",
    b"_cf_chl_opt",
    b"captcha-delivery.com",
    b"px-captcha",
    b"perimeterx",
    b"datadome",
)
_CHALLENGE_TITLE = re.compile(
    rb"<title[^>]*>\s*(?:just a moment|attention required|access denied|are you a robot|"
    rb"verify you are human|security check|pardon our interruption|request rejected|bot verification)",
    re.I,
)


def looks_like_challenge(resp: Response) -> bool:
    """A bot challenge or an access-denied page (whatever the status code)."""
    head = resp.body[:200_000]
    if _CHALLENGE_TITLE.search(head):
        return True
    if resp.status in (403, 429, 503):
        lowered = head.lower()
        return any(marker in lowered for marker in _CHALLENGE_MARKERS)
    return False


# ---------------------------------------------------------------- requests


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def is_local_address(url: str) -> bool:
    """True for loopback, private, link-local and similar hosts written as an address or a local name.

    Job pages and boards are public; a URL that points at this computer or the local network (for example
    the dashboard at 127.0.0.1) comes from a mistake or from injected instructions. Host names are not
    resolved here, so a public name that resolves to a private address is not caught (no DNS lookups).
    """
    host = (urlsplit(url).hostname or "").strip("[]").lower().rstrip(".")
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if address.version == 6 and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return any(
        (address.is_loopback, address.is_private, address.is_link_local, address.is_reserved,
         address.is_multicast, address.is_unspecified)
    )


def _open(url: str, accept: str, timeout: float) -> Response:
    """One GET request. HTTP error statuses are returned, network failures raise FetchError."""
    if urlsplit(url).scheme not in ("http", "https"):
        raise FetchError(f"not an http(s) URL: {url[:80]}", url=url)
    if is_local_address(url):
        raise BlockedError("refusing to fetch a local or private network address", url=url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:  # noqa: S310 - scheme checked above
            final = resp.geturl() or url
            if is_local_address(final):
                raise BlockedError("the page redirected to a local or private network address", url=url)
            body = resp.read(MAX_BODY)
            headers = {k.lower(): v for k, v in resp.headers.items()}
            return Response(resp.status, final, body, headers)
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read(MAX_BODY) or b""
        except (OSError, http.client.HTTPException):
            body = b""
        headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        return Response(exc.code, exc.geturl() or url, body, headers)
    except urllib.error.URLError as exc:
        raise FetchError(f"could not connect: {exc.reason}", url=url) from exc
    except (TimeoutError, OSError, http.client.HTTPException, ValueError) as exc:
        raise FetchError(f"could not connect: {exc}", url=url) from exc


def _retry_after(resp: Response) -> float | None:
    raw = resp.headers.get("retry-after", "").strip()
    return float(raw) if raw.isdigit() else None


def request(
    url: str,
    *,
    accept: str = ACCEPT_JSON,
    timeout: float = DEFAULT_TIMEOUT,
    retries: int = MAX_RETRIES,
    sleep: Callable[[float], None] = time.sleep,
    pacer: Pacer | None = None,
    opener: Callable[[str, str, float], Response] | None = None,
) -> Response:
    """GET ``url`` politely. Returns the response for any status except a refusal.

    Raises :class:`BlockedError` on 401/403, a bot challenge or a 429 that persists, and
    :class:`FetchError` when the host cannot be reached.
    """
    host = host_of(url)
    if host in BLOCKED_HOSTS:
        raise BlockedError(f"{host} refused access earlier in this run ({BLOCKED_HOSTS[host]}); not contacted again", url=url)
    pacer = pacer or PACER
    opener = opener or _open
    attempt = 0
    while True:
        pacer.wait(host, sleep)
        resp = opener(url, accept, timeout)
        if resp.status in (401, 403) or looks_like_challenge(resp):
            reason = "bot challenge" if looks_like_challenge(resp) else f"HTTP {resp.status}"
            BLOCKED_HOSTS[host] = reason
            raise BlockedError(f"{host} refused access ({reason})", url=url, status=resp.status)
        if resp.status == 429:
            wait = _retry_after(resp)
            if attempt < retries and (wait is None or wait <= RETRY_AFTER_CAP):
                sleep(wait if wait is not None else 2.0 * (attempt + 1))
                attempt += 1
                continue
            BLOCKED_HOSTS[host] = "HTTP 429 rate limit"
            raise BlockedError(f"{host} is rate limiting (HTTP 429); stopped for this run", url=url, status=429)
        if resp.status >= 500 and attempt < retries:
            sleep(1.5 * 2**attempt)
            attempt += 1
            continue
        return resp


def fetch_json(url: str, *, timeout: float = DEFAULT_TIMEOUT) -> Any:
    """JSON document at ``url``; raises NotFoundError (404/410), FetchError, BlockedError."""
    resp = request(url, accept=ACCEPT_JSON, timeout=timeout)
    if resp.status in (404, 410):
        raise NotFoundError(f"HTTP {resp.status}", url=url, status=resp.status)
    if resp.status >= 400:
        raise FetchError(f"HTTP {resp.status}", url=url, status=resp.status)
    try:
        return resp.json()
    except ValueError as exc:
        raise FetchError("the response is not JSON", url=url, status=resp.status) from exc


def fetch_text(url: str, *, timeout: float = DEFAULT_TIMEOUT, accept: str = ACCEPT_HTML) -> Response:
    """Page or XML document at ``url`` with its status (404 etc. are returned, not raised)."""
    return request(url, accept=accept, timeout=timeout)
