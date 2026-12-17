"""Public job-board adapters and offer liveness checks.

Only documented, public, read-only job-board endpoints of applicant tracking systems
are supported. Each adapter module exposes:

- ``fetch(board_token, *, company_name=None, timeout=20, region=None, fetch_json=None, fetch_text=None)``
  -> offers in the input format of ``ajs offers add``;
- ``parse(data, *, board_token, ...)`` -> the same, from an already loaded response (offline tests);
- ``match_url(url)`` -> :class:`~ajs.sources.base.AtsRef` when a job URL belongs to that system;
- ``check_job(ref, ...)`` -> :class:`~ajs.sources.base.LiveResult` (``None`` = check the page instead).

Access refusals raise :class:`~ajs.sources.http.BlockedError`; they are reported, never worked around.
"""

from __future__ import annotations

from types import ModuleType
from typing import Any

from . import ashby, greenhouse, lever, personio, recruitee, smartrecruiters, workable
from .base import AtsRef, LiveResult
from .http import BlockedError, FetchError, NotFoundError, SourceError

ADAPTERS: dict[str, ModuleType] = {
    module.KIND: module for module in (greenhouse, lever, ashby, workable, smartrecruiters, recruitee, personio)
}
KINDS = tuple(ADAPTERS)

__all__ = [
    "ADAPTERS",
    "KINDS",
    "AtsRef",
    "BlockedError",
    "FetchError",
    "LiveResult",
    "NotFoundError",
    "SourceError",
    "describe",
    "fetch",
    "get_adapter",
    "match_url",
]


def get_adapter(kind: str) -> ModuleType:
    try:
        return ADAPTERS[kind.strip().lower()]
    except KeyError:
        raise ValueError(f"unknown source kind '{kind}' (supported: {', '.join(KINDS)})") from None


def fetch(kind: str, board_token: str, **kwargs: Any) -> list[dict[str, Any]]:
    return get_adapter(kind).fetch(board_token, **kwargs)


def match_url(url: str) -> AtsRef | None:
    """The public job board a job URL belongs to, if it is one of the supported systems."""
    for module in ADAPTERS.values():
        ref = module.match_url(url)
        if ref is not None:
            return ref
    return None


def describe() -> list[dict[str, Any]]:
    return [{"kind": kind, "label": module.LABEL, **module.NOTES} for kind, module in ADAPTERS.items()]
