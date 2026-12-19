"""P15 review, area A.1 (collection, archive, worker loop): one test per finding of
`docs/plan/review-P15.md`. Each failed before its fix for the reason the finding names."""

from __future__ import annotations

import signal
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest

from fah import worker
from fah.alerts import engine as alerts
from fah.analytics import latest, rollup, stats_job
from fah.blizzard.client import ApiResponse, BlizzardClient
from fah.collector import archive, maintenance, poller
from fah.collector.maintenance import daily_due as real_daily_due
from fah.config import ConfigError, Secret, Settings
from fah.db import backup
from fah.db.migrate import migrate
from fah.pipeline import run
from fah.strategy import generate
from tests.conftest import FIXTURES

TS = datetime(2026, 12, 15, 12, 3, 28, tzinfo=UTC)
HOUR = timedelta(hours=1)
BODIES = {
    "auctions": (FIXTURES / "auctions_111.json").read_bytes(),
    "commodities": (FIXTURES / "commodities_111.json").read_bytes(),
}


class Blizzard:
    """The latest snapshot at `ts`; `calls` lists the kinds that were fetched."""

    def __init__(self, ts: datetime) -> None:
        self.ts = ts
        self.calls: list[str] = []

    def get(
        self, path: str, namespace: str, *, if_modified_since: datetime | None = None
    ) -> ApiResponse:
        kind = "commodities" if path.endswith("/commodities") else "auctions"
        self.calls.append(kind)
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


def _cycle(url: str, client: Any, root: Path) -> list[str]:
    with psycopg.connect(url, autocommit=True) as conn:
        out = poller.poll_all(conn, client, root=root, ruleset_id=2, houses=(111,))
        return [o.status for o in out]


