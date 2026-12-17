"""`ajs apply` without the optional browser module, and the answers template."""

from __future__ import annotations

import json

import pytest

from gate_helpers import prepare

HINT = "optional browser module not installed — prepare the package and open the link yourself: "


@pytest.fixture
def no_browser(monkeypatch):
    import ajs.automation

    monkeypatch.setattr(ajs.automation, "playwright_available", lambda: False)


def test_browser_commands_without_playwright_exit_1_with_the_link(ahome, make_app, cli, no_browser):
    ids = make_app()
    prepare(ahome, ids["app"], ids["cv"], target_url="https://jobs.example.com/acme/apply")
    for argv in (("apply", "inspect", "https://jobs.example.com/acme/apply"),
                 ("apply", "inspect", "--app", str(ids["app"])),
                 ("apply", "fill", str(ids["app"])),
                 ("apply", "submit", str(ids["app"]))):
        result = cli(*argv)
        assert result.code == 1, argv
        assert HINT + "https://jobs.example.com/acme/apply" in result.err, (argv, result.err)
    for argv in (("apply", "status", str(ids["app"])),
                 ("apply", "mark-sent", str(ids["app"]), "--user-reported", "sent it myself today")):
        assert cli(*argv).code == 0, argv


def test_fill_respects_autonomy_before_opening_a_window(ahome, make_app, cli, monkeypatch):
    import ajs.automation

    monkeypatch.setattr(ajs.automation, "playwright_available", lambda: True)
    ids = make_app()
    prepare(ahome, ids["app"], ids["cv"])
    result = cli("apply", "fill", str(ids["app"]))
    assert result.code == 2 and "does not fill forms" in result.err


def test_submit_gate_before_opening_a_window(ahome, make_app, cli, monkeypatch):
    import ajs.automation

    monkeypatch.setattr(ajs.automation, "playwright_available", lambda: True)
    ids = make_app()
    prepare(ahome, ids["app"], ids["cv"])
    result = cli("apply", "submit", str(ids["app"]))
    assert result.code == 2 and "approval gate is closed" in result.err


INSPECTED = {
    "url": "https://jobs.example.com/acme/apply",
    "form_found": True,
    "fields": [
        {"label": "First name *", "type": "text", "required": True, "role": "first_name"},
        {"label": "E-mail *", "type": "email", "required": True, "role": "email"},
        {"label": "Resume / CV *", "type": "file", "required": True, "role": "cv"},
        {"label": "Notice period *", "type": "select-one", "required": True, "options": ["Please select", "1 month"]},
        {"label": "Describe your experience with warehouse robots *", "type": "textarea", "required": True},
        {"label": "Who referred you?", "type": "text", "required": False, "role": "other_person"},
        {"label": "I agree to the processing of my personal data for the purpose of this recruitment. *",
         "type": "checkbox", "required": True, "role": "consent"},
        {"label": "Keep my data for future recruitment processes", "type": "checkbox", "required": False, "role": "consent"},
    ],
}


def test_answers_template_and_prepare_refusal(ahome, make_app, cli):
    ids = make_app()
    source = ahome.drafts_dir / "forms" / f"{ids['app']}.json"
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(json.dumps(INSPECTED), encoding="utf-8")
    result = cli("apply", "answers-template", "--app", str(ids["app"]), "--json")
    assert result.code == 0, result.err
    path = result.json()["path"]
    items = {i["question"]: i for i in json.loads(open(path, encoding="utf-8").read())}
    assert "First name" not in items and "Resume / CV" not in items  # identity and the CV come from the package
    assert items["Notice period"]["source"] == "agent_draft" and items["Notice period"]["required"]
    consent = items["I agree to the processing of my personal data for the purpose of this recruitment."]
    assert consent["answer"] is True and consent["consent"] == "required"
    assert items["Keep my data for future recruitment processes"]["answer"] is None  # policy "ask"
    assert "referrer" in items["Who referred you?"]["note"]
    refused = cli("apply", "prepare", str(ids["app"]), "--cv-version", str(ids["cv"]), "--answers", path)
    assert refused.code == 2
    assert cli("apply", "answers-template", "--app", str(ids["app"])).code == 1  # never overwrites silently
