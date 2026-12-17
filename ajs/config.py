"""Application settings: package locations, server binding and the private data home.

The data home itself is resolved by :mod:`ajs.paths` (stdlib only). This module adds
the pieces that need the rest of the package: database URL, migration scripts and
the dashboard address.
"""

from __future__ import annotations

import os
from pathlib import Path

from . import paths as _paths
from .paths import DataPaths, UnsafeDataHome, data_paths, resolve_home, validate_home

APP_DIR = Path(__file__).resolve().parent
REPO_ROOT = APP_DIR.parent
MIGRATIONS_DIR = REPO_ROOT / "migrations"
ALEMBIC_INI = REPO_ROOT / "alembic.ini"
TEMPLATES_DIR = REPO_ROOT / "templates"
PROFILE_SKELETON = TEMPLATES_DIR / "profile" / "profile.skeleton.yaml"
MASTER_CV_SKELETON = TEMPLATES_DIR / "profile" / "master-cv.skeleton.yaml"

# The dashboard and API listen only on the loopback interface: the database holds personal data.
HOST = "127.0.0.1"
DEFAULT_PORT = 8765

__all__ = [
    "ALEMBIC_INI",
    "APP_DIR",
    "DEFAULT_PORT",
    "HOST",
    "MASTER_CV_SKELETON",
    "MIGRATIONS_DIR",
    "PROFILE_SKELETON",
    "REPO_ROOT",
    "DataPaths",
    "UnsafeDataHome",
    "current_paths",
    "db_url",
    "home_source",
    "pointer_file",
]


def pointer_file() -> Path:
    """Location of the git-ignored pointer file (looked up at call time so tests can patch it)."""
    return _paths.POINTER_FILE


def home_source() -> str:
    """Where the data home comes from: ``env``, ``pointer`` or ``default``."""
    if os.environ.get("AJS_HOME"):
        return "env"
    pointer = pointer_file()
    if pointer.is_file() and pointer.read_text(encoding="utf-8").strip():
        return "pointer"
    return "default"


def current_paths(*, validate: bool = True) -> DataPaths:
    """Resolve the data home; by default refuse homes inside a git working tree."""
    home = resolve_home()
    if validate:
        home = validate_home(home, allow_inside_repo=_allow_inside_repo())
    return data_paths(home)


def _allow_inside_repo() -> bool:
    # Escape hatch for the test-suite only; documented as unsupported for real data.
    return os.environ.get("AJS_ALLOW_HOME_INSIDE_REPO") == "1"


def db_url(paths: DataPaths) -> str:
    return f"sqlite:///{paths.db_file}"
