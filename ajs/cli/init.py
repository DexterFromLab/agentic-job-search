"""`ajs init [--home PATH]`: create the private data home, migrate the database, write skeletons.

Never overwrites an existing profile or master CV.
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

from ._common import add_parser, emit, fail

MINIMAL_MASTER_CV = """\
# Master CV: your confirmed professional facts (authoritative source for every CV).
# Claude fills it in with you; every fact gets `confirmed: true` only after you check it.
# Validate with `ajs cv validate`.
schema_version: 1
"""


def register(subparsers: Any) -> None:
    parser = add_parser(subparsers, "init", help="create the private data home (outside the repository)")
    parser.add_argument("--home", help="data home folder (remembered in the git-ignored .ajs-home pointer file)")
    parser.set_defaults(func=run)


def run(args: argparse.Namespace) -> int:
    from .. import paths as paths_module
    from ..config import MASTER_CV_SKELETON, UnsafeDataHome, data_paths, home_source, validate_home
    from ..db import current_revision, upgrade_database
    from ..services.profile import write_skeleton

    notes: list[str] = []
    pointer_written = None
    if args.home:
        try:
            home = validate_home(Path(args.home))
        except UnsafeDataHome as exc:
            fail(str(exc))
        env_home = os.environ.get("AJS_HOME")
        if env_home and Path(env_home).expanduser().resolve() != home:
            notes.append(f"$AJS_HOME is set to {env_home}; it takes precedence over the pointer file while it is set.")
        pointer = paths_module.POINTER_FILE
        pointer.parent.mkdir(parents=True, exist_ok=True)
        pointer.write_text(str(home) + "\n", encoding="utf-8")
        pointer_written = str(pointer)
        source = "argument"
    else:
        try:
            home = validate_home(paths_module.resolve_home())
        except UnsafeDataHome as exc:
            fail(str(exc))
        source = home_source()
    paths = data_paths(home)

    created: list[str] = []
    kept: list[str] = []
    for directory in (
        paths.home,
        paths.profile_dir,
        paths.cv_sources_dir,
        paths.state_dir,
        paths.artifacts_dir,
        paths.drafts_dir,
        paths.backups_dir,
        paths.logs_dir,
        paths.run_dir,
    ):
        if not directory.is_dir():
            directory.mkdir(parents=True, exist_ok=True)
            created.append(str(directory))
    try:
        os.chmod(paths.home, 0o700)  # private data: owner only
    except OSError:
        pass

    db_existed = paths.db_file.is_file()
    # An existing database is backed up before an upgrade; one from a newer version is refused.
    upgrade = upgrade_database(paths) if db_existed else None
    if upgrade is None:
        from ..config import db_url
        from ..db import run_migrations

        run_migrations(db_url(paths))
    before = upgrade["before"] if upgrade else None
    after = current_revision(paths.db_file)
    (kept if db_existed else created).append(str(paths.db_file))

    if write_skeleton(paths):
        created.append(str(paths.profile_file))
    else:
        kept.append(str(paths.profile_file))

    if paths.master_cv_file.exists():
        kept.append(str(paths.master_cv_file))
    else:
        text = MASTER_CV_SKELETON.read_text(encoding="utf-8") if MASTER_CV_SKELETON.is_file() else MINIMAL_MASTER_CV
        paths.master_cv_file.write_text(text, encoding="utf-8")
        created.append(str(paths.master_cv_file))

    data = {
        "ok": True,
        "home": str(paths.home),
        "home_source": source,
        "pointer_file": pointer_written,
        "created": created,
        "kept": kept,
        "db_revision_before": before,
        "db_revision": after,
        "db_backup": upgrade["backup"] if upgrade else None,
        "notes": notes,
        "next": "Ask Claude: 'help me set up my job search' (profile and master CV).",
    }

    def text() -> str:
        lines = [f"Data home ready: {paths.home}"]
        lines += [f"  created {item}" for item in created]
        lines += [f"  kept    {item}" for item in kept]
        if before != after:
            lines.append(f"  database schema: {before or 'new'} -> {after}")
        lines += notes
        lines.append("Next: " + data["next"])
        return "\n".join(lines)

    emit(args, data, text)
    return 0
