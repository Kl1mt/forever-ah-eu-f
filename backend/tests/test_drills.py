"""P13 failure drills: each failure ends with a consistent database and the next
poll resumes by itself (results recorded in STATUS.md, P13 hand-off).

Kill points, a dead database connection, a full disk, Blizzard errors, a cut-off body,
a corrupt state file, a month without a partition. The worker's own loop (a fresh
connection per cycle, every exception caught) is what `_cycle` imitates."""

from __future__ import annotations

import errno
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest

from fah.blizzard.client import ApiResponse, BlizzardError
from fah.collector import archive, poller
from fah.db import jobs
from fah.db.migrate import migrate
from fah.pipeline import run
from fah.pipeline import state as state_files
from tests.conftest import FIXTURES

pytestmark = pytest.mark.db

TS = datetime(2026, 12, 15, 12, 3, 28, tzinfo=UTC)
BODIES = {
    "auctions": (FIXTURES / "auctions_111.json").read_bytes(),
    "commodities": (FIXTURES / "commodities_111.json").read_bytes(),
}


class Blizzard:
    """The latest snapshot at `ts`, unless `fail` returns a response or raises."""

    def __init__(self, ts: datetime) -> None:
        self.ts = ts
        self.fail: Callable[[str], ApiResponse | None] | None = None

    def get(
        self, path: str, namespace: str, *, if_modified_since: datetime | None = None
    ) -> ApiResponse:
        kind = "commodities" if path.endswith("/commodities") else "auctions"
        if self.fail is not None and (resp := self.fail(kind)) is not None:
            return resp
        if if_modified_since is not None and if_modified_since >= self.ts:
            return ApiResponse(304, self.ts, b"", 0.0, {})
        return ApiResponse(200, self.ts, BODIES[kind], 0.0, {})


@pytest.fixture
def url(db: psycopg.Connection, db_url: str) -> str:
    migrate(db)
    return db_url


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """The raw archive root; the data directory (state files) is its parent."""
    return tmp_path / "raw"


def _cycle(
    url: str, client: Any, root: Path, now: Callable[[], datetime] | None = None
) -> list[str]:
    """One worker cycle: a fresh connection, poll every stream, survive anything.
    `now` is the poller's clock for a drill whose snapshot times are not in the past."""
    clock = now or (lambda: datetime.now(UTC))
    try:
        with psycopg.connect(url, autocommit=True) as conn:
            out = poller.poll_all(conn, client, root=root, ruleset_id=2, houses=(111,), now=clock)
            return [o.status for o in out]
    except Exception as exc:  # the worker logs it and goes on
        return [f"cycle failed: {type(exc).__name__}"]


def _consistent(url: str, n_snapshots: int) -> None:
    """Every snapshot row has its hourly rows and nothing is half written."""
    with psycopg.connect(url) as c:
        assert c.execute("SELECT count(*) FROM snapshot").fetchone() == (n_snapshots,)
        orphans = c.execute(
            "SELECT count(*) FROM sku_hour h LEFT JOIN snapshot s USING (snapshot_id)"
            " WHERE s.snapshot_id IS NULL"
        ).fetchone()
        assert orphans == (0,)
        empty = c.execute(
            "SELECT count(*) FROM snapshot s WHERE NOT EXISTS"
            " (SELECT 1 FROM sku_hour h WHERE h.snapshot_id = s.snapshot_id)"
        ).fetchone()
        assert empty == (0,)


# ---------------------------------------------------------------- the database


