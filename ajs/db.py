"""Database engine, sessions, migrations and read-only access."""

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


def run_migrations(url: str) -> None:
    """``alembic upgrade head`` for the given database."""
    from alembic import command

    path = sqlite_path(url)
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(_alembic_config(url), "head")


def head_revision() -> str | None:
    from alembic.script import ScriptDirectory

    return ScriptDirectory.from_config(_alembic_config("sqlite://")).get_current_head()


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


def ensure_migrated(paths: DataPaths) -> bool:
    """Upgrade the database when it is behind the code. Returns True when a migration ran."""
    if current_revision(paths.db_file) == head_revision():
        return False
    run_migrations(db_url(paths))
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
