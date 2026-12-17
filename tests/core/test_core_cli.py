"""CLI conventions: every command accepts --json; exit codes; help."""

import argparse

from ajs.cli import build_parser


def _leaves(parser, prefix=()):
    found = []
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, child in action.choices.items():
                found += _leaves(child, prefix + (name,))
    if not found and prefix:
        found.append((prefix, parser))
    return found


def test_every_command_accepts_json():
    leaves = _leaves(build_parser())
    assert len(leaves) > 40
    missing = [" ".join(p) for p, parser in leaves if "--json" not in parser._option_string_actions]
    assert missing == []


def test_core_commands_registered():
    names = {p[0] for p, _ in _leaves(build_parser())}
    assert {"doctor", "init", "status", "dashboard", "profile", "offers", "companies", "eval", "plan", "apps", "inbox",
            "interviews", "decisions", "rules", "session", "db", "validate", "salary", "demo"} <= names


def test_help_and_group_without_action(cli):
    assert cli().code == 0
    result = cli("offers")
    assert result.code == 1
    assert "add" in result.out


def test_json_error_output(home, cli):
    result = cli("offers", "show", "999", "--json")
    assert result.code == 1
    assert result.json() == {"ok": False, "error": "Offer 999 does not exist", "details": [], "exit_code": 1} or \
        result.json()["error"].startswith("Offer 999")


def test_demo_load_requires_home(home, cli):
    result = cli("demo", "load", "developer")
    assert result.code == 1
    assert "--home is required" in result.err


def test_salary_normalize(home, cli):
    result = cli("salary", "normalize", "--amount", "100", "--period", "hour", "--currency", "USD", "--json")
    assert result.code == 0, result.err
    data = result.json()
    assert data["monthly"] == round(100 * 168 * 0.9, 2)
    assert data["monthly_currency"] == "EUR"
    missing = cli("salary", "normalize", "--amount", "100", "--currency", "CHF")
    assert missing.code == 1
    assert "fx_rates" in missing.err


def test_decision_options_repeatable_or_json(home, cli):
    repeated = cli("decisions", "add", "--question", "Which CV?", "--option", "Robotics", "--options", "Backend", "--json").json()
    assert repeated["options"] == ["Robotics", "Backend"]
    as_json = cli("decisions", "add", "--question", "Apply now?", "--options", '["Yes", "No, wait"]', "--rationale", "deadline", "--entity-type", "offer", "--entity-id", "3", "--json").json()
    assert as_json["options"] == ["Yes", "No, wait"] and as_json["entity_type"] == "offer" and as_json["entity_id"] == 3
    assert cli("decisions", "add", "--question", "x", "--options", "[1, 2]").code == 1
    assert cli("decisions", "add", "--question", "x", "--options", "[broken").code == 1


def test_documented_flags(cli, capsys):
    def help_text(*command):
        result = cli(*command, "--help")
        assert result.code == 0
        return result.out

    assert "--open ITEM" in help_text("session", "note")
    rules = help_text("rules", "add")
    assert "--origin" in rules and "--review-at" in rules
    apps = help_text("apps", "update")
    assert "--next-action" in apps and "--next-action-at" in apps
    decisions = help_text("decisions", "add")
    for flag in ("--question", "--options", "--recommendation", "--rationale", "--entity-type", "--entity-id"):
        assert flag in decisions
    assert "user_exception" in help_text("offers", "update")
    assert "user_exception" in help_text("plan", "build")
    assert "--provider" in help_text("inbox", "checked")
    assert "--kind" in help_text("log", "add")
    assert "drafts/evaluations" in help_text("eval", "export")


def test_apps_update_next_action(home, cli):
    import json

    offer = cli("offers", "add", "--json", "-", stdin=json.dumps({"title": "Role"})).json()["offers"][0]["id"]
    assert cli("apps", "create", "--offer", str(offer), "--status", "applied").code == 0
    result = cli("apps", "update", "1", "--next-action", "Follow up", "--next-action-at", "2027-01-05 09:00", "--json")
    assert result.code == 0, result.err
    assert result.json()["next_action"] == "Follow up"
    assert result.json()["next_action_at"] == "2027-01-05T09:00:00+01:00"


def test_eval_export_default_goes_to_drafts(home, cli):
    import json

    from ajs.timeutil import now_local

    cli("offers", "add", "--json", "-", stdin=json.dumps({"title": "Role", "description": "Text"}))
    data = cli("eval", "export", "--json").json()
    expected = home.drafts_dir / "evaluations" / f"{now_local():%Y-%m-%d}"
    assert data["out_dir"] == str(expected)
    assert (expected / data["batches"][0]["file"].split("/")[-1]).is_file()


def test_inbox_record_manual_without_message_id(home, cli):
    offer = cli("offers", "add", "-", "--json", stdin='{"title": "Data Engineer", "company": "Acme Robotics", "url": "https://jobs.example.com/acme/de"}')
    assert offer.code == 0, offer.err
    assert cli("apps", "create", "--offer", "1").code == 0
    args = ("inbox", "record", "--provider", "manual", "--kind", "acknowledgement", "--app", "1",
            "--summary", "Thanks for applying", "--json")
    first = cli(*args)
    assert first.code == 0, first.err
    mid = first.json()["message"]["message_id"]
    assert mid.startswith("manual-")
    again = cli(*args)
    assert again.code == 0 and again.json()["created"] is False
    missing = cli("inbox", "record", "--provider", "gmail", "--kind", "other", "--summary", "x")
    assert missing.code == 1


def _boom(args):
    raise RuntimeError("disk on fire\nsecond line")


def test_unexpected_error_envelope_and_debug_traceback(home, cli, monkeypatch):
    import ajs.cli as cli_package

    real_build = cli_package.build_parser

    def build_with_boom():
        parser = real_build()
        for action in parser._actions:  # `ajs status` now fails with an error no service anticipated
            if isinstance(action, argparse._SubParsersAction):
                action.choices["status"].set_defaults(func=_boom)
        return parser

    monkeypatch.setattr(cli_package, "build_parser", build_with_boom)
    monkeypatch.delenv("AJS_DEBUG", raising=False)
    text = cli("status")
    assert text.code == 1
    assert text.err.startswith("error: unexpected RuntimeError: disk on fire second line")
    assert "Traceback" not in text.err and "AJS_DEBUG=1" in text.err
    data = cli("status", "--json").json()
    assert data == {
        "ok": False,
        "error": "unexpected RuntimeError: disk on fire second line",
        "details": ["Run the command again with AJS_DEBUG=1 to see the technical details."],
        "exit_code": 1,
    }
    monkeypatch.setenv("AJS_DEBUG", "1")
    debug = cli("status")
    assert debug.code == 1 and "Traceback" in debug.err and "RuntimeError: disk on fire" in debug.err
