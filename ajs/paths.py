"""Location of the private data home (stdlib only).

Private user data never lives in the repository. Resolution order:

1. ``$AJS_HOME`` environment variable,
2. the pointer file ``<repo>/.ajs-home`` (git-ignored, written by ``ajs init --home``),
3. the default ``~/agentic-job-search-data``.

This module must stay importable without third-party packages: the Claude Code
session hook uses it before the virtual environment exists.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
POINTER_FILE = REPO_ROOT / ".ajs-home"
DEFAULT_HOME = Path("~/agentic-job-search-data")


class UnsafeDataHome(ValueError):
    """Raised when the data home would end up inside a git working tree."""


def resolve_home() -> Path:
    env = os.environ.get("AJS_HOME")
    if env:
        return Path(env).expanduser().resolve()
    if POINTER_FILE.is_file():
        text = POINTER_FILE.read_text(encoding="utf-8").strip()
        if text:
            return Path(text).expanduser().resolve()
    return DEFAULT_HOME.expanduser().resolve()


def enclosing_git_worktree(path: Path) -> Path | None:
    """Return the git working tree that contains ``path`` (or would contain it), if any."""
    probe = path.expanduser().resolve()
    for candidate in (probe, *probe.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def validate_home(path: Path, *, allow_inside_repo: bool = False) -> Path:
    """Refuse data homes inside a git repository (private data must never be committable)."""
    path = path.expanduser().resolve()
    odd = sorted({c for c in str(path) if c in "?#"})
    if odd:
        # The database address is a URL (sqlite:///…): these characters would cut the path short.
        raise UnsafeDataHome(
            f"Refusing to use {path} as the data home: its path contains {' and '.join(repr(c) for c in odd)}. "
            "Choose a folder whose path has no '?' or '#', e.g. ~/agentic-job-search-data."
        )
    tree = enclosing_git_worktree(path)
    if tree is not None and not allow_inside_repo:
        raise UnsafeDataHome(
            f"Refusing to use {path} as the data home: it is inside the git working tree {tree}. "
            "Choose a folder outside any repository, e.g. ~/agentic-job-search-data."
        )
    return path


@dataclass(frozen=True)
class DataPaths:
    """All private locations derived from the data home."""

    home: Path

    @property
    def profile_dir(self) -> Path:
        return self.home / "profile"

    @property
    def profile_file(self) -> Path:
        return self.profile_dir / "profile.yaml"

    @property
    def master_cv_file(self) -> Path:
        return self.profile_dir / "master-cv.yaml"

    @property
    def cv_sources_dir(self) -> Path:
        return self.profile_dir / "sources"

    @property
    def state_dir(self) -> Path:
        return self.home / "state"

    @property
    def db_file(self) -> Path:
        return self.state_dir / "ajs.db"

    @property
    def artifacts_dir(self) -> Path:
        return self.home / "artifacts"

    @property
    def backups_dir(self) -> Path:
        return self.home / "backups"

    @property
    def browser_profile_dir(self) -> Path:
        return self.home / "browser-profile"

    @property
    def logs_dir(self) -> Path:
        return self.home / "logs"

    @property
    def drafts_dir(self) -> Path:
        """Agent working files (evaluation batches, variant specs, letter drafts, form answers)."""
        return self.home / "drafts"

    @property
    def run_dir(self) -> Path:
        return self.home / "run"

    def is_initialized(self) -> bool:
        return self.db_file.is_file() and self.profile_file.is_file()


def data_paths(home: Path | None = None) -> DataPaths:
    return DataPaths(home if home is not None else resolve_home())
