"""The Alembic baseline must create exactly the schema described by the models."""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect
from sqlmodel import SQLModel

import ajs.models  # noqa: F401
from ajs.db import current_revision, ensure_migrated, head_revision, make_engine, run_migrations

EXPECTED_TABLES = {
    "tags", "company_tags", "offer_tags", "companies", "careers_snapshots", "offers", "research_notes", "flags",
    "recruiters", "applications", "application_events", "interviews", "cv_versions", "evaluations", "decisions",
    "local_rules", "session_notes", "mail_messages", "application_packages", "approvals", "submissions", "run_log",
}


def test_migrated_schema_equals_models(tmp_path):
    url = f"sqlite:///{tmp_path / 'fresh.db'}"
    run_migrations(url)
    engine = make_engine(url)
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True, "compare_server_default": True})
        assert compare_metadata(context, SQLModel.metadata) == []
        tables = set(inspect(connection).get_table_names())
    engine.dispose()
    assert tables - {"alembic_version"} == EXPECTED_TABLES
    assert "profile" not in tables  # profile.yaml is authoritative


def test_contract_columns(tmp_path):
    url = f"sqlite:///{tmp_path / 'fresh.db'}"
    run_migrations(url)
    engine = make_engine(url)
    columns = {t: {c["name"]: c for c in inspect(engine).get_columns(t)} for t in EXPECTED_TABLES}
    engine.dispose()
    assert {"salary_monthly_min", "salary_monthly_max", "salary_monthly_currency", "country", "language", "external_id",
            "fingerprint", "content_hash", "live_status", "last_checked_at"} <= set(columns["offers"])
    assert not any("pln" in name for name in columns["offers"])
    assert "message_id" in columns["application_events"] and "actor" in columns["application_events"]
    assert "gmail_message_id" not in columns["application_events"]
    assert columns["interviews"]["duration_min"]["default"] is None
    assert columns["interviews"]["format"]["default"] is None
    assert "group_name" in columns["companies"] and "review_at" in columns["local_rules"]
    assert "user_exception" in columns["offers"] and "published_at" in columns["research_notes"]
    assert {"kind", "source", "started_at", "finished_at", "items_seen", "items_new", "note"} <= set(columns["run_log"])


def test_upgrade_from_baseline_keeps_data(tmp_path):
    """A data home created with 0001 is upgraded in place (what `ajs db migrate` does)."""
    import sqlite3

    from alembic import command

    from ajs.db import _alembic_config

    url = f"sqlite:///{tmp_path / 'old.db'}"
    command.upgrade(_alembic_config(url), "0001")
    with sqlite3.connect(tmp_path / "old.db") as connection:
        connection.execute(
            "INSERT INTO offers (id, title, source, triage_status, live_status, found_at, created_at, updated_at) "
            "VALUES (1, 'Robotics Engineer', 'other', 'new', 'unknown', '2026-12-01 10:00:00', '2026-12-01 10:00:00', '2026-12-01 10:00:00')"
        )
    run_migrations(url)
    assert current_revision(tmp_path / "old.db") == head_revision()
    with sqlite3.connect(tmp_path / "old.db") as connection:
        assert connection.execute("SELECT title, user_exception FROM offers").fetchall() == [("Robotics Engineer", None)]
        assert connection.execute("SELECT count(*) FROM run_log").fetchone() == (0,)


def test_ensure_migrated_is_idempotent(home):
    assert current_revision(home.db_file) == head_revision()
    assert ensure_migrated(home) is False


def test_db_migrate_command_reports_up_to_date(home, cli):
    result = cli("db", "migrate", "--json")
    assert result.code == 0, result.err
    data = result.json()
    assert data["before"] == data["after"] == head_revision()
    assert data["backup"] is None


def _stamp(db_file, revision):
    import sqlite3

    with sqlite3.connect(db_file) as connection:
        connection.execute("UPDATE alembic_version SET version_num = ?", (revision,))


def test_upgrade_backs_up_a_non_empty_database_first(home, cli):
    """An implicit upgrade (any command) copies the database to backups/ before touching it."""
    import sqlite3

    from alembic import command

    from ajs.db import _alembic_config

    home.db_file.unlink()
    url = f"sqlite:///{home.db_file}"
    command.upgrade(_alembic_config(url), "0002")
    with sqlite3.connect(home.db_file) as connection:
        connection.execute(
            "INSERT INTO offers (id, title, source, triage_status, live_status, found_at, created_at, updated_at, "
            "salary_min, salary_max, salary_currency, salary_monthly_min, salary_monthly_max, salary_monthly_currency) "
            "VALUES (1, 'Robotics Engineer', 'other', 'new', 'unknown', '2026-12-01 10:00:00', '2026-12-01 10:00:00', "
            "'2026-12-01 10:00:00', 150, 190, 'EUR', 150, 190, 'EUR')"
        )
    result = cli("offers", "list", "--json")
    assert result.code == 0, result.err
    backups = sorted(home.backups_dir.glob("ajs-*-pre-*.db"))
    assert [b.name.endswith(f"-pre-{head_revision()}.db") for b in backups] == [True]
    assert current_revision(backups[0]) == "0002"  # the copy is the database before the upgrade
    with sqlite3.connect(backups[0]) as connection:
        assert connection.execute("SELECT title FROM offers").fetchall() == [("Robotics Engineer",)]
    assert current_revision(home.db_file) == head_revision()
    # "150-190 EUR" without a period was stored as a monthly salary by the old rules; now it reads as hourly.
    offer = result.json()[0]
    assert offer["salary_monthly_max"] == 190 * 168.0
    assert cli("offers", "show", "1", "--json").json()["offer"]["salary_period_inferred"] == "hour"
    # Up to date now: no further backups.
    assert cli("status", "--json").code == 0 and len(list(home.backups_dir.glob("*.db"))) == 1


def test_fresh_database_is_not_backed_up(tmp_path):
    url = f"sqlite:///{tmp_path / 'state' / 'ajs.db'}"
    assert run_migrations(url) is None
    assert not (tmp_path / "backups").exists()


def test_database_from_a_newer_version_is_refused(home, cli):
    from ajs.db import SchemaTooNew

    _stamp(home.db_file, "0999")
    for argv in (("status",), ("offers", "list"), ("db", "migrate")):
        result = cli(*argv)
        assert result.code == 1, argv
        assert "created by a newer version of Agentic Job Search; update the project (git pull)" in result.err
        assert "Traceback" not in result.err
    data = cli("status", "--json").json()
    assert data["ok"] is False and data["exit_code"] == 1 and "newer version" in data["error"]
    assert current_revision(home.db_file) == "0999"  # untouched
    assert not home.backups_dir.exists() or not list(home.backups_dir.glob("*.db"))
    import pytest

    with pytest.raises(SchemaTooNew):
        ensure_migrated(home)


def test_db_migrate_reports_the_backup(home, cli):
    from alembic import command

    from ajs.db import _alembic_config

    home.db_file.unlink()
    command.upgrade(_alembic_config(f"sqlite:///{home.db_file}"), "0002")
    data = cli("db", "migrate", "--json").json()
    assert data["before"] == "0002" and data["after"] == head_revision()
    assert data["backup"] and data["backup"].endswith(f"-pre-{head_revision()}.db")
