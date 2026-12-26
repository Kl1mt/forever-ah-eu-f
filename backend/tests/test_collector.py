from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest

from fah.blizzard.client import ApiResponse
from fah.collector import maintenance, poller
from fah.config import Settings
from fah.db.migrate import migrate
from fah.pipeline import run
from fah.status import gather, render
from tests.conftest import FIXTURES

pytestmark = pytest.mark.db

TS = datetime(2026, 12, 15, 12, 3, 28, tzinfo=UTC)
BODIES = {
    "auctions": (FIXTURES / "auctions_111.json").read_bytes(),
    "commodities": (FIXTURES / "commodities_111.json").read_bytes(),
}


class FakeClient:
    """Serves the fixture bodies as the latest snapshot at `self.ts`."""

    def __init__(self, ts: datetime) -> None:
        self.ts = ts
        self.calls: list[tuple[str, datetime | None]] = []

    def get(
        self, path: str, namespace: str, *, if_modified_since: datetime | None = None
    ) -> ApiResponse:
        self.calls.append((path, if_modified_since))
        if if_modified_since is not None and if_modified_since >= self.ts:
            return ApiResponse(304, self.ts, b"", 0.0, {})
        kind = "commodities" if path.endswith("/commodities") else "auctions"
        return ApiResponse(200, self.ts, BODIES[kind], 0.0, {})


@pytest.fixture
def mdb(db: psycopg.Connection) -> psycopg.Connection:
    migrate(db)
    return db


def _poll(conn: psycopg.Connection, client: Any, root: Path) -> list[poller.PollOutcome]:
    return poller.poll_all(conn, client, root=root, ruleset_id=2, houses=(111,))


def test_poll_cycle(mdb: psycopg.Connection, tmp_path: Path) -> None:
    client = FakeClient(TS)
    out = _poll(mdb, client, tmp_path)
    assert [(o.kind, o.status) for o in out] == [
        ("auctions", "processed"),
        ("commodities", "processed"),
    ]
    assert client.calls[0] == ("/data/wow/ruleset/2/auctions/111", None)
    # next cycle: If-Modified-Since is the stored snapshot time, answer 304
    out = _poll(mdb, client, tmp_path)
    assert [o.status for o in out] == ["not_modified", "not_modified"]
    assert client.calls[-1] == ("/data/wow/ruleset/2/auctions/111/commodities", TS)
    jobs = mdb.execute("SELECT job, status FROM job_run ORDER BY job_run_id").fetchall()
    assert jobs == [("poll", "ok"), ("pipeline", "ok"), ("pipeline", "ok"), ("poll", "ok")]
    assert mdb.execute("SELECT count(*) FROM job_run WHERE job = 'pipeline'").fetchone() == (2,)
    setting = mdb.execute("SELECT value->>'newest_ts' FROM setting WHERE key = 'collector'")
    assert setting.fetchone() == (TS.isoformat(),)


