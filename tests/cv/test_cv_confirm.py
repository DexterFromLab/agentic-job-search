"""`ajs cv confirm`: only the confirmed flag and evidence change; nothing else in the file moves."""

from __future__ import annotations

import difflib
import shutil
from pathlib import Path

import pytest
import yaml

from ajs.cv.confirm import confirm_facts
from ajs.cv.schema import MasterCVError, load_master

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def master_file(tmp_path: Path) -> Path:
    path = tmp_path / "master-cv.yaml"
    shutil.copy(FIXTURES / "master.yaml", path)
    return path


def _changed_lines(before: str, after: str) -> list[str]:
    diff = difflib.ndiff(before.splitlines(), after.splitlines())
    return [line[2:].strip() for line in diff if line.startswith("+ ")]


def test_confirms_only_the_named_facts(master_file: Path, tmp_path: Path) -> None:
    before = master_file.read_text(encoding="utf-8")
    result = confirm_facts(master_file, ["acme-k8s", "sum-draft"], backups_dir=tmp_path / "backups")
    after = master_file.read_text(encoding="utf-8")
    assert sorted(result.confirmed) == ["acme-k8s", "sum-draft"]
    assert _changed_lines(before, after) == ["confirmed: true", "confirmed: true"]
    assert len(before.splitlines()) == len(after.splitlines())
    master = load_master(master_file)
    assert master.is_confirmed("acme-k8s") and master.is_confirmed("sum-draft")
    assert not master.is_confirmed("exp-initrode")
    assert (tmp_path / "backups").is_dir() and result.backup and Path(result.backup).read_text(encoding="utf-8") == before


def test_children_and_evidence(master_file: Path) -> None:
    result = confirm_facts(master_file, ["exp-initrode"], children=True, evidence='said "yes" in chat on 2026-01-15')
    assert result.confirmed == ["exp-initrode"] and result.already == ["initrode-qa"]
    data = yaml.safe_load(master_file.read_text(encoding="utf-8"))
    role = next(e for e in data["experience"] if e["id"] == "exp-initrode")
    assert role["confirmed"] is True and role["evidence"] == 'said "yes" in chat on 2026-01-15'
    assert role["bullets"][0]["evidence"] == 'said "yes" in chat on 2026-01-15'


def test_inserts_missing_flag_and_keeps_comments(tmp_path: Path) -> None:
    path = tmp_path / "master-cv.yaml"
    path.write_text(
        "schema_version: 1\n"
        "# facts from the old CV\n"
        "person:\n  name: Alex Example\n"
        "skills:\n"
        "  - id: sk-python  # main language\n    name: Python\n    level: advanced\n",
        encoding="utf-8",
    )
    confirm_facts(path, ["sk-python"])
    text = path.read_text(encoding="utf-8")
    assert "# facts from the old CV" in text and "# main language" in text
    assert "  - id: sk-python  # main language\n    confirmed: true\n    name: Python" in text
    assert yaml.safe_load(text)["skills"][0]["confirmed"] is True


def test_unknown_id_writes_nothing(master_file: Path) -> None:
    before = master_file.read_text(encoding="utf-8")
    with pytest.raises(MasterCVError, match="unknown fact id"):
        confirm_facts(master_file, ["acme-k8s", "no-such-fact"])
    assert master_file.read_text(encoding="utf-8") == before


def test_inline_mapping_without_flag_gets_the_keys_inline(tmp_path: Path) -> None:
    path = tmp_path / "master-cv.yaml"
    path.write_text("schema_version: 1\nperson: {name: Alex Example}\nskills:\n  - {id: sk-go, name: Go}\n", encoding="utf-8")
    result = confirm_facts(path, ["sk-go"], evidence="said yes in chat")
    assert result.confirmed == ["sk-go"]
    text = path.read_text(encoding="utf-8")
    assert "  - {id: sk-go, name: Go, confirmed: true, evidence:" in text
    assert yaml.safe_load(text)["skills"][0]["evidence"] == "said yes in chat"


def test_cli_confirm(home, cli) -> None:
    from ajs.config import current_paths

    paths = current_paths()
    shutil.copy(FIXTURES / "master.yaml", paths.master_cv_file)
    out = cli("cv", "confirm", "acme-k8s", "--json")
    assert out.code == 0, out.err
    assert out.json()["confirmed"] == ["acme-k8s"]
    assert cli("cv", "confirm", "missing-id").code == 1


def test_all_with_exceptions_needs_the_users_words(master_file: Path) -> None:
    with pytest.raises(MasterCVError, match="evidence"):
        confirm_facts(master_file, [], all_unconfirmed=True)
    result = confirm_facts(
        master_file, [], all_unconfirmed=True, exclude=["sum-draft", "exp-initrode"],
        evidence="the user said the whole CV is true except the summary, on 2026-01-15",
    )
    master = load_master(master_file)
    assert "acme-k8s" in result.confirmed and master.is_confirmed("acme-k8s")
    assert not master.is_confirmed("sum-draft") and not master.is_confirmed("exp-initrode")
    assert "sum-draft" not in result.confirmed and "exp-initrode" not in result.confirmed
    with pytest.raises(MasterCVError, match="either"):
        confirm_facts(master_file, ["acme-k8s"], all_unconfirmed=True, evidence="x")


def test_all_leaves_links_alone(master_file: Path) -> None:
    before = yaml.safe_load(master_file.read_text(encoding="utf-8"))
    link_before = next(link for link in before["links"] if link["id"] == "link-github")
    confirm_facts(master_file, [], all_unconfirmed=True, evidence="the user said the whole CV is true")
    after = yaml.safe_load(master_file.read_text(encoding="utf-8"))
    assert next(link for link in after["links"] if link["id"] == "link-github") == link_before
