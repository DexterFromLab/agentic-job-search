"""Database engine, sessions, migrations and read-only access.

Schema upgrades run automatically (every command opens the database through
:func:`open_session`). Before an existing, non-empty database is upgraded it is copied
to ``<data home>/backups/ajs-<timestamp>-pre-<revision>.db`` with the SQLite backup API.
A database stamped with a revision this code does not know (made by a newer version)
is refused with :class:`SchemaTooNew` instead of being touched.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlmodel import Session, create_engine

from .config import ALEMBIC_INI, MIGRATIONS_DIR, DataPaths, db_url
from .services.errors import ServiceError

NEWER_SCHEMA_MESSAGE = (
    "This data home was created by a newer version of Agentic Job Search; "
    "update the project (git pull) before using it."
)


class SchemaTooNew(ServiceError):
    """The database revision is unknown to this code (created by a newer version)."""


def sqlite_path(url: str) -> Path | None:
    prefix = "sqlite:///"
    if url.startswith(prefix):
        raw = url[len(prefix):]
        if raw and raw != ":memory:":
            return Path(raw)
    return None


def _pylower(value: object) -> object:
    # SQLite lower() only folds ASCII; this one handles full Unicode.
    return value.lower() if isinstance(value, str) else value


def make_engine(url: str) -> Engine:
    path = sqlite_path(url)
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_conn: Any, _record: Any) -> None:
        dbapi_conn.create_function("pylower", 1, _pylower, deterministic=True)
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def _alembic_config(url: str) -> Any:
    from alembic.config import Config

    cfg = Config(str(ALEMBIC_INI)) if ALEMBIC_INI.is_file() else Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    cfg.attributes["db_url"] = url
    cfg.attributes["configure_logger"] = False
    return cfg


def run_migrations(url: str, *, backup: bool = True) -> Path | None:
    """``alembic upgrade head`` for the given database. Returns the backup made first, if any.

    Refuses (:class:`SchemaTooNew`) a database at a revision this code does not know.
    With ``backup``, an existing non-empty database that is behind is copied first
    (see :func:`backup_before_upgrade`).
    """
    from alembic import command

    path = sqlite_path(url)
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
    before = current_revision(path) if path is not None else None
    if before is not None and before not in known_revisions():
        raise SchemaTooNew(NEWER_SCHEMA_MESSAGE, details=[f"database revision {before}; this version knows up to {head_revision()}"])
    head = head_revision()
    made = None
    if backup and path is not None and before != head and _has_tables(path):
        made = backup_before_upgrade(path, head)
    command.upgrade(_alembic_config(url), "head")
    return made


def head_revision() -> str | None:
    from alembic.script import ScriptDirectory

    return ScriptDirectory.from_config(_alembic_config("sqlite://")).get_current_head()


def known_revisions() -> set[str]:
    from alembic.script import ScriptDirectory

    return {script.revision for script in ScriptDirectory.from_config(_alembic_config("sqlite://")).walk_revisions()}


def _has_tables(db_file: Path) -> bool:
    if not db_file.is_file() or db_file.stat().st_size == 0:
        return False
    try:
        with readonly_connection(db_file) as conn:
            return conn.execute("SELECT count(*) FROM sqlite_master WHERE type = 'table'").fetchone()[0] > 0
    except sqlite3.Error:
        return False


def backups_dir_for(db_file: Path) -> Path:
    """``<data home>/backups`` for ``<data home>/state/ajs.db``; else ``backups`` next to the file."""
    folder = db_file.parent
    return folder.parent / "backups" if folder.name == "state" else folder / "backups"


def backup_sqlite(source: Path, target: Path) -> Path:
    """Consistent copy of a SQLite database with the backup API (safe while others read it)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect(Path(source).resolve().as_uri() + "?mode=ro", uri=True)
    dest = sqlite3.connect(target)
    try:
        src.backup(dest)
    finally:
        dest.close()
        src.close()
    return target


def unique_backup_path(folder: Path, suffix: str = "") -> Path:
    from .timeutil import now_local

    stem = f"ajs-{now_local():%Y%m%d-%H%M%S}{suffix}"
    target = folder / f"{stem}.db"
    counter = 1
    while target.exists():
        target = folder / f"{stem}-{counter}.db"
        counter += 1
    return target


def backup_before_upgrade(db_file: Path, revision: str | None) -> Path:
    """Copy the database to ``backups/ajs-<timestamp>-pre-<revision>.db`` before a schema upgrade."""
    target = unique_backup_path(backups_dir_for(db_file), f"-pre-{revision or 'head'}")
    return backup_sqlite(db_file, target)


def current_revision(db_file: Path) -> str | None:
    """Revision stamped in the database (read-only), ``None`` when missing or unversioned."""
    if not db_file.is_file():
        return None
    try:
        with readonly_connection(db_file) as conn:
            row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    except sqlite3.Error:
        return None
    return row[0] if row else None


def upgrade_database(paths: DataPaths) -> dict[str, Any]:
    """Bring the data home's database to the code's schema: refuse a newer one, back up,
    upgrade, then recompute derived offer values (salaries, fingerprints) from the profile.

    Returns ``{"before", "after", "backup", "offers_recomputed"}``.
    """
    before = current_revision(paths.db_file)
    backup = run_migrations(db_url(paths))
    after = current_revision(paths.db_file)
    recomputed = _refresh_derived(paths) if before is not None and before != after else None
    return {"before": before, "after": after, "backup": str(backup) if backup else None, "offers_recomputed": recomputed}


def _refresh_derived(paths: DataPaths) -> int | None:
    """Derived columns may follow new rules after an upgrade. Skipped when the profile is invalid
    (``ajs profile validate`` recomputes once it is fixed)."""
    from .services.offers import recompute_all
    from .services.profile import load_profile

    try:
        profile = load_profile(paths)
    except ServiceError:
        return None
    engine = make_engine(db_url(paths))
    try:
        with Session(engine) as session:
            count = recompute_all(session, profile)
            session.commit()
    finally:
        engine.dispose()
    return count


def ensure_migrated(paths: DataPaths) -> bool:
    """Upgrade the database when it is behind the code. Returns True when a migration ran."""
    if current_revision(paths.db_file) == head_revision():
        return False
    upgrade_database(paths)
    return True


_DENIED_ACTIONS = {sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH}


def _readonly_authorizer(action: int, arg1: str | None, arg2: str | None, _db: str | None, _source: str | None) -> int:
    """Deny attaching other files and changing pragmas (reading pragmas stays allowed)."""
    if action in _DENIED_ACTIONS:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_PRAGMA and arg2 is not None:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


@contextmanager
def readonly_connection(db_file: Path) -> Iterator[sqlite3.Connection]:
    """SQLite connection that cannot write (``mode=ro`` URI plus ``query_only``)."""
    uri = Path(db_file).resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        conn.execute("PRAGMA query_only=ON")
        conn.set_authorizer(_readonly_authorizer)
        yield conn
    finally:
        conn.close()


@contextmanager
def open_session(paths: DataPaths) -> Iterator[Session]:
    """Session on the data home database (migrated to head first)."""
    ensure_migrated(paths)
    engine = make_engine(db_url(paths))
    try:
        with Session(engine) as session:
            yield session
    finally:
        engine.dispose()
