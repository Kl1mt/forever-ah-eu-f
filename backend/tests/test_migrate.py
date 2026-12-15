from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

from fah.db.migrate import MigrationError, discover, migrate


def test_discover_bundled_migrations() -> None:
    migrations = discover()
    assert migrations[0].version == 1
    assert [m.version for m in migrations] == sorted(m.version for m in migrations)


def test_bad_file_name(tmp_path: Path) -> None:
    (tmp_path / "1_x.sql").write_text("SELECT 1;")
    with pytest.raises(MigrationError):
        discover(tmp_path)


@pytest.mark.db
def test_migrate_seeds_houses_and_is_idempotent(db: psycopg.Connection) -> None:
    applied = migrate(db)
    assert applied[0] == 1
    assert migrate(db) == []
    rows = db.execute(
        "SELECT house_id, ruleset, faction, cut_bps, deposit_mult, enabled "
        "FROM house ORDER BY house_id"
    ).fetchall()
    assert rows == [
        (111, "normal", "alliance", 500, 1, True),
        (114, "normal", "horde", 500, 1, True),
        (117, "normal", "blackwater", 1500, 5, True),
    ]
    tables = {
        r[0]
        for r in db.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
        )
    }
    assert {"schema_migrations", "house", "setting", "job_run", "diagnostic"} <= tables


@pytest.mark.db
def test_changed_migration_is_refused(db: psycopg.Connection, tmp_path: Path) -> None:
    f = tmp_path / "0001_one.sql"
    f.write_text("CREATE TABLE t (a INT);")
    assert migrate(db, tmp_path) == [1]
    f.write_text("CREATE TABLE t (a BIGINT);")
    with pytest.raises(MigrationError, match="changed"):
        migrate(db, tmp_path)


@pytest.mark.db
def test_failed_migration_rolls_back(db: psycopg.Connection, tmp_path: Path) -> None:
    (tmp_path / "0001_ok.sql").write_text("CREATE TABLE a (x INT);")
    (tmp_path / "0002_bad.sql").write_text("CREATE TABLE b (x INT); SELECT nope;")
    with pytest.raises(psycopg.Error):
        migrate(db, tmp_path)
    versions = [r[0] for r in db.execute("SELECT version FROM schema_migrations")]
    assert versions == [1]
    assert db.execute("SELECT to_regclass('b')").fetchone() == (None,)
