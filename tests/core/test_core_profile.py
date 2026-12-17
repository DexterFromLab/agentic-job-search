"""profile.yaml: validation, get/set/unset, defaults, autonomy guard (v1.1)."""

import pytest
import yaml

from ajs.services.errors import PolicyBlocked
from ajs.services.profile import (
    ProfileError,
    load_profile,
    set_autonomy,
    set_value,
    skeleton_text,
    unset_value,
    validate_profile,
)


def test_skeleton_is_valid_and_has_v11_keys():
    data = yaml.safe_load(skeleton_text())
    assert validate_profile(data) == ([], [])
    assert data["policies"]["min_grade_to_apply"] == "B"
    assert data["policies"]["reapply_cooldown_days"] == 90
    assert data["policies"]["optional_consents"] == "ask"
    assert data["standard_answers"] == {}
    assert data["policies"]["autonomy"] == "prepare_only"


@pytest.mark.parametrize(
    ("document", "fragment"),
    [
        ({"policies": {"autonomy": "everything"}}, "policies.autonomy"),
        ({"policies": {"min_grade_to_apply": "X"}}, "min_grade_to_apply"),
        ({"policies": {"optional_consents": "always"}}, "optional_consents"),
        ({"policies": {"reapply_cooldown_days": -1}}, "reapply_cooldown_days"),
        ({"policies": {"max_open_applications_per_company": 0}}, "max_open_applications_per_company"),
        ({"candidate": {"timezone": "Mars/Olympus"}}, "timezone"),
        ({"compensation": {"currency": "euros"}}, "currency"),
        ({"standard_answers": ["notice"]}, "standard_answers"),
        ({"unknown_section": 1}, "unknown_section"),
    ],
)
def test_validation_errors(document, fragment):
    errors, _ = validate_profile({"schema_version": 1, **document})
    assert any(fragment in e for e in errors), errors


def test_nested_unknown_key_is_a_warning_and_standard_answers_are_free():
    errors, warnings = validate_profile({"schema_version": 1, "policies": {"surprise": 1}, "standard_answers": {"notice_period": "1 month", "anything": "goes"}})
    assert errors == [] and any("surprise" in w for w in warnings) and not any("anything" in w for w in warnings)


def test_set_get_unset(home):
    assert set_value(home, "target.roles", '["Robotics Engineer", "QA Engineer"]') == ["Robotics Engineer", "QA Engineer"]
    assert set_value(home, "standard_answers.notice_period", "1 month") == "1 month"
    profile = load_profile(home)
    assert profile["target"]["roles"] == ["Robotics Engineer", "QA Engineer"]
    assert profile["standard_answers"]["notice_period"] == "1 month"
    with pytest.raises(ProfileError):
        set_value(home, "policies.min_grade_to_apply", "Z")
    assert load_profile(home)["policies"]["min_grade_to_apply"] == "B"  # unchanged, default
    unset_value(home, "standard_answers.notice_period")
    assert "notice_period" not in load_profile(home)["standard_answers"]


def test_autonomy_can_only_be_lowered_outside_dashboard(home):
    with pytest.raises(PolicyBlocked):
        set_value(home, "policies.autonomy", "fill_forms")
    assert load_profile(home)["policies"]["autonomy"] == "prepare_only"
    assert set_autonomy(home, "submit_with_approval", via="dashboard") == "submit_with_approval"
    assert set_autonomy(home, "submit_with_approval", via="cli") == "submit_with_approval"  # unchanged level is fine
    assert set_value(home, "policies.autonomy", "fill_forms") == "fill_forms"  # lowering is fine
    assert set_value(home, "policies.autonomy", "prepare_only") == "prepare_only"
    with pytest.raises(PolicyBlocked):
        set_autonomy(home, "fill_forms", via="api")
    set_autonomy(home, "fill_forms", via="dashboard")
    unset_value(home, "policies.autonomy")  # back to the default (prepare_only) = lowering
    assert load_profile(home)["policies"]["autonomy"] == "prepare_only"


def test_profile_cli(home, cli):
    assert cli("profile", "validate", "--json").json()["ok"] is True
    assert cli("profile", "get", "compensation.currency", "--json").json()["value"] == "EUR"
    assert cli("profile", "set", "policies.min_grade_to_apply", "A").code == 0
    assert cli("profile", "get", "policies.min_grade_to_apply").out.strip() == "A"
    raised = cli("profile", "set", "policies.autonomy", "fill_forms")
    assert raised.code == 2 and "dashboard settings" in raised.err
    assert cli("profile", "set", "policies.autonomy", "prepare_only").code == 0
    assert cli("profile", "set", "policies.optional_consents", "maybe").code == 1
    shown = cli("profile", "show", "--json").json()
    assert shown["candidate"]["display_name"] == "Alex Example"
