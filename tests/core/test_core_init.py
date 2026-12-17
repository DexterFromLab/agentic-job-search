"""`ajs init`, `ajs status`, `ajs doctor` in temporary data homes (never inside the repository)."""

import yaml

import ajs.paths
from ajs.db import current_revision, head_revision
from ajs.paths import DataPaths
from ajs.services.profile import validate_profile


def test_init_creates_home_outside_repo(tmp_path, monkeypatch, cli):
    home = tmp_path / "my-search"
    monkeypatch.setenv("AJS_HOME", str(home))
    result = cli("init", "--json")
    assert result.code == 0, result.err
    data = result.json()
    paths = DataPaths(home)
    assert data["home"] == str(home.resolve())
    for directory in (paths.profile_dir, paths.cv_sources_dir, paths.state_dir, paths.artifacts_dir, paths.drafts_dir, paths.backups_dir, paths.logs_dir, paths.run_dir):
        assert directory.is_dir()
    assert current_revision(paths.db_file) == head_revision()
    assert validate_profile(yaml.safe_load(paths.profile_file.read_text())) == ([], [])
    assert paths.master_cv_file.is_file()
    assert (home.stat().st_mode & 0o777) == 0o700


def test_init_never_overwrites_profile_or_master_cv(tmp_path, monkeypatch, cli):
    home = tmp_path / "search"
    monkeypatch.setenv("AJS_HOME", str(home))
    assert cli("init").code == 0
    paths = DataPaths(home)
    paths.profile_file.write_text("schema_version: 1\ncandidate: {display_name: Alex Example}\n")
    paths.master_cv_file.write_text("schema_version: 1\n# mine\n")
    result = cli("init", "--json")
    assert result.code == 0
    assert str(paths.profile_file) in result.json()["kept"]
    assert "Alex Example" in paths.profile_file.read_text()
    assert "# mine" in paths.master_cv_file.read_text()


def test_init_with_home_writes_pointer(tmp_path, monkeypatch, cli):
    monkeypatch.delenv("AJS_HOME")
    target = tmp_path / "elsewhere" / "data"
    result = cli("init", "--home", str(target), "--json")
    assert result.code == 0, result.err
    pointer = ajs.paths.POINTER_FILE
    assert pointer.read_text().strip() == str(target.resolve())
    assert ajs.paths.resolve_home() == target.resolve()
    assert result.json()["pointer_file"] == str(pointer)


def test_init_refuses_home_inside_git_repo(tmp_path, monkeypatch, cli):
    monkeypatch.delenv("AJS_HOME")
    repo = tmp_path / "some-repo"
    (repo / ".git").mkdir(parents=True)
    target = repo / "data"
    result = cli("init", "--home", str(target))
    assert result.code == 1
    assert "inside the git working tree" in result.err
    assert not target.exists()
    assert not ajs.paths.POINTER_FILE.exists()


def test_commands_refuse_env_home_inside_git_repo(tmp_path, monkeypatch, cli):
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    monkeypatch.setenv("AJS_HOME", str(repo / "data"))
    result = cli("offers", "list", "--json")
    assert result.code == 1
    assert "inside the git working tree" in result.json()["error"]


def test_status_before_and_after_init(tmp_path, monkeypatch, cli):
    home = tmp_path / "fresh"
    monkeypatch.setenv("AJS_HOME", str(home))
    before = cli("status", "--json")
    assert before.code == 0
    assert before.json()["state"] in ("not_initialized", "no_data_home")
    assert cli("init").code == 0
    after = cli("status", "--json")
    assert after.code == 0
    assert after.json()["state"] == "ready"


def test_commands_need_init(tmp_path, monkeypatch, cli):
    monkeypatch.setenv("AJS_HOME", str(tmp_path / "nothing-here"))
    result = cli("apps", "list")
    assert result.code == 1
    assert "ajs init" in result.err


def test_doctor_reports_environment(home, cli):
    result = cli("doctor", "--json")
    data = result.json()
    assert result.code == 0, data["problems"]
    assert data["python"]["ok"] is True
    assert all(r["ok"] for r in data["required"])
    assert data["data_home"]["initialized"] is True
    assert data["data_home"]["profile_ok"] is True


def test_init_refuses_home_with_url_characters(tmp_path, monkeypatch, cli):
    monkeypatch.delenv("AJS_HOME")
    target = tmp_path / "what?data"
    result = cli("init", "--home", str(target))
    assert result.code == 1
    assert "'?'" in result.err
    assert not target.exists()
