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


def test_demo_is_a_stub(home, cli):
    result = cli("demo", "load", "developer")
    assert result.code == 1
    assert "not available yet" in result.err


def test_salary_normalize(home, cli):
    result = cli("salary", "normalize", "--amount", "100", "--period", "hour", "--currency", "USD", "--json")
    assert result.code == 0, result.err
    data = result.json()
    assert data["monthly"] == round(100 * 168 * 0.9, 2)
    assert data["monthly_currency"] == "EUR"
    missing = cli("salary", "normalize", "--amount", "100", "--currency", "CHF")
    assert missing.code == 1
    assert "fx_rates" in missing.err