def _auction_rows(url: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(url) as c:
        return c.execute(
            "SELECT ts, prev_ts, flows_done FROM snapshot WHERE kind = 'auctions' ORDER BY ts"
        ).fetchall()


def _archived(root: Path, form: archive.Form = "json") -> list[datetime]:
    return [s.ts for s in archive.list_snapshots(root, form, 111, "auctions")]


# ---------------------------------------------------------------- A-3


def _refuse(url: str, ts: datetime | None) -> None:
    """Make the database refuse the snapshot at `ts` (a failed database step, so its
    recovery fails on every poll), or accept every snapshot again with None. Until P15
    session 3 these tests damaged the normalized file instead; recovery now falls back
    to the raw body then (`test_a3_damaged_normalized_file_falls_back_to_the_raw_body`)."""
    with psycopg.connect(url, autocommit=True) as c:
        c.execute("ALTER TABLE snapshot DROP CONSTRAINT IF EXISTS refused")
        if ts is not None:
            c.execute(
                f"ALTER TABLE snapshot ADD CONSTRAINT refused CHECK (ts <> '{ts.isoformat()}')"
            )


@pytest.mark.db
def test_a3_failing_recovery_does_not_stop_the_fetch(url: str, root: Path) -> None:
    """A snapshot left in the archive that the database refuses: recovery raises on
    every poll. The GET used to be skipped, so the stream's later snapshots were never
    fetched and were lost when Blizzard replaced them."""
    client = Blizzard(TS)
    assert _cycle(url, client, root) == ["processed", "processed"]
    t1, t2 = TS + HOUR, TS + 2 * HOUR
    archive.write_raw_json(root, 111, "auctions", t1, BODIES["auctions"])
    _refuse(url, t1)

    client.ts, client.calls = t2, []
    assert _cycle(url, client, root) == ["error", "processed"]
    assert client.calls == ["auctions", "commodities"]  # the GET happened
    assert _archived(root) == [TS, t1, t2]  # and the new body is kept
    # not processed ahead of the older snapshot: recovery works in time order
    assert _auction_rows(url) == [(TS, None, False)]
    with psycopg.connect(url) as c:
        status, detail = c.execute(
            "SELECT status, detail FROM job_run WHERE job = 'poll' ORDER BY job_run_id DESC LIMIT 1"
        ).fetchone()  # type: ignore[misc]
    assert status == "failed"
    assert detail["streams"][0]["status"] == "error"
    assert detail["streams"][0]["error"].startswith("recovery failed: ")

    # Blizzard answers 304 now; the failing recovery is still reported
    assert _cycle(url, client, root) == ["error", "not_modified"]
    # the cause is repaired: the backlog is processed from the archive, in order
    _refuse(url, None)
    assert _cycle(url, client, root) == ["not_modified", "not_modified"]
    assert _auction_rows(url) == [(TS, None, False), (t1, TS, True), (t2, t1, True)]
    assert _archived(root, "norm") == [TS, t1, t2]


@pytest.mark.db
def test_a3_cut_body_is_not_archived_while_recovery_fails(url: str, root: Path) -> None:
    """The archive-only path keeps the rule of `run.ingest`: a body that is not JSON is
    not archived, so `If-Modified-Since` stays put and the snapshot is fetched again."""
    client = Blizzard(TS)
    assert _cycle(url, client, root) == ["processed", "processed"]
    t1, t2 = TS + HOUR, TS + 2 * HOUR
    archive.write_raw_json(root, 111, "auctions", t1, BODIES["auctions"])
    _refuse(url, t1)

    class Cut(Blizzard):
        def get(
            self, path: str, namespace: str, *, if_modified_since: datetime | None = None
        ) -> ApiResponse:
            r = super().get(path, namespace, if_modified_since=if_modified_since)
            cut = path.endswith("/111") and r.status == 200
            return (
                ApiResponse(200, r.last_modified, r.body[: len(r.body) // 2], 0.0, {}) if cut else r
            )

    assert _cycle(url, Cut(t2), root) == ["error", "processed"]
    assert _archived(root) == [TS, t1]
    client.ts = t2
    assert _cycle(url, client, root) == ["error", "not_modified"]
    assert _archived(root) == [TS, t1, t2]


# ---------------------------------------------------------------- A-4


@pytest.mark.db
def test_a4_snapshot_paused_by_a_replay_is_not_skipped(url: str, root: Path) -> None:
    """A replay holds the stream, so a new snapshot waits in the archive. When the
    replay ended while the next snapshot was being fetched, that one was processed
    first and the waiting one, now older than the newest processed, was never read."""
    client = Blizzard(TS)
    assert _cycle(url, client, root) == ["processed", "processed"]
    t1, t2 = TS + HOUR, TS + 2 * HOUR
    with psycopg.connect(url, autocommit=True) as replay:
        assert run.try_lock_stream(replay, 111, "auctions")  # a replay starts
        client.ts = t1
        assert _cycle(url, client, root) == ["paused", "processed"]

        class EndsDuringGet(Blizzard):
            def get(
                self, path: str, namespace: str, *, if_modified_since: datetime | None = None
            ) -> ApiResponse:
                if path.endswith("/111"):
                    run.unlock_stream(replay, 111, "auctions")  # the replay ends
                return super().get(path, namespace, if_modified_since=if_modified_since)

        assert _cycle(url, EndsDuringGet(t2), root) == ["paused", "processed"]
    assert _archived(root) == [TS, t1, t2]  # the new body waits behind the older one
    assert _auction_rows(url) == [(TS, None, False)]

    client.ts = t2
    assert _cycle(url, client, root) == ["not_modified", "not_modified"]
    assert _auction_rows(url) == [(TS, None, False), (t1, TS, True), (t2, t1, True)]


# ---------------------------------------------------------------- the worker loop


@pytest.fixture
def cycle(
    url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[worker.Worker, list[str]]:
    """A worker whose steps only record that they ran (`Worker.run` is the real loop).
    Nothing is due except the backup; a test turns on the step it is about."""
    calls: list[str] = []

    def step(name: str) -> Any:
        return lambda *a, **kw: calls.append(name)

    settings = Settings(
        blizzard_client_id="id",
        blizzard_client_secret=Secret("not-a-secret"),
        database_url=Secret(url),
        data_dir=tmp_path,
        houses=(111,),
    )
    monkeypatch.setattr(signal, "signal", lambda *a: None)
    monkeypatch.setattr(worker.Worker, "_load_vendors", lambda self, client: None)
    monkeypatch.setattr(worker.Worker, "_refresh_recipes", lambda self, conn, client: None)
    monkeypatch.setattr(worker, "poll_all", step("poll"))
    monkeypatch.setattr(latest, "run_rates", step("rates"))
    monkeypatch.setattr(rollup, "rollup_due", lambda conn, now: False)
    monkeypatch.setattr(stats_job, "run_stats", step("stats"))
    monkeypatch.setattr(generate, "run_generation", step("generation"))
    monkeypatch.setattr(generate, "home_houses", lambda conn: [])
    monkeypatch.setattr(alerts, "after_snapshot", step("alerts"))
    monkeypatch.setattr(maintenance, "daily_due", lambda conn, now: False)
    monkeypatch.setattr(backup, "backup_due", lambda conn, now, slot: True)
    monkeypatch.setattr(backup, "run_backup", step("backup"))
    monkeypatch.setattr(worker, "newest_snapshots", lambda conn, houses: [])
    monkeypatch.setattr(worker, "run_metadata", step("metadata"))
    return worker.Worker(settings), calls


ALL_STEPS = ["poll", "rates", "stats", "generation", "alerts", "backup", "metadata"]


def _job_runs(url: str, name: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(url) as c:
        return c.execute(
            "SELECT status, error FROM job_run WHERE job = %s ORDER BY job_run_id", (name,)
        ).fetchall()


def _raise(message: str) -> Any:
    def fn(*a: Any, **kw: Any) -> Any:
        raise RuntimeError(message)

    return fn


# ---------------------------------------------------------------- A-5


@pytest.mark.db
def test_a5_failing_rollup_does_not_end_the_cycle(
    cycle: tuple[worker.Worker, list[str]], url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The rollup was not guarded: when it raised, statistics, opportunities, alerts,
    backup and metadata of that cycle were skipped."""
    w, calls = cycle
    monkeypatch.setattr(rollup, "rollup_due", lambda conn, now: True)
    monkeypatch.setattr(rollup, "rollup_recent", _raise("rollup broke"))
    assert w.run(once=True) == 0
    assert calls == ALL_STEPS
    assert _job_runs(url, "rollup") == [("failed", "RuntimeError: rollup broke")]


@pytest.mark.db
def test_a5_failing_maintenance_is_tried_once_per_daily_slot(
    cycle: tuple[worker.Worker, list[str]], url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Maintenance was not guarded either: a failure skipped backup and metadata, and
    it was due again on every cycle (only an `ok` run counts in `daily_due`)."""
    w, calls = cycle
    monkeypatch.setattr(maintenance, "daily_due", real_daily_due)
    monkeypatch.setattr(maintenance, "ensure_partitions", _raise("no partitions"))
    assert w.run(once=True) == 0
    assert calls == ALL_STEPS  # backup and metadata still ran
    failed = ("failed", "RuntimeError: no partitions")
    assert _job_runs(url, "maintenance") == [failed]  # the failed slot is on record

    assert w.run(once=True) == 0  # the next cycle of the same slot: not tried again
    assert _job_runs(url, "maintenance") == [failed]

    slot = maintenance.daily_slot(datetime.now(UTC))
    monkeypatch.setattr(maintenance, "daily_slot", lambda now: slot + timedelta(days=1))
    assert w.run(once=True) == 0  # the next day's slot: tried again
    assert _job_runs(url, "maintenance") == [failed, failed]


# ---------------------------------------------------------------- A-6


@pytest.mark.db
def test_a6_heartbeat_failure_does_not_end_the_loop(
    cycle: tuple[worker.Worker, list[str]], tmp_path: Path
) -> None:
    """`_beat()` ran outside the loop's guard: an `OSError` from the heartbeat file (a
    full disk) ended the worker before it polled or pruned."""
    w, calls = cycle
    (tmp_path / "state").write_text("a file where the state directory should be")
    with pytest.raises(OSError):  # the input really fails
        worker.heartbeat_path(w.settings).parent.mkdir(parents=True, exist_ok=True)
    assert w.run(once=True) == 0
    assert calls == ALL_STEPS


# ---------------------------------------------------------------- A-23


@pytest.mark.db
def test_a23_failed_metadata_run_is_charged_to_the_hourly_caps(
    url: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The caps were charged from the run's result only, so a run that raised after
    making calls was free, and the next cycle started with the full budget again."""
    from fah.metadata import job as metadata

    def run(conn: Any, bz: Any, wh: Any, http: Any, icons: Any, budget: Any, stop: Any) -> Any:
        budget.blizzard -= 6  # the calls made before the bad response
        budget.wowhead -= 2
        raise RuntimeError("bad response")

    monkeypatch.setattr(metadata, "run", run)
    caps = worker.HourlyCaps(blizzard=10, wowhead=4)
    settings = Settings(data_dir=tmp_path)
    deadline = datetime.now(UTC) + timedelta(minutes=5)
    with psycopg.connect(url, autocommit=True) as conn, pytest.raises(RuntimeError):
        worker.run_metadata(conn, None, None, None, settings, caps, deadline, lambda: False)  # type: ignore[arg-type]
    assert caps.used == [6, 2]
    assert _job_runs(url, "metadata") == [("failed", "RuntimeError: bad response")]


# ---------------------------------------------------------------- A-7


@pytest.mark.parametrize("password", ["pa%ss", "pa ss", 'p"a%zz', "se%cret word"])
def test_a7_malformed_database_url_is_not_printed(password: str) -> None:
    """libpq quotes the part of the URL it cannot parse, here the password, and the
    error went to the log as it was (also from the api's connection pool)."""
    from fah.db import connect

    settings = Settings(database_url=Secret(f"postgresql://fah:{password}@127.0.0.1:1/fah"))
    with pytest.raises(Exception) as err:
        connect(settings)
    assert password not in str(err.value)
    assert isinstance(err.value, ConfigError)
    assert str(err.value).startswith("DATABASE_URL cannot be parsed: ")
    assert err.value.__cause__ is None and err.value.__context__ is None  # no libpq text
    with pytest.raises(ConfigError):
        settings.require_database()  # what the api's pool checks first


def test_a7_well_formed_database_urls_pass() -> None:
    for url in (
        "postgresql://fah:p%40ss%20word@db:5432/fah",
        "postgresql://fah@127.0.0.1/fah?sslmode=disable",
        "host=db dbname=fah user=fah password='pa ss'",
    ):
        Settings(database_url=Secret(url)).require_database()


# ---------------------------------------------------------------- A-10


@pytest.mark.db
def test_a10_worker_refuses_a_house_that_is_not_in_the_house_table(
    cycle: tuple[worker.Worker, list[str]],
) -> None:
    """A snapshot of a house without a `house` row can never be stored (the insert
    fails on the foreign key). The worker started all the same and failed on that
    house's streams on every poll."""
    w, calls = cycle
    w.settings = replace(w.settings, houses=(111, 999))
    with pytest.raises(ConfigError, match=r"FAH_HOUSES.*999"):
        w.run(once=True)
    assert calls == []  # refused at start, before the first poll


# ---------------------------------------------------------------- "also to check"


@pytest.mark.db
def test_client_waits_end_when_the_worker_is_told_to_stop(
    cycle: tuple[worker.Worker, list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The client slept with `time.sleep`, which a SIGTERM does not end: a stop during
    a `Retry-After` wait (up to 300 s, three times per request) was not acted on."""
    w, _calls = cycle
    given: dict[str, Any] = {}
    real = BlizzardClient.from_settings

    def from_settings(settings: Settings, **kwargs: Any) -> BlizzardClient:
        given.update(kwargs)
        return real(settings, **kwargs)

    monkeypatch.setattr(BlizzardClient, "from_settings", from_settings)
    assert w.run(once=True) == 0
    assert "sleep" in given  # not the default `time.sleep`
    w.stop.set()
    started = time.monotonic()
    given["sleep"](300.0)
    assert time.monotonic() - started < 5
