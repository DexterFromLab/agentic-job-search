"""Packages: copy-and-seal, hashing, supersede, verify, answers policy (N1, R28, R44)."""

from __future__ import annotations

import json
import os
import stat

import pytest

from gate_helpers import prepare, sha256, tiny_pdf, write_answers

ANSWERS = [
    {"question": "Notice period", "answer": "1 month", "source": "standard_answers", "required": True},
    {"question": "Why do you want to join us?", "answer": "I like building warehouse robots.", "source": "agent_draft",
     "confirmed": True, "required": False},
    {"question": "I agree to the processing of my personal data for this recruitment", "kind": "consent",
     "consent": "required", "answer": True, "source": "policy", "required": True},
]


def _package(session, package_id):
    from ajs.models import ApplicationPackage

    session.expire_all()
    return session.get(ApplicationPackage, package_id)


def test_prepare_copies_seals_and_asks_in_the_dashboard(ahome, session, make_app, tmp_path):
    from ajs.models import Decision
    from ajs.services.packages import compute_package_hash, package_dir, package_file

    ids = make_app()
    letter = tmp_path / "letter.md"
    letter.write_text("Dear Acme Robotics team,\n\nI would like to apply.\n", encoding="utf-8")
    answers = write_answers(tmp_path, ANSWERS)
    result = prepare(ahome, ids["app"], ids["cv"], letter_path=letter, answers_path=answers)

    package = _package(session, result["package_id"])
    folder = package_dir(ahome, package)
    assert folder == ahome.artifacts_dir / "applications" / str(ids["app"]) / "package-1"
    cv_copy = package_file(ahome, package, "cv")
    assert cv_copy.name == "Alex_Example_CV.pdf" and sha256(cv_copy) == sha256(ids["pdf"]) == package.cv_sha256
    assert sha256(package_file(ahome, package, "letter")) == package.letter_sha256 == sha256(letter)
    assert sha256(package_file(ahome, package, "answers")) == package.answers_sha256
    for child in folder.iterdir():
        assert not os.stat(child).st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH), child.name
    assert package.package_hash == compute_package_hash(
        application_id=ids["app"], offer_id=ids["offer"], cv_version_id=ids["cv"], cv_sha256=package.cv_sha256,
        letter_sha256=package.letter_sha256, answers_sha256=package.answers_sha256, target_url=package.target_url,
    )
    decision = session.get(Decision, result["decision_id"])
    assert decision.status == "pending"
    assert decision.question == "Review and approve application package #1 on the Approvals page"
    assert "127.0.0.1" not in (decision.context or "") and decision.options == ["Change something first", "Do not apply"]
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["package_hash"] == package.package_hash


def test_hash_is_canonical_and_sensitive_to_every_field():
    from ajs.services.packages import compute_package_hash

    base = dict(application_id=1, offer_id=2, cv_version_id=3, cv_sha256="a" * 64, letter_sha256=None,
                answers_sha256="b" * 64, target_url="https://jobs.example.com/acme/1")
    first = compute_package_hash(**base)
    assert first == compute_package_hash(**dict(reversed(list(base.items()))))
    for key, value in (("offer_id", 9), ("cv_sha256", "c" * 64), ("letter_sha256", "d" * 64),
                       ("answers_sha256", None), ("target_url", "https://jobs.example.com/acme/2")):
        assert compute_package_hash(**{**base, key: value}) != first, key


def test_same_input_is_unchanged_new_input_supersedes(ahome, session, make_app, tmp_path):
    from ajs.models import Decision

    ids = make_app()
    first = prepare(ahome, ids["app"], ids["cv"])
    again = prepare(ahome, ids["app"], ids["cv"])
    assert again["unchanged"] and again["package_id"] == first["package_id"]
    second = prepare(ahome, ids["app"], ids["cv"], target_url="https://jobs.example.com/acme/apply?step=1")
    assert second["number"] == 2 and not second["unchanged"]
    assert _package(session, first["package_id"]).superseded_at is not None
    assert session.get(Decision, first["decision_id"]).status != "pending"


def test_verify_detects_a_changed_file(ahome, session, make_app):
    from ajs.services.packages import package_file, verify_package

    ids = make_app()
    result = prepare(ahome, ids["app"], ids["cv"])
    package = _package(session, result["package_id"])
    assert verify_package(session, ahome, package).ok
    cv_copy = package_file(ahome, package, "cv")
    os.chmod(cv_copy, 0o644)
    cv_copy.write_bytes(tiny_pdf("Someone else"))
    check = verify_package(session, ahome, package)
    assert not check.ok and check.recomputed_hash != package.package_hash
    assert any("CV" in p or "cv" in p for p in check.problems)


def test_cv_changed_after_render_is_blocked(ahome, make_app, cli):
    ids = make_app()
    ids["pdf"].write_bytes(tiny_pdf("edited after the audit"))
    result = cli("apply", "prepare", str(ids["app"]), "--cv-version", str(ids["cv"]))
    assert result.code == 2, result.err
    assert "changed after it was rendered" in result.err


