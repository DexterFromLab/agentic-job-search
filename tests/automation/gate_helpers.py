"""Helpers for the approval gate tests (the tests play the user's part in the dashboard). Fictional data only."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
MOCK_DIR = REPO / "tests" / "fixtures" / "ats_mock"
MASTER_FIXTURE = REPO / "tests" / "cv" / "fixtures" / "master.yaml"
PHONE = "+00 123 456 789"
EMAIL = "alex@example.com"


def tiny_pdf(text: str) -> bytes:
    """A valid one-page PDF with ``text`` (ASCII), enough for uploads and hashing."""
    content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return out


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def set_autonomy_for_test(paths: Any, level: str) -> None:
    """Tests play the user here: only the dashboard may raise autonomy in the product."""
    from ajs.services.profile import set_autonomy

    set_autonomy(paths, level, via="dashboard")


def write_answers(folder: Path, items: list[dict[str, Any]], name: str = "answers.json") -> Path:
    path = folder / name
    path.write_text(json.dumps(items, indent=2), encoding="utf-8")
    return path


def prepare(paths: Any, app_id: int, cv_id: int, **kwargs: Any) -> Any:
    from ajs.db import open_session
    from ajs.services.packages import prepare_package

    with open_session(paths) as db:
        result = prepare_package(db, paths, app_id, cv_version_id=cv_id, **kwargs)
        db.commit()
        return result.to_dict()


def form_fields(html: str, action: str) -> dict[str, str]:
    """Hidden nonce and the confirmation code of the form posting to ``action``."""
    start = html.index(f'action="{action}"')
    end = html.index("</form>", start)
    part = html[start:end]
    nonce = re.search(r'name="nonce" value="([^"]+)"', part)
    code = re.search(r'class="approval-code">([A-Z0-9]+)<', part)
    return {"nonce": nonce.group(1) if nonce else "", "code": code.group(1) if code else ""}


def approve(client: Any, package_id: int, scope: str = "user_submits", *, origin: str = "http://testserver",
            code: str | None = None, reviewed: bool = True, html: str | None = None) -> Any:
    """What the user does in the dashboard: open the page, tick the box, type the code, click Approve."""
    page = html if html is not None else client.get(f"/approvals/{package_id}").text
    fields = form_fields(page, f"/approvals/{package_id}/approve")
    data = {"nonce": fields["nonce"], "code": fields["code"] if code is None else code, "scope": scope}
    if reviewed:
        data["reviewed"] = "yes"
    headers = {"Origin": origin} if origin else {}
    return client.post(f"/approvals/{package_id}/approve", data=data, headers=headers, follow_redirects=False)
