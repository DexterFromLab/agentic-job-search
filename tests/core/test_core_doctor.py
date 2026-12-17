"""`ajs doctor`: the system python3 for the hooks, the browser module's Chromium, PDF hints."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from ajs.cli import doctor


def _fake_python(folder: Path, version: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    exe = folder / "python3"
    exe.write_text(f"#!/bin/sh\necho {version}\n", encoding="utf-8")
    exe.chmod(0o755)
    return exe


@pytest.fixture
def venv_path(tmp_path, monkeypatch):
    """PATH as under `uv run`: the project's .venv/bin first, then the given system folders."""

    def build(*system: Path) -> Path:
        venv = tmp_path / "project" / ".venv"
        _fake_python(venv / "bin", "3.11.9")
        monkeypatch.setattr(sys, "prefix", str(venv))
        monkeypatch.setattr(sys, "base_prefix", str(tmp_path / "base"))
        monkeypatch.setenv("VIRTUAL_ENV", str(venv))
        monkeypatch.setenv("PATH", ":".join([str(venv / "bin"), *map(str, system)]))
        return venv

    return build


def test_system_python3_skips_the_virtual_environment(tmp_path, venv_path):
    system = _fake_python(tmp_path / "usr-bin", "3.10.12")
    venv_path(system.parent)
    info = doctor._system_python3()
    assert info["path"] == str(system) and info["version"] == "Python 3.10.12" and info["ok"] is True


def test_missing_system_python3_is_a_problem(home, cli, tmp_path, venv_path, monkeypatch):
    venv_path(tmp_path / "empty")
    monkeypatch.setattr(doctor, "_chromium_build", lambda: {"available": True, "path": "/x/chrome", "error": None})
    assert doctor._system_python3()["available"] is False
    result = cli("doctor", "--json")
    assert result.code == 1
    assert any("no system `python3`" in p for p in result.json()["problems"])


def test_old_system_python3_is_a_problem(home, cli, tmp_path, venv_path, monkeypatch):
    venv_path(_fake_python(tmp_path / "old", "3.6.9").parent)
    monkeypatch.setattr(doctor, "_chromium_build", lambda: {"available": True, "path": "/x/chrome", "error": None})
    result = cli("doctor", "--json")
    assert result.code == 1
    assert any("too old" in p and "3.8" in p for p in result.json()["problems"])


def test_missing_chromium_build_gets_the_install_hint(home, cli, monkeypatch):
    monkeypatch.setattr(doctor, "_module_version", lambda name: (True, "1.0"))
    monkeypatch.setattr(doctor, "_chromium_build", lambda: {"available": False, "path": None, "error": None})
    monkeypatch.setattr(doctor.shutil, "which", lambda name, path=None: None if name == "pdflatex" else f"/usr/bin/{name}")
    monkeypatch.setattr(doctor, "_system_python3", lambda: {"available": True, "path": "/usr/bin/python3",
                                                            "version": "Python 3.12.3", "ok": True, "minimum": "3.8"})
    data = cli("doctor", "--json").json()
    assert any("`uv run playwright install chromium`" in h for h in data["hints"])
    assert any("attach-pdf" in h for h in data["hints"])  # no LaTeX and no working browser module
    out = cli("doctor").out
    assert "optional: optional" not in out and "chromium build for the browser module (missing" in out


def test_pdflatex_hint_when_the_browser_module_works(home, cli, monkeypatch):
    monkeypatch.setattr(doctor, "_module_version", lambda name: (True, "1.0"))
    monkeypatch.setattr(doctor, "_chromium_build", lambda: {"available": True, "path": "/x/chrome", "error": None})
    monkeypatch.setattr(doctor.shutil, "which", lambda name, path=None: None if name == "pdflatex" else f"/usr/bin/{name}")
    monkeypatch.setattr(doctor, "_system_python3", lambda: {"available": True, "path": "/usr/bin/python3",
                                                            "version": "Python 3.12.3", "ok": True, "minimum": "3.8"})
    hints = cli("doctor", "--json").json()["hints"]
    assert any("printed with the browser module" in h for h in hints)
    assert not any("playwright install" in h for h in hints)