def test_unconfirmed_required_draft_is_refused_with_exit_2(ahome, make_app, cli, tmp_path):
    ids = make_app()
    items = [{"question": "Describe your experience with warehouse robots", "answer": "Five years.",
              "source": "agent_draft", "required": True}]
    path = write_answers(tmp_path, items)
    refused = cli("apply", "prepare", str(ids["app"]), "--cv-version", str(ids["cv"]), "--answers", str(path))
    assert refused.code == 2
    assert "drafted by the assistant and not confirmed" in refused.err
    items[0]["confirmed"] = True
    path = write_answers(tmp_path, items)
    accepted = cli("apply", "prepare", str(ids["app"]), "--cv-version", str(ids["cv"]), "--answers", str(path), "--json")
    assert accepted.code == 0, accepted.err
    assert accepted.json()["approval_url"].startswith("http://127.0.0.1:8765/approvals/")


@pytest.mark.parametrize(
    "item, message",
    [
        ({"question": "Notice period", "answer": None, "source": "user", "required": True}, "required question without an answer"),
        ({"question": "Keep my data for future recruitment", "kind": "consent", "consent": "optional", "answer": True,
          "source": "agent_draft"}, "policy says ask first"),
        ({"question": "I agree to the processing of my data", "kind": "consent", "consent": "required", "answer": False,
          "source": "policy", "required": True}, "requires this consent"),
    ],
)
def test_answers_policy(ahome, make_app, cli, tmp_path, item, message):
    ids = make_app()
    path = write_answers(tmp_path, [item])
    result = cli("apply", "prepare", str(ids["app"]), "--cv-version", str(ids["cv"]), "--answers", str(path))
    assert result.code == 2 and message in result.err


def test_answers_format_errors_exit_1(ahome, make_app, cli, tmp_path):
    ids = make_app()
    path = write_answers(tmp_path, [{"question": "Notice period", "answer": "1 month", "source": "guess", "colour": "red"}])
    result = cli("apply", "prepare", str(ids["app"]), "--cv-version", str(ids["cv"]), "--answers", str(path))
    assert result.code == 1
    assert "source must be one of" in result.err and "unknown key" in result.err


def test_target_url_to_the_dashboard_is_refused(ahome, make_app, cli):
    ids = make_app()
    for url in ("http://127.0.0.1:8765/approvals/1", "http://localhost:8765/", "http://127.0.0.1:9999/approvals/3"):
        result = cli("apply", "prepare", str(ids["app"]), "--cv-version", str(ids["cv"]), "--target-url", url)
        assert result.code == 2, url


def _rendered_letter(paths, app_id):
    """A letter as `ajs cv letter` leaves it (fictional): PDF, body and meta.json with hashes."""
    folder = paths.artifacts_dir / "letters" / str(app_id) / "1"
    folder.mkdir(parents=True)
    pdf, body = folder / "letter.pdf", folder / "body.md"
    pdf.write_bytes(tiny_pdf("Dear Acme Robotics team"))
    body.write_text("Dear Acme Robotics team,\n\nI would like to apply.\n", encoding="utf-8")
    meta = {"application_id": app_id, "number": 1, "language": "en", "files": {"pdf": str(pdf), "body": str(body)},
            "sha256": {"pdf": sha256(pdf), "body": sha256(body)}, "audit_status": "clean", "locked_at": None}
    (folder / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return pdf


def test_rendered_letter_is_linked_and_checked(ahome, session, make_app):
    from ajs.services.errors import PolicyBlocked

    ids = make_app()
    pdf = _rendered_letter(ahome, ids["app"])
    result = prepare(ahome, ids["app"], ids["cv"], letter_path=pdf)
    package = _package(session, result["package_id"])
    assert package.letter_path == str(pdf)
    assert package.answers["package"]["letter_number"] == 1
    pdf.write_bytes(tiny_pdf("edited by hand"))
    with pytest.raises(PolicyBlocked, match="changed after it was rendered"):
        prepare(ahome, ids["app"], ids["cv"], letter_path=pdf)


def test_mark_sent_locks_the_sent_cv_and_letter(ahome, session, make_app, cli):
    from ajs.models import CvVersion

    ids = make_app()
    pdf = _rendered_letter(ahome, ids["app"])
    prepare(ahome, ids["app"], ids["cv"], letter_path=pdf)
    result = cli("apply", "mark-sent", str(ids["app"]), "--user-reported", "I sent it on the employer's site today", "--json")
    assert result.code == 0, result.err
    assert result.json()["locked"] == {"cv_version_id": ids["cv"], "letter_number": 1}
    session.expire_all()
    assert session.get(CvVersion, ids["cv"]).locked_at is not None
    meta = json.loads((pdf.parent / "meta.json").read_text(encoding="utf-8"))
    assert meta["locked_at"]
