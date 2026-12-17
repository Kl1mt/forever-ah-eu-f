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


@pytest.mark.db
def test_market_schema_and_partitions(db: psycopg.Connection) -> None:
    migrate(db)
    parts = {
        r[0]
        for r in db.execute(
            "SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid "
            "WHERE i.inhparent = 'sku_hour'::regclass"
        )
    }
    # 0002 made the current and the next month; 0016 dropped the empty future one
    assert len(parts) == 1
    # week pieces (UTC Monday to Monday, clipped to the month), idempotent
    name = db.execute("SELECT ensure_sku_hour_partition('2031-03-31 23:30+00')").fetchone()
    assert name == ("sku_hour_20310331",)  # Monday 31 March, one day long
    assert db.execute("SELECT ensure_sku_hour_partition('2031-03-31 00:00+00')").fetchone() == (
        "sku_hour_20310331",
    )
    names = [
        r[0]
        for r in db.execute(
            "SELECT ensure_sku_hour_partitions('2031-02-26 12:00+00', '2031-03-12 00:00+00')"
        )
    ]
    # Wed 26 Feb: piece 24 Feb to 1 Mar; 1 Mar (Saturday) to Monday 3 Mar; then weeks
    assert names == [
        "sku_hour_20310224",
        "sku_hour_20310301",
        "sku_hour_20310303",
        "sku_hour_20310310",
    ]
    db.execute(
        "INSERT INTO sku_hour (house_id, sku_id, ts, snapshot_id, qty, n_auctions, n_bid_only,"
        " qty_5pct, qty_10pct, qty_25pct) VALUES (111, 1, '2031-03-31 23:59:59+00', 1,"
        " 0, 0, 0, 0, 0, 0), (111, 1, '2031-03-02 23:59:59+00', 1, 0, 0, 0, 0, 0, 0)"
    )
    rows = db.execute("SELECT tableoid::regclass::text FROM sku_hour ORDER BY ts").fetchall()
    assert rows == [("sku_hour_20310301",), ("sku_hour_20310331",)]
    # a month that already has a monthly partition (made before 0016) keeps it
    db.execute(
        "CREATE TABLE sku_hour_203205 PARTITION OF sku_hour"
        " FOR VALUES FROM ('2032-05-01 00:00+00') TO ('2032-06-01 00:00+00')"
    )
    assert db.execute("SELECT ensure_sku_hour_partition('2032-05-17 10:00+00')").fetchone() == (
        "sku_hour_203205",
    )
    persistence = db.execute(
        "SELECT relpersistence FROM pg_class WHERE relname = 'book_level'"
    ).fetchone()
    assert persistence == ("u",)
