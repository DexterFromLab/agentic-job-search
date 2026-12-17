"""Optional browser module: inspect application forms, fill them, and send approved packages.

Needs the optional extra ``browser`` (Playwright + a Chromium build). Without it,
every browser command exits with code 1 and tells the user to open the form
themselves; the rest of ``ajs apply`` (prepare, status, mark-sent) works.

Safety rules enforced here (details and rule ids in docs/approval-gate.md):

* one browser window with one work tab per command, never the user's active tab,
  never raised or focused after start (no ``bring_to_front``, no extra tabs);
* the dashboard origin and approval pages are unreachable from this browser;
* fields are addressed by their label, never by position; no Escape key;
* captchas, logins, account creation, unknown required questions, new consents
  and upload mismatches stop the run and are reported to the user;
* the only code that clicks a button which moves a form forward is
  ``submit._guarded_click``, reachable only from ``submit.guarded_submit`` after
  the approval was consumed. ``ajs apply inspect`` and ``ajs apply fill`` never
  click such a button.
"""

from __future__ import annotations

import importlib.util

INSTALL_HINT = (
    "optional browser module not installed — prepare the package and open the link yourself: {url}\n"
    "(to let the assistant fill forms, the user can install it: `uv sync --extra browser` and "
    "`uv run playwright install chromium`)"
)


def playwright_available() -> bool:
    try:
        return importlib.util.find_spec("playwright") is not None and importlib.util.find_spec("playwright.sync_api") is not None
    except (ImportError, ValueError):
        return False


class BrowserUnavailable(RuntimeError):
    """Playwright or its Chromium build is missing."""
