"""Offline fixtures for the job-board adapters and the liveness check.

No test may reach the network: ``urllib.request.urlopen`` is replaced by a function that
fails. HTTP is simulated with :class:`FakeWeb`, injected as ``fetch_json``/``fetch_text``
(or patched into ``ajs.sources.http`` for CLI tests). All companies and URLs are fictional.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from ajs.sources.http import BlockedError, FetchError, NotFoundError, Response, reset_run_state

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def fixture_json(name: str) -> Any:
    return json.loads(fixture_text(name))


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.request

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("tests must not use the network")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    reset_run_state()


class FakeWeb:
    """URL -> response map. Unknown URLs fail the test (no silent network fallbacks)."""

    def __init__(self) -> None:
        self.routes: dict[str, Response | Exception] = {}
        self.calls: list[str] = []

    def add_json(self, url: str, data: Any, status: int = 200) -> FakeWeb:
        self.routes[url] = Response(status, url, json.dumps(data).encode(), {"content-type": "application/json"})
        return self

    def add_page(self, url: str, body: str = "", status: int = 200, final_url: str | None = None, headers: dict[str, str] | None = None) -> FakeWeb:
        self.routes[url] = Response(status, final_url or url, body.encode("utf-8"), headers or {"content-type": "text/html; charset=utf-8"})
        return self

    def add_error(self, url: str, error: Exception) -> FakeWeb:
        self.routes[url] = error
        return self

    def _get(self, url: str) -> Response:
        self.calls.append(url)
        if url not in self.routes:
            raise AssertionError(f"unexpected request: {url}")
        route = self.routes[url]
        if isinstance(route, Exception):
            raise route
        return route

    def fetch_text(self, url: str, *, timeout: float = 20, accept: str = "") -> Response:
        return self._get(url)

    def fetch_json(self, url: str, *, timeout: float = 20) -> Any:
        resp = self._get(url)
        if resp.status in (401, 403):
            raise BlockedError(f"HTTP {resp.status}", url=url, status=resp.status)
        if resp.status in (404, 410):
            raise NotFoundError(f"HTTP {resp.status}", url=url, status=resp.status)
        if resp.status >= 400:
            raise FetchError(f"HTTP {resp.status}", url=url, status=resp.status)
        return resp.json()


@pytest.fixture
def web() -> FakeWeb:
    return FakeWeb()


@pytest.fixture
def patched_web(web: FakeWeb, monkeypatch: pytest.MonkeyPatch) -> FakeWeb:
    """The fake web as the default fetchers of ``ajs.sources.http`` (for CLI tests)."""
    import ajs.sources.http as http

    monkeypatch.setattr(http, "fetch_json", web.fetch_json)
    monkeypatch.setattr(http, "fetch_text", web.fetch_text)
    return web


@pytest.fixture
def fx() -> Any:
    """``fx.json(name)`` / ``fx.text(name)``: recorded fictional responses from ``fixtures/``."""

    class _Fixtures:
        json = staticmethod(fixture_json)
        text = staticmethod(fixture_text)

    return _Fixtures()
