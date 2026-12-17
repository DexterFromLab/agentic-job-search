"""`ajs demo load NAME --home PATH` for every example (fictional data only)."""

from __future__ import annotations

import shutil

import pytest
import yaml

from ajs.paths import REPO_ROOT, DataPaths

NAMES = ("developer", "accountant", "automation-technician", "career-starter")
HAS_LATEX = shutil.which("pdflatex") is not None


def _session(paths: DataPaths):
    from sqlmodel import Session

    from ajs.config import db_url
    from ajs.db import make_engine

    return Session(make_engine(db_url(paths)))


@pytest.mark.parametrize("name", NAMES)
def test_load_candidate(name, cli, tmp_path, monkeypatch):
    from sqlmodel import select

    from ajs.models import Offer
    from ajs.services.profile import validate_file

    home = tmp_path / f"demo-{name}"
    result = cli("demo", "load", name, "--home", str(home), "--json")
    assert result.code == 0, result.err
    data = result.json()
    paths = DataPaths(home)
    assert data["home"] == str(home.resolve())
    assert (home / ".ajs-demo.json").is_file()
    assert validate_file(paths)[0] == []
    with _session(paths) as session:
        offers = session.exec(select(Offer)).all()
    assert len(offers) == data["counts"]["offers"] >= 2
    if name == "developer":
        assert data["counts"]["duplicates_skipped"] == 1  # the syn-04 trap is a duplicate of syn-01

    monkeypatch.setenv("AJS_HOME", str(home))
    validate = cli("cv", "validate", "--json")
    if name == "career-starter":
        assert validate.code == 1  # empty skeleton: the name is still missing
        assert not data["sources"]
    else:
        assert validate.code == 0, validate.out
        assert len(data["sources"]) == 1 and (paths.cv_sources_dir / "cv.txt").is_file()
    assert cli("status").code == 0


def test_persona_facts_are_respected():
    from ajs.cv import load_master, unconfirmed_facts
    from ajs.cv.schema import candidate_summary

    examples = REPO_ROOT / "examples" / "candidates"
    dev = load_master(examples / "developer" / "master-cv.yaml")
    assert dev.skill_by_id("sk-kubernetes").level == "basic"
    assert not any(s.name == "Go" for s in dev.skills)
    assert next(lg for lg in dev.languages if lg.name == "English").level == "B2"
    accountant = load_master(examples / "accountant" / "master-cv.yaml")
    assert "cert-mf" in {f.id for f in unconfirmed_facts(accountant)}
    tech = load_master(examples / "automation-technician" / "master-cv.yaml")
    assert "EXPIRED" in candidate_summary(tech)
    assert tech.skill_by_id("sk-ab").level == "basic"
    for name in NAMES:
        profile = yaml.safe_load((examples / name / "profile.yaml").read_text(encoding="utf-8"))
        assert profile["schema_version"] == 1


def test_showcase(cli, tmp_path, monkeypatch):
    home = tmp_path / "showcase"
    engine = "auto" if HAS_LATEX else "html"
    result = cli("demo", "load", "showcase", "--home", str(home), "--engine", engine, "--json")
    assert result.code == 0, result.err
    counts = result.json()["counts"]
    assert counts["applications"] == 8 and counts["interviews"] == 2 and counts["evaluations"] == 15
    assert counts["decisions_pending"] >= 4 and counts["rules"] == 1 and counts["session_notes"] == 1
    assert counts["cv_versions"] == 1 and counts["letters"] == 1

    monkeypatch.setenv("AJS_HOME", str(home))
    apps = cli("apps", "list", "--json")
    assert apps.code == 0, apps.err
    statuses = {a["status"] for a in (apps.json() if isinstance(apps.json(), list) else apps.json()["applications"])}
    assert {"draft", "applied", "responded", "screening", "technical", "offer", "rejected", "ghosted"} <= statuses
    versions = cli("cv", "list", "--json").json()["versions"]
    assert len(versions) == 1 and versions[0]["audit_status"] == "flagged"  # the Airflow numbers await confirmation
    assert versions[0]["html_path"] and (versions[0]["pdf_path"] or not HAS_LATEX)

    from starlette.testclient import TestClient

    from ajs.main import create_app

    with TestClient(create_app(DataPaths(home))) as client:
        for url in ("/", "/applications", "/offers", "/decisions"):
            assert client.get(url).status_code == 200, url


def test_refuses_unsafe_homes(cli, tmp_path):
    assert cli("demo", "load", "developer").code == 1  # --home is required
    inside = REPO_ROOT / "tmp-demo-home"
    result = cli("demo", "load", "developer", "--home", str(inside))
    assert result.code == 1 and not inside.exists()

    busy = tmp_path / "busy"
    busy.mkdir()
    (busy / "notes.txt").write_text("mine", encoding="utf-8")
    result = cli("demo", "load", "developer", "--home", str(busy))
    assert result.code == 1 and "not empty" in result.err
    assert cli("demo", "load", "developer", "--home", str(busy), "--force").code == 1
    assert (busy / "notes.txt").read_text(encoding="utf-8") == "mine"

    real = tmp_path / "real"
    (real / "profile").mkdir(parents=True)
    (real / "profile" / "profile.yaml").write_text("schema_version: 1\n", encoding="utf-8")
    result = cli("demo", "load", "developer", "--home", str(real), "--force")
    assert result.code == 2 and "real data home" in result.err
    assert (real / "profile" / "profile.yaml").read_text(encoding="utf-8") == "schema_version: 1\n"

    assert cli("demo", "load", "nobody", "--home", str(tmp_path / "x")).code == 1


def test_force_replaces_an_earlier_demo(cli, tmp_path):
    home = tmp_path / "demo"
    assert cli("demo", "load", "accountant", "--home", str(home)).code == 0
    assert cli("demo", "load", "developer", "--home", str(home)).code == 1
    replaced = cli("demo", "load", "developer", "--home", str(home), "--force", "--json")
    assert replaced.code == 0, replaced.err
    assert "Alex Example" in (home / "profile" / "profile.yaml").read_text(encoding="utf-8")
    assert not (home / "profile" / "sources" / "cv.txt").read_text(encoding="utf-8").startswith("MARIA")
