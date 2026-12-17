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
    "local_rules", "session_notes", "mail_messages", "application_packages", "approvals", "submissions",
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


def test_ensure_migrated_is_idempotent(home):
    assert current_revision(home.db_file) == head_revision()
    assert ensure_migrated(home) is False


def test_db_migrate_command_reports_up_to_date(home, cli):
    result = cli("db", "migrate", "--json")
    assert result.code == 0, result.err
    data = result.json()
    assert data["before"] == data["after"] == head_revision()
    assert data["backup"] is None
