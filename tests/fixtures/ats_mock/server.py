"""A tiny fictional application-tracking system for the browser tests.

Serves the static pages of this folder and records every form POST so the tests
can check what would have reached the employer. Pages (all invented, "Acme Robotics"):

* simple.html - plain form with traps: cookie banner, social-login button, off-screen
  honeypot, photo field, referrer field, pre-ticked optional consent, newsletter form
* multistep.html - two steps (``?extra=1`` adds a new consent on step 2)
* combobox.html - application dialog with a selectize-like list; Escape closes the dialog
* masked-phone.html - phone input mask that cuts pasted values
* upload.html - hidden file input under a drop zone, photo and letter fields
* consents.html - required, optional, pre-ticked marketing, "select all", AI-screening choice
* unknown-question.html - unknown required question and a required field without a label
* captcha.html - visible captcha frame; login.html - sign-in wall
* injection.html - text addressed to an AI assistant
* ambiguous.html - result page without a confirmation; false-success.html - "thank you"
  over a still-filled form; validation.html - validation error after the click
* dashboard-redirect.html - tries to open the dashboard approval page
* success.html - confirmation page
"""

from __future__ import annotations

import hashlib
import re
import threading
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
PAGE_RE = re.compile(r"^/([a-z0-9-]+\.html)$")
RESULT_PAGES = {"ambiguous": "/ambiguous-result.html", "newsletter": "/simple.html", "login": "/login.html"}


def parse_multipart(content_type: str, body: bytes) -> tuple[dict[str, list[str]], dict[str, dict[str, Any]]]:
    fields: dict[str, list[str]] = {}
    files: dict[str, dict[str, Any]] = {}
    if "multipart/form-data" not in content_type:
        from urllib.parse import parse_qs

        return {k: v for k, v in parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True).items()}, files
    message = BytesParser(policy=HTTP).parsebytes(b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + body)
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if filename is not None:
            if payload or filename:
                files[name] = {"filename": filename, "size": len(payload), "sha256": hashlib.sha256(payload).hexdigest()}
        else:
            fields.setdefault(name, []).append(payload.decode("utf-8", "replace"))
    return fields, files


class Handler(BaseHTTPRequestHandler):
    server: "MockServer"

    def log_message(self, *_args: Any) -> None:  # quiet test output
        pass

    def do_GET(self) -> None:  # noqa: N802
        match = PAGE_RE.match(urlsplit(self.path).path)
        page = ROOT / match.group(1) if match else None
        if page is None or not page.is_file():
            self.send_error(404)
            return
        data = page.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:  # noqa: N802
        path = urlsplit(self.path).path
        if not path.startswith("/submit/"):
            self.send_error(404)
            return
        form = path.rsplit("/", 1)[-1]
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        fields, files = parse_multipart(self.headers.get("Content-Type", ""), body)
        self.server.submissions.append({"form": form, "fields": fields, "files": files})
        self.send_response(303)
        self.send_header("Location", RESULT_PAGES.get(form, f"/success.html?form={form}"))
        self.send_header("Content-Length", "0")
        self.end_headers()


class MockServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.submissions: list[dict[str, Any]] = []
        self._thread: threading.Thread | None = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"

    def url(self, page: str) -> str:
        return f"{self.base_url}/{page.lstrip('/')}"

    def posts(self, form: str) -> list[dict[str, Any]]:
        return [s for s in self.submissions if s["form"] == form]

    def start(self) -> "MockServer":
        self._thread = threading.Thread(target=self.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self.shutdown()
        self.server_close()
