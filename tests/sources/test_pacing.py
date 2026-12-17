"""Pacing: one request per host every MIN_INTERVAL seconds; other hosts are not delayed (R3)."""

from __future__ import annotations

from ajs.sources import http
from ajs.sources.http import Pacer, Response, request


def test_same_host_waits_other_host_does_not():
    sleeps: list[float] = []
    pacer = Pacer(5.0)
    pacer.wait("a.example.org", sleeps.append)
    pacer.wait("b.example.org", sleeps.append)
    assert sleeps == []
    pacer.wait("a.example.org", sleeps.append)
    assert len(sleeps) == 1 and 4.5 < sleeps[0] <= 5.0


def test_request_uses_the_pacer():
    sleeps: list[float] = []
    pacer = Pacer(2.0)
    opener = lambda url, accept, timeout: Response(200, url, b"{}", {})  # noqa: E731
    request("https://a.example.org/1", opener=opener, sleep=sleeps.append, pacer=pacer)
    request("https://a.example.org/2", opener=opener, sleep=sleeps.append, pacer=pacer)
    assert len(sleeps) == 1 and sleeps[0] > 1.5


def test_default_interval_is_polite():
    assert http.MIN_INTERVAL >= 2.0
