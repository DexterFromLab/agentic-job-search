"""The automation browser: a persistent Chromium profile, one work tab, no way to the dashboard.

* Profile: ``$AJS_HOME/browser-profile`` (the user logs in there themselves when a
  site needs it; the agent never types passwords and never reads this folder).
* Headed by default, so the user sees what happens. ``AJS_BROWSER_HEADLESS=1``
  runs without a window (tests, CI).
* One work tab: the page the persistent context opens with. No extra tabs are
  created (``new_page`` gives the window focus) and the window is never raised.
  Pages that the site opens by itself are closed.
* The dashboard origin and ``/approvals`` / ``/settings`` pages are refused for
  navigation and every request to them is aborted, so neither a redirect nor a
  link on a hostile page can reach the approval form.
* A pid file (``run/browser.json``) marks a window that is still open for the user
  (``ajs apply fill``); other browser commands refuse to start until it is closed,
  so a form waiting for the user is never reused by another command.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..config import DataPaths
from ..services.packages import is_dashboard_url
from . import BrowserUnavailable, playwright_available

if TYPE_CHECKING:
    from playwright.sync_api import BrowserContext, Page

LAUNCH_ARGS = [
    "--no-first-run",
    "--no-default-browser-check",
    # A covered or minimised window must keep rendering, or screenshots and clicks hang.
    "--disable-backgrounding-occluded-windows",
    "--disable-renderer-backgrounding",
    "--disable-background-timer-throttling",
]
PIDFILE = "browser.json"
WORKER_MARKER = "ajs.automation"


class NavigationRefused(RuntimeError):
    """A navigation to the dashboard or to a non-web address was refused."""


class BrowserBusy(RuntimeError):
    """Another browser window of this module is still open."""


def headless_default() -> bool:
    return os.environ.get("AJS_BROWSER_HEADLESS", "").strip().lower() in ("1", "true", "yes")


# --------------------------------------------------------------------------- one window at a time


def pidfile(paths: DataPaths) -> Path:
    return paths.run_dir / PIDFILE


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except (OSError, ValueError):
        return False
    cmd = Path(f"/proc/{pid}/cmdline")
    if cmd.exists():
        try:
            return b"ajs" in cmd.read_bytes()
        except OSError:
            return True
    return True


def busy(paths: DataPaths) -> dict[str, Any] | None:
    """The open window's record (command, application, pid) or None."""
    try:
        info = json.loads(pidfile(paths).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if isinstance(info.get("pid"), int) and _alive(info["pid"]) and info["pid"] != os.getpid():
        return info
    with contextlib.suppress(OSError):
        pidfile(paths).unlink()
    return None


def _profile_locked(profile: Path) -> bool:
    lock = profile / "SingletonLock"
    try:
        target = os.readlink(lock)
    except OSError:
        return False
    pid_text = target.rsplit("-", 1)[-1]
    if not pid_text.isdigit():
        return True
    try:
        os.kill(int(pid_text), 0)
    except OSError:
        return False
    return True


# --------------------------------------------------------------------------- session


class BrowserSession:
    """One Chromium window, one work tab. Use :func:`open_browser`."""

    def __init__(self, paths: DataPaths, context: "BrowserContext", page: "Page") -> None:
        self.paths = paths
        self.context = context
        self.page = page
        self.blocked_requests: list[str] = []
        self.closed_popups: list[str] = []

    def goto(self, url: str, *, wait_ms: int = 1500, timeout_ms: int = 45_000) -> None:
        check_navigation(url, self.paths)
        self.page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
        if wait_ms:
            self.page.wait_for_timeout(wait_ms)
        if is_dashboard_url(self.page.url, self.paths):
            raise NavigationRefused("The page redirected to the dashboard; stopped.")
        if is_manual_only_url(self.page.url):
            raise NavigationRefused("The page redirected to a professional network (LinkedIn, XING); stopped.")

    def screenshot(self, path: Path, *, full_page: bool = True) -> Path | None:
        from playwright.sync_api import Error as PlaywrightError

        path.parent.mkdir(parents=True, exist_ok=True)
        try:  # a covered window may not deliver a frame; never block a command on a screenshot
            self.page.screenshot(path=str(path), full_page=full_page, timeout=10_000)
        except PlaywrightError as error:
            print(f"warning: screenshot skipped ({str(error).splitlines()[0][:90]})", file=sys.stderr)
            return None
        return path


def check_navigation(url: str, paths: DataPaths | None) -> None:
    text = (url or "").strip()
    if not text.lower().startswith(("http://", "https://")):
        raise NavigationRefused(f"Only web pages (http/https) can be opened, not '{text[:60]}'.")
    if is_dashboard_url(text, paths):
        raise NavigationRefused("The automation browser never opens the dashboard or approval pages.")
    if is_manual_only_url(text):
        raise NavigationRefused(
            "Professional networks (LinkedIn, XING) forbid automated use: the user applies there in their own browser."
        )


def is_manual_only_url(url: str) -> bool:
    """Sites whose terms forbid bots: never opened, filled or submitted by the automation browser."""
    from urllib.parse import urlsplit

    from ..sources.liveness import MANUAL_ONLY_HOSTS

    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    return any(host == h or host.endswith("." + h) for h in MANUAL_ONLY_HOSTS)


@contextlib.contextmanager
def open_browser(
    paths: DataPaths,
    *,
    headless: bool | None = None,
    purpose: str = "command",
    application_id: int | None = None,
    keep_pidfile: bool = False,
) -> Iterator[BrowserSession]:
    """Launch the persistent profile in a new window and yield the session (closed on exit)."""
    if not playwright_available():
        raise BrowserUnavailable("Playwright is not installed")
    other = busy(paths)
    if other is not None:
        raise BrowserBusy(
            f"A browser window from `ajs apply {other.get('purpose', 'fill')}` "
            f"(application {other.get('application_id')}) is still open for the user. "
            "Ask them to finish and close it first."
        )
    profile = paths.browser_profile_dir
    profile.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        os.chmod(profile, 0o700)
    if _profile_locked(profile):
        raise BrowserBusy("The automation browser profile is in use by another window. Close that window first.")
    from playwright.sync_api import Error as PlaywrightError
    from playwright.sync_api import sync_playwright

    headless = headless_default() if headless is None else headless
    pw = sync_playwright().start()
    context = None
    try:
        try:
            context = pw.chromium.launch_persistent_context(
                user_data_dir=str(profile),
                headless=headless,
                args=LAUNCH_ARGS,
                no_viewport=not headless,
                viewport={"width": 1280, "height": 900} if headless else None,
                accept_downloads=False,
            )
        except PlaywrightError as exc:
            message = str(exc).splitlines()[0]
            if "Executable doesn't exist" in str(exc) or "playwright install" in str(exc):
                raise BrowserUnavailable("The Chromium build for Playwright is missing (`uv run playwright install chromium`)") from exc
            raise BrowserBusy(f"The browser could not start: {message}") from exc
        session_holder: dict[str, BrowserSession] = {}

        def refuse(route: Any) -> None:
            session = session_holder.get("s")
            if session is not None:
                session.blocked_requests.append(route.request.url[:200])
            route.abort("blockedbyclient")

        context.route(lambda url: is_dashboard_url(url, paths), refuse)
        pages = context.pages
        if not pages:  # a fresh persistent context always opens one tab; never open another (focus)
            raise BrowserBusy("The browser started without a tab; close it and try again.")
        page = pages[0]
        for extra in pages[1:]:
            with contextlib.suppress(PlaywrightError):
                extra.close()
        session = BrowserSession(paths, context, page)
        session_holder["s"] = session

        def on_page(popup: "Page") -> None:  # sites that open their own tabs: keep working in ours
            session.closed_popups.append(popup.url[:200])
            with contextlib.suppress(PlaywrightError):
                popup.close()

        context.on("page", on_page)
        page.set_default_timeout(15_000)
        paths.run_dir.mkdir(parents=True, exist_ok=True)
        pidfile(paths).write_text(
            json.dumps({"pid": os.getpid(), "purpose": purpose, "application_id": application_id, "started_at": time.time()}),
            encoding="utf-8",
        )
        yield session
    finally:
        if not keep_pidfile:
            with contextlib.suppress(OSError):
                pidfile(paths).unlink()
        if context is not None:
            with contextlib.suppress(Exception):
                context.close()
        with contextlib.suppress(Exception):
            pw.stop()
