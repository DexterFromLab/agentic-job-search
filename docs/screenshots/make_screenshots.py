"""Regenerate the dashboard screenshots from fictional demo data.

Usage (needs the optional browser module: `uv sync --extra browser`):
    uv run python docs/screenshots/make_screenshots.py

It loads the fictional `showcase` dataset into a temporary data home, starts the
dashboard on a free local port, captures a few pages and stops the server.
Nothing from your own data home is used.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PAGES = {
    "dashboard.png": "/",
    "offers.png": "/offers",
    "applications.png": "/applications",
    "approvals.png": "/approvals",
    "approval-detail.png": "/approvals/1",
    "cv.png": "/cv",
    "metrics.png": "/metrics",
}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def ajs(*args: str, env: dict[str, str]) -> None:
    subprocess.run([str(Path(sys.executable).parent / "ajs"), *args], cwd=REPO, env=env, check=True, capture_output=True)


def main() -> int:
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="ajs-shots-") as tmp:
        home = Path(tmp) / "home"
        env = {**os.environ, "AJS_HOME": str(home)}
        ajs("demo", "load", "showcase", "--home", str(home), env=env)
        # In the story, Alex answers the open question about the Airflow fact ("yes, true"),
        # so the CV version passes its claim audit and can go into a package.
        ajs("cv", "confirm", "bw-airflow", "--evidence", "confirmed by the fictional candidate (demo)", env=env)
        ajs("cv", "audit", "1", env=env)
        # Seal the showcase draft (application 8, CV version 1, its rendered letter) so the
        # approval page has something to show. Approving stays a manual step in the browser.
        letter = home / "artifacts" / "letters" / "8" / "1" / "letter.md"
        ajs("apply", "prepare", "8", "--cv-version", "1", "--letter", str(letter), env=env)
        port = free_port()
        ajs("dashboard", "start", "--port", str(port), env=env)
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(50):
                try:
                    urllib.request.urlopen(base + "/", timeout=1)
                    break
                except OSError:
                    time.sleep(0.2)
            with sync_playwright() as p:
                browser = p.chromium.launch()
                page = browser.new_page(viewport={"width": 1360, "height": 900}, device_scale_factor=1)
                for name, path in PAGES.items():
                    page.goto(base + path)
                    page.wait_for_load_state("networkidle")
                    page.screenshot(path=str(HERE / name), full_page=False)
                    print("saved", HERE / name)
                browser.close()
        finally:
            ajs("dashboard", "stop", env=env)
    return 0


if __name__ == "__main__":
    sys.exit(main())