def test_crash_recovered_on_next_poll(
    mdb: psycopg.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = FakeClient(TS)

    def crash(*a: Any, **kw: Any) -> Any:
        raise RuntimeError("killed between archive and commit")

    monkeypatch.setattr(run, "store", crash)
    out = _poll(mdb, client, tmp_path)
    assert [o.status for o in out] == ["error", "error"]
    assert mdb.execute("SELECT count(*) FROM snapshot").fetchone() == (0,)
    failed = mdb.execute("SELECT count(*) FROM job_run WHERE status = 'failed'").fetchone()
    assert failed == (3,)  # two pipeline runs and the poll
    monkeypatch.undo()

    out = _poll(mdb, client, tmp_path)  # Blizzard answers 304; the archive is processed
    assert [o.status for o in out] == ["not_modified", "not_modified"]
    assert [r.status for o in out for r in o.results] == ["processed", "processed"]
    assert mdb.execute("SELECT count(*) FROM snapshot").fetchone() == (2,)


def test_unchanged_and_new_snapshot(mdb: psycopg.Connection, tmp_path: Path) -> None:
    client = FakeClient(TS)
    _poll(mdb, client, tmp_path)

    class Old(FakeClient):
        def get(
            self, path: str, namespace: str, *, if_modified_since: datetime | None = None
        ) -> ApiResponse:
            return ApiResponse(200, TS, b"{}", 0.0, {})  # ignores If-Modified-Since

    assert [o.status for o in _poll(mdb, Old(TS), tmp_path)] == ["unchanged", "unchanged"]
    client.ts = TS + timedelta(hours=1)
    assert [o.status for o in _poll(mdb, client, tmp_path)] == ["processed", "processed"]
    prev = mdb.execute("SELECT DISTINCT prev_ts FROM snapshot WHERE ts > %s", (TS,)).fetchall()
    assert prev == [(TS,)]
    later = TS + timedelta(hours=1)
    assert poller.newest_snapshots(mdb, (111, 114)) == [later, later, None, None]


def test_collector_stale(mdb: psycopg.Connection, tmp_path: Path) -> None:
    none = poller.collector_stale(mdb, (111,))
    assert none.stale and none.streams == {"111:auctions": None, "111:commodities": None}
    _poll(mdb, FakeClient(TS), tmp_path)
    assert not poller.collector_stale(mdb, (111,), TS + timedelta(minutes=99)).stale
    late = poller.collector_stale(mdb, (111,), TS + timedelta(minutes=101))
    assert late.stale and late.newest_ts == TS
    assert late.streams == {"111:auctions": 101.0, "111:commodities": 101.0}
    # a house that is configured and has no snapshot is stale, whatever the others hold
    two = poller.collector_stale(mdb, (111, 114), TS + timedelta(minutes=99))
    assert two.stale and sorted(two.streams) == ["114:auctions", "114:commodities"]
    stored = mdb.execute(
        "SELECT value->'stale', value->'stale_streams' FROM setting WHERE key = 'collector'"
    ).fetchone()
    assert stored is not None and stored[1] in ([], ["111:auctions", "111:commodities"])


def test_maintenance_and_status(mdb: psycopg.Connection, tmp_path: Path) -> None:
    settings = replace(Settings(), data_dir=tmp_path)
    _poll(mdb, FakeClient(TS), tmp_path / "raw")
    now = datetime(2026, 12, 16, 4, 30, tzinfo=UTC)  # 05:30 Paris
    assert maintenance.daily_due(mdb, now)
    detail = maintenance.run_daily(mdb, settings, now)
    # the next eight days: December's monthly partition while it exists (made by 0002
    # when the tests run in December 2026), else week pieces
    assert detail["partitions"] in (
        ["sku_hour_202612"],
        ["sku_hour_20261214", "sku_hour_20261221"],
    )
    assert detail["prune_json"] == {"files": 0, "dirs": 0}  # 2026-12-15 is within 3 days
    assert detail["hourly_retention"]["dropped"] == []
    assert detail["tables"]["sku_hour"] > 0
    # job_run.started_at is the database's clock, so due-ness is checked in real time
    real = datetime.now(UTC)
    assert not maintenance.daily_due(mdb, real)
    assert maintenance.daily_due(mdb, real + timedelta(days=1, hours=1))

    later = maintenance.run_daily(mdb, settings, now + timedelta(days=3))
    assert later["prune_json"] == {"files": 2, "dirs": 2}  # both streams' 12-15 directories
    assert later["prune_norm"] == {"files": 0, "dirs": 0}  # kept 14 days

    text = render(gather(mdb, settings))
    assert "111/auctions" in text and "collector_stale:" in text


def test_the_daily_job_forgets_old_records_of_the_addon(
    mdb: psycopg.Connection, tmp_path: Path
) -> None:
    """Spec 13 section 9: they are kept 90 days from the beginning of their session."""
    now = datetime(2027, 3, 1, 4, 30, tzinfo=UTC)
    began = {days: int((now - timedelta(days=days)).timestamp()) for days in (89, 91)}
    for session in began.values():
        mdb.execute(
            "INSERT INTO addon_record (user_id, record_id, guid, ts, kind)"
            " SELECT 1, 'AAAA0001-' || %(s)s || '-' || n, 'Player-1-0000000A',"
            " to_timestamp(%(s)s + n), CASE n WHEN 0 THEN 'session' ELSE 'close' END"
            " FROM generate_series(0, 2) n",
            {"s": session},
        )
    detail = maintenance.run_daily(mdb, replace(Settings(), data_dir=tmp_path), now)
    assert detail["addon_records_pruned"] == 3
    left = mdb.execute("SELECT DISTINCT split_part(record_id, '-', 2)::bigint FROM addon_record")
    assert left.fetchall() == [(began[89],)]


def test_raw_bodies_are_kept_3_days(mdb: psycopg.Connection, tmp_path: Path) -> None:
    """Spec 01 section 3: the untouched body is "Kept 3 days". (P15, area K: the suite
    passed with 2.) The bodies of 2026-12-15 are still there on the 18th and go on the
    19th."""
    settings = replace(Settings(), data_dir=tmp_path)
    _poll(mdb, FakeClient(TS), tmp_path / "raw")
    day3 = datetime(2026, 12, 18, 4, 30, tzinfo=UTC)
    assert maintenance.run_daily(mdb, settings, day3)["prune_json"] == {"files": 0, "dirs": 0}
    day4 = maintenance.run_daily(mdb, settings, day3 + timedelta(days=1))
    assert day4["prune_json"] == {"files": 2, "dirs": 2}


def test_the_daily_job_marks_a_disk_over_80_percent(
    mdb: psycopg.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Spec 10 section 5: the daily job "records table sizes and disk use in
    `diagnostic`"; the limit is the `disk` alert's, 80% of the data volume. (P15, area
    K: no test of the mark; the suite passed with 85%.)"""
    settings = replace(Settings(), data_dir=tmp_path)
    now = datetime(2026, 12, 16, 4, 30, tzinfo=UTC)
    for pct, ok in ((79.9, True), (80.1, False)):
        disk = {"path": str(tmp_path), "total": 1000, "used": 0, "free": 0, "used_pct": pct}
        monkeypatch.setattr(maintenance, "disk_use", lambda path, disk=disk: disk)
        maintenance.run_daily(mdb, settings, now)
        row = mdb.execute(
            "SELECT ok, result->'disk'->>'used_pct' FROM diagnostic WHERE name = 'sizes'"
            " ORDER BY diagnostic_id DESC LIMIT 1"
        ).fetchone()
        assert row == (ok, str(pct))