def test_database_connection_lost_mid_pipeline(
    url: str, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The database restarts while the pipeline writes: the transaction is lost, the
    next cycle (new connection) processes the snapshot from the archive."""
    original = run.store

    def store_then_restart(conn: psycopg.Connection, **kw: Any) -> Any:
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute("SELECT pg_terminate_backend(%s)", (conn.info.backend_pid,))
        return original(conn, **kw)

    monkeypatch.setattr(run, "store", store_then_restart)
    client = Blizzard(TS)
    assert _cycle(url, client, root) == ["cycle failed: OperationalError"]
    _consistent(url, 0)
    monkeypatch.setattr(run, "store", original)

    statuses = _cycle(url, client, root)
    assert statuses == ["not_modified", "processed"]  # auctions recovered, then fetched
    _consistent(url, 2)
    with psycopg.connect(url, autocommit=True) as c:
        # the runs that lost their connection stay 'running' until marked abandoned
        stuck = c.execute("SELECT count(*) FROM job_run WHERE status = 'running'").fetchone()
        assert stuck == (2,)  # the poll and the auctions pipeline run
        c.execute("UPDATE job_run SET started_at = started_at - interval '3 hours'")
        assert jobs.close_abandoned(c) == 2
        assert c.execute("SELECT count(*) FROM job_run WHERE status = 'running'").fetchone() == (0,)


def test_api_pool_survives_a_database_restart(url: str) -> None:
    from fah.api.app import make_pool
    from fah.config import Secret, Settings

    pool = make_pool(Settings(database_url=Secret(url)), open_now=True)
    try:
        with pool.connection() as c:
            pid = c.info.backend_pid
        with psycopg.connect(url, autocommit=True) as admin:
            admin.execute("SELECT pg_terminate_backend(%s)", (pid,))
        with pool.connection() as c:  # the dead connection is replaced, no error
            assert c.execute("SELECT 1").fetchone() == (1,)
    finally:
        pool.close()


# ---------------------------------------------------------------- the worker


@pytest.mark.parametrize("point", ["after_raw", "after_norm", "in_store", "after_commit"])
def test_worker_killed_mid_snapshot(
    url: str, root: Path, monkeypatch: pytest.MonkeyPatch, point: str
) -> None:
    """A kill at each step (raised as SystemExit, which nothing catches, like SIGKILL
    leaves the files and rows as they were at that moment)."""

    def kill(*a: Any, **kw: Any) -> Any:
        raise SystemExit("killed")

    if point == "after_raw":
        monkeypatch.setattr(run, "normalize", kill)
    elif point == "after_norm":
        monkeypatch.setattr(run, "process_frame", kill)
    elif point == "in_store":
        monkeypatch.setattr(run, "insert_hour_rows", kill)
    else:
        monkeypatch.setattr(state_files, "write_state", kill)

    client = Blizzard(TS)
    with pytest.raises(SystemExit), psycopg.connect(url, autocommit=True) as conn:
        poller.poll_all(conn, client, root=root, ruleset_id=2, houses=(111,))
    monkeypatch.undo()
    _consistent(url, 1 if point == "after_commit" else 0)

    # restart: the first cycle recovers the archived auctions snapshot, fetches the rest
    assert _cycle(url, client, root) == ["not_modified", "processed"]
    _consistent(url, 2)
    # the next hour has flows, except after a kill between commit and state file
    client.ts = TS + timedelta(hours=1)
    assert _cycle(url, client, root) == ["processed", "processed"]
    with psycopg.connect(url) as c:
        flows = c.execute(
            "SELECT kind, flows_done FROM snapshot WHERE ts = %s ORDER BY kind", (client.ts,)
        ).fetchall()
    assert flows == [("auctions", point != "after_commit"), ("commodities", True)]
    _consistent(url, 4)


# ---------------------------------------------------------------- the disk


def test_disk_full_when_writing_the_archive(
    url: str, root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_space(path: Path, write: Any) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(archive, "atomic_write", no_space)
    client = Blizzard(TS)
    assert _cycle(url, client, root) == ["error", "error"]
    _consistent(url, 0)
    assert list(root.rglob("*.zst")) == [] and list(root.rglob("*.parquet")) == []
    monkeypatch.undo()
    # space freed: Blizzard still serves the snapshot and nothing claims it was seen
    assert _cycle(url, client, root) == ["processed", "processed"]
    _consistent(url, 2)


# ---------------------------------------------------------------- Blizzard


def _error(status: int) -> Callable[[str], ApiResponse | None]:
    def fail(kind: str) -> ApiResponse | None:
        if status == 404:
            return ApiResponse(404, None, b"", 0.0, {})
        # 401 twice, 429 and 500 after the client's retries all end as BlizzardError
        raise BlizzardError(f"GET failed with HTTP {status}", status)

    return fail


@pytest.mark.parametrize("status", [401, 404, 429, 500])
def test_blizzard_errors(url: str, root: Path, status: int) -> None:
    client = Blizzard(TS)
    client.fail = _error(status)
    assert _cycle(url, client, root) == ["error", "error"]
    with psycopg.connect(url) as c:
        assert c.execute(
            "SELECT status FROM job_run WHERE job = 'poll' ORDER BY job_run_id DESC LIMIT 1"
        ).fetchone() == ("failed",)
    _consistent(url, 0)
    client.fail = None
    assert _cycle(url, client, root) == ["processed", "processed"]
    _consistent(url, 2)


def test_truncated_body_is_fetched_again(url: str, root: Path) -> None:
    client = Blizzard(TS)
    cut = BODIES["auctions"][: len(BODIES["auctions"]) // 2]
    client.fail = lambda kind: ApiResponse(200, TS, cut, 0.0, {}) if kind == "auctions" else None
    assert _cycle(url, client, root) == ["error", "processed"]
    # nothing archived for the cut body, so If-Modified-Since did not move
    assert archive.list_snapshots(root, "json", 111, "auctions") == []
    client.fail = None
    assert _cycle(url, client, root) == ["processed", "not_modified"]
    _consistent(url, 2)


def test_unreadable_archived_body_does_not_block_the_stream(url: str, root: Path) -> None:
    """An archived raw body that no longer parses (disk damage, or a cut body archived
    before P13): recorded as drift once and skipped, the stream goes on."""
    archive.write_raw_json(root, 111, "auctions", TS, b'{"auctions": [')
    client = Blizzard(TS + timedelta(hours=1))
    assert _cycle(url, client, root) == ["processed", "processed"]
    with psycopg.connect(url) as c:
        assert run.drift_recorded(c, 111, "auctions", TS)
    assert _cycle(url, client, root) == ["not_modified", "not_modified"]


# ---------------------------------------------------------------- state and partitions


def test_corrupt_state_file(url: str, root: Path) -> None:
    client = Blizzard(TS)
    _cycle(url, client, root)
    path = state_files.state_path(root.parent, 111, "auctions")
    assert path.is_file()
    path.write_bytes(b"not a parquet file")
    client.ts = TS + timedelta(hours=1)
    assert _cycle(url, client, root) == ["processed", "processed"]
    client.ts = TS + timedelta(hours=2)
    assert _cycle(url, client, root) == ["processed", "processed"]
    with psycopg.connect(url) as c:
        rows = c.execute(
            "SELECT ts, flows_done, lifecycle->>'state' FROM snapshot"
            " WHERE kind = 'auctions' ORDER BY ts"
        ).fetchall()
    # the damaged state costs one transition its flows; the file is rebuilt
    assert [r[1:] for r in rows] == [(False, "first"), (False, "missing"), (True, "ok")]
    _consistent(url, 6)


def test_month_boundary_without_a_partition(url: str, root: Path) -> None:
    jan = datetime(2027, 1, 31, 23, 3, 28, tzinfo=UTC)
    feb = jan + timedelta(hours=1)
    with psycopg.connect(url, autocommit=True) as c:
        for name in ("sku_hour_202701", "sku_hour_202702", "sku_hour_20270125"):
            c.execute(f"DROP TABLE IF EXISTS {name}")
    client = Blizzard(jan)

    def clock() -> datetime:  # P15: a `Last-Modified` ahead of the poller's clock is refused
        return client.ts + timedelta(seconds=30)

    assert _cycle(url, client, root, clock) == ["processed", "processed"]
    client.ts = feb  # no maintenance ran: the pipeline creates February itself
    assert _cycle(url, client, root, clock) == ["processed", "processed"]
    with psycopg.connect(url) as c:
        parts = c.execute(
            "SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid"
            " WHERE i.inhparent = 'sku_hour'::regclass ORDER BY 1"
        ).fetchall()
        # week pieces: Monday 25 January to the month's end, then 1 to 8 February
        assert ("sku_hour_20270125",) in parts and ("sku_hour_20270201",) in parts
        flows = c.execute("SELECT bool_and(flows_done) FROM snapshot WHERE ts = %s", (feb,))
        assert flows.fetchone() == (True,)
    _consistent(url, 4)


# ---------------------------------------------------------------- schema drift (task 3)


def test_schema_drift_drill(url: str, root: Path) -> None:
    """A snapshot with a renamed field is rejected, kept for inspection and alerted;
    collection resumes when the format returns, and the alert clears."""
    from fah.alerts import engine
    from fah.config import Secret, Settings

    settings = Settings(database_url=Secret(url), data_dir=root.parent, houses=(111,))
    renamed = BODIES["commodities"].replace(b'"unit_price"', b'"price"')
    assert renamed != BODIES["commodities"]
    client = Blizzard(TS)
    assert _cycle(url, client, root) == ["processed", "processed"]

    t2 = TS + timedelta(hours=1)
    client.ts = t2
    client.fail = lambda kind: (
        ApiResponse(200, t2, renamed, 0.0, {}) if kind != "auctions" else None
    )
    assert _cycle(url, client, root) == ["processed", "drift"]
    # kept for inspection: the raw body is archived, nothing normalized or stored
    raw = archive.list_snapshots(root, "json", 111, "commodities")
    assert [s.ts for s in raw] == [TS, t2]
    assert archive.read_raw_json(raw[-1].path) == renamed
    assert [s.ts for s in archive.list_snapshots(root, "norm", 111, "commodities")] == [TS]
    with psycopg.connect(url, autocommit=True) as c:
        err = c.execute(
            "SELECT result->>'error' FROM diagnostic WHERE name = 'schema_drift'"
        ).fetchall()
        assert len(err) == 1 and "unit_price" in err[0][0]
        engine.run_builtin(c, settings, t2 + timedelta(minutes=5), webhook=False)
        active = [(a["kind"], a["subject"]) for a in engine.active_builtin(c)]
        assert ("schema_drift", "111:commodities") in active
        event = c.execute("SELECT kind, subject FROM alert_event WHERE kind = 'schema_drift'")
        assert event.fetchall() == [("schema_drift", "111:commodities")]

    # the same body again (this fake ignores If-Modified-Since): not processed, not
    # re-recorded; recovery skips the drifted body
    assert _cycle(url, client, root) == ["not_modified", "unchanged"]
    with psycopg.connect(url) as c:
        n = c.execute("SELECT count(*) FROM diagnostic WHERE name = 'schema_drift'").fetchone()
        assert n == (1,)

    # the format returns with the next snapshot
    t3 = TS + timedelta(hours=2)
    client.ts, client.fail = t3, None
    assert _cycle(url, client, root) == ["processed", "processed"]
    with psycopg.connect(url, autocommit=True) as c:
        flows = c.execute(
            "SELECT prev_ts, flows_done FROM snapshot WHERE kind = 'commodities' AND ts = %s",
            (t3,),
        ).fetchone()
        assert flows == (TS, True)  # two hours from the last good one: flows kept
        engine.run_builtin(c, settings, t3 + timedelta(minutes=5), webhook=False)
        assert "schema_drift" not in [a["kind"] for a in engine.active_builtin(c)]
    _consistent(url, 5)
