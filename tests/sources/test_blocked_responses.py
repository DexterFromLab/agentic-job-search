"""HTTP layer: refusals are final for the run, retries are small and only where invited (R1, R3)."""

from __future__ import annotations

import urllib.request

import pytest

from ajs.sources import http
from ajs.sources.http import BlockedError, FetchError, NotFoundError, Pacer, Response, request

URL = "https://boards.example.org/api/jobs"


class Opener:
    """Scripted responses for :func:`ajs.sources.http.request` (no network)."""

    def __init__(self, *responses: Response) -> None:
        self.responses = list(responses)
        self.calls = 0

    def __call__(self, url: str, accept: str, timeout: float) -> Response:
        self.calls += 1
        return self.responses.pop(0)


def resp(status: int, body: bytes = b"{}", headers: dict[str, str] | None = None) -> Response:
    return Response(status, URL, body, headers or {})


@pytest.fixture
def sleeps() -> list[float]:
    return []


def run(opener: Opener, sleeps: list[float]) -> Response:
    return request(URL, opener=opener, sleep=sleeps.append, pacer=Pacer(0))


@pytest.mark.parametrize("status", [401, 403])
def test_forbidden_is_blocked_and_never_retried(status, sleeps):
    opener = Opener(resp(status))
    with pytest.raises(BlockedError):
        run(opener, sleeps)
    assert opener.calls == 1 and sleeps == []
    # The host is not contacted again in this run, not even for another path.
    second = Opener(resp(200))
    with pytest.raises(BlockedError, match="not contacted again"):
        request("https://boards.example.org/other", opener=second, sleep=sleeps.append, pacer=Pacer(0))
    assert second.calls == 0


def test_429_honours_a_short_retry_after(sleeps):
    opener = Opener(resp(429, headers={"retry-after": "3"}), resp(200, b'{"jobs": []}'))
    assert run(opener, sleeps).status == 200
    assert sleeps == [3.0]


def test_429_that_persists_blocks_the_host(sleeps):
    opener = Opener(resp(429), resp(429), resp(429))
    with pytest.raises(BlockedError, match="429"):
        run(opener, sleeps)
    assert opener.calls == 3  # one request plus at most two retries
    assert "boards.example.org" in http.BLOCKED_HOSTS


def test_429_with_a_long_wait_is_not_retried(sleeps):
    opener = Opener(resp(429, headers={"retry-after": "3600"}))
    with pytest.raises(BlockedError):
        run(opener, sleeps)
    assert opener.calls == 1 and sleeps == []


def test_5xx_is_retried_with_backoff(sleeps):
    opener = Opener(resp(503), resp(502), resp(200))
    assert run(opener, sleeps).status == 200
    assert sleeps == [1.5, 3.0]


def test_5xx_that_persists_is_returned_not_blocked(sleeps):
    opener = Opener(resp(500), resp(500), resp(500))
    assert run(opener, sleeps).status == 500
    assert "boards.example.org" not in http.BLOCKED_HOSTS


def test_bot_challenge_is_blocked(sleeps):
    challenge = resp(200, b"<html><head><title>Just a moment...</title></head></html>")
    with pytest.raises(BlockedError, match="bot challenge"):
        run(Opener(challenge), sleeps)


def test_fetch_json_maps_statuses(monkeypatch):
    responses = {
        "https://a.example.org/404": resp(404),
        "https://b.example.org/html": resp(200, b"<html>not json</html>"),
        "https://c.example.org/ok": resp(200, b'{"jobs": [1]}'),
    }
    monkeypatch.setattr(http, "_open", lambda url, accept, timeout: responses[url])
    with pytest.raises(NotFoundError):
        http.fetch_json("https://a.example.org/404")
    with pytest.raises(FetchError, match="not JSON"):
        http.fetch_json("https://b.example.org/html")
    assert http.fetch_json("https://c.example.org/ok") == {"jobs": [1]}


def test_user_agent_names_the_project_and_nothing_personal(monkeypatch):
    seen = {}

    class FakeResponse:
        status = 200
        headers = {"Content-Type": "application/json"}

        def read(self, _limit):
            return b"{}"

        def geturl(self):
            return URL

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def fake_urlopen(req, timeout):
        seen["ua"] = req.get_header("User-agent")
        seen["headers"] = dict(req.header_items())
        return FakeResponse()

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    assert http._open(URL, http.ACCEPT_JSON, 5).status == 200
    assert seen["ua"] == "agentic-job-search (+https://github.com/DexterFromLab/agentic-job-search)"
    assert set(seen["headers"]) == {"User-agent", "Accept"}  # no cookies, no auth, no referer


def test_only_http_urls(monkeypatch):
    with pytest.raises(FetchError):
        http._open("file:///etc/passwd", http.ACCEPT_JSON, 5)


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1:8765/approvals/1", "http://localhost:8765/", "http://[::1]/", "http://10.0.0.5/jobs",
     "http://192.168.1.1/", "http://169.254.169.254/latest/meta-data", "http://printer.local/", "http://[::ffff:127.0.0.1]/"],
)
def test_local_addresses_are_refused(url):
    with pytest.raises(http.BlockedError):
        http._open(url, http.ACCEPT_JSON, 5)


def test_redirect_to_local_address_is_refused(monkeypatch):
    class FakeResp:
        status = 200
        headers = {}

        def geturl(self):
            return "http://127.0.0.1:8765/settings/autonomy"

        def read(self, n):
            return b"secret"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout: FakeResp())
    with pytest.raises(http.BlockedError):
        http._open("https://jobs.example.com/redirect", http.ACCEPT_JSON, 5)
