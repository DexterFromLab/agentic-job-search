"""`ajs db query` is read-only; backups are timestamped copies."""

import sqlite3

import pytest

from ajs.services.errors import ServiceError
from ajs.services.maintenance import backup_database, query_readonly


def test_query_reads(home, seeded):
    result = query_readonly(home.db_file, "SELECT id, title FROM offers WHERE id = ?", [seeded["offer"]])
    assert result["columns"] == ["id", "title"]
    assert result["rows"] == [[seeded["offer"], "Robotics Integration Engineer"]]


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM offers",
        "UPDATE offers SET title = 'x'",
        "INSERT INTO tags (name) VALUES ('x')",
        "DROP TABLE offers",
        "CREATE TABLE x (a)",
        "PRAGMA query_only = OFF; DELETE FROM offers",
        "ATTACH DATABASE ':memory:' AS other",
    ],
)
def test_query_refuses_writes(home, seeded, sql):
    with pytest.raises(ServiceError):
        query_readonly(home.db_file, sql)
    with sqlite3.connect(home.db_file) as connection:
        assert connection.execute("SELECT count(*) FROM offers").fetchone()[0] == 2
        assert connection.execute("SELECT count(*) FROM sqlite_master WHERE name = 'x'").fetchone()[0] == 0


def test_query_limit_truncates(home, seeded):
    result = query_readonly(home.db_file, "SELECT id FROM offers", limit=1)
    assert result["row_count"] == 1 and result["truncated"] is True


def test_db_cli_query_and_backup(home, seeded, cli):
    result = cli("db", "query", "SELECT count(*) AS n FROM offers", "--json")
    assert result.code == 0 and result.json()["rows"] == [[2]]
    refused = cli("db", "query", "DELETE FROM offers")
    assert refused.code == 1 and "readonly" in refused.err.replace("-", "").replace(" ", "")
    backup = cli("db", "backup", "--label", "before import", "--json")
    assert backup.code == 0, backup.err
    path = backup.json()["backup"]
    assert path.startswith(str(home.backups_dir)) and path.endswith("-before-import.db")
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT count(*) FROM offers").fetchone()[0] == 2


def test_backup_names_do_not_collide(home):
    first = backup_database(home)
    second = backup_database(home)
    assert first != second and first.is_file() and second.is_file()
