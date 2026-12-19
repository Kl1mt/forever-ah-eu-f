"""Regression tests of P15 session 3 for the database layer, retention, backup and
restore (area C and the list "Checked in the continuation" of docs/plan/review-P15.md)."""

from __future__ import annotations

import threading
import time
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb

from fah.alerts import engine
from fah.analytics import rollup
from fah.collector import maintenance
from fah.config import Settings
from fah.db import jobs
from fah.db.migrate import migrate
from fah.metadata.recipes import recipes_due
from fah.strategy import generate
from tests.test_review_p15_db import _rows_read, _Spy

pytestmark = pytest.mark.db

NOW = datetime(2027, 6, 1, 4, 30, tzinfo=UTC)


def _ago(days: float) -> datetime:
    return NOW - timedelta(days=days)


def _run(
    conn: psycopg.Connection,
    job: str,
    days: float,
    status: str = "ok",
    detail: dict[str, Any] | None = None,
) -> int:
    row = conn.execute(
        "INSERT INTO job_run (job, started_at, finished_at, status, detail)"
        " VALUES (%s, %s, %s, %s, %s) RETURNING job_run_id",
        (job, _ago(days), _ago(days), status, Jsonb(detail) if detail is not None else None),
    ).fetchone()
    assert row is not None
    return int(row[0])


def _diag(
    conn: psycopg.Connection,
    name: str,
    days: float,
    house: int | None = None,
    result: dict[str, Any] | None = None,
) -> int:
    row = conn.execute(
        "INSERT INTO diagnostic (name, run_at, house_id, ok, result)"
        " VALUES (%s, %s, %s, true, %s) RETURNING diagnostic_id",
        (name, _ago(days), house, Jsonb(result or {})),
    ).fetchone()
    assert row is not None
    return int(row[0])


def _event(
    conn: psycopg.Connection,
    kind: str,
    days: float,
    *,
    user: int | None = 1,
    rule: int | None = None,
    subject: str = "",
    payload: dict[str, Any] | None = None,
    delivered: bool | None = None,
) -> int:
    row = conn.execute(
        "INSERT INTO alert_event (user_id, rule_id, kind, subject, fired_at, payload, delivered)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING event_id",
        (user, rule, kind, subject, _ago(days), Jsonb(payload or {}), delivered),
    ).fetchone()
    assert row is not None
    return int(row[0])


def _ids(conn: psycopg.Connection, table: str, key: str) -> set[int]:
    return {int(r[0]) for r in conn.execute(f"SELECT {key} FROM {table}")}  # noqa: S608


# ---------------------------------------------------------------- C-8


def test_log_rows_older_than_90_days_are_deleted(db: psycopg.Connection) -> None:
    """`job_run`, `diagnostic` and `alert_event` were kept for ever (about 490,000 rows
    a year). The user's decision of 2026-12-18: 90 days."""
    migrate(db)
    assert jobs.LOG_RETENTION_DAYS == 90
    old_run, kept_run = _run(db, "poll", 91), _run(db, "poll", 89)
    newest_runs = {_run(db, "poll", 1), _run(db, "poll", 0.5)}
    old_diag = _diag(db, "sizes", 91)
    kept_diags = {_diag(db, "sizes", 89), _diag(db, "sizes", 1)}
    old_event = _event(db, "briefing", 91, subject="a")
    kept_events = {_event(db, "briefing", 89, subject="b"), _event(db, "test", 1)}

    counts = jobs.prune_logs(db, NOW)

    assert counts == {"job_run": 1, "diagnostic": 1, "alert_event": 1}
    assert _ids(db, "job_run", "job_run_id") == {kept_run} | newest_runs
    assert old_run not in _ids(db, "job_run", "job_run_id")
    assert _ids(db, "diagnostic", "diagnostic_id") == kept_diags
    assert old_diag not in kept_diags
    assert _ids(db, "alert_event", "event_id") == kept_events
    assert old_event not in kept_events
    # a second run finds nothing
    assert jobs.prune_logs(db, NOW) == {"job_run": 0, "diagnostic": 0, "alert_event": 0}


def test_the_two_newest_finished_runs_of_a_job_are_kept_whatever_their_age(
    db: psycopg.Connection,
) -> None:
    """`job_failed` reads the last two finished runs of every job; `recipes` is loaded
    once a week or by hand and the model check weekly, so theirs can be old."""
    migrate(db)
    gone = {_run(db, "recipes", 200, "failed"), _run(db, "recipes", 150, "skipped")}
    kept = {_run(db, "recipes", 120, "failed"), _run(db, "recipes", 100, "failed")}
    fresh = {_run(db, "poll", 2), _run(db, "poll", 1)}
    settings = replace(Settings(), data_dir=Path("/nonexistent"))
    before = engine.system_state(db, settings, NOW).failed_jobs

    counts = jobs.prune_logs(db, NOW)

    assert counts["job_run"] == 2
    assert _ids(db, "job_run", "job_run_id") == kept | fresh
    assert not gone & _ids(db, "job_run", "job_run_id")
    assert engine.system_state(db, settings, NOW).failed_jobs == before
    assert "recipes" in before


def test_the_last_successful_run_a_due_test_reads_is_kept(db: psycopg.Connection) -> None:
    """Several jobs ask "what did my last successful run see": generation and crafting
    per house (not the one-user runs), the hourly rollup (not `fah rollup` by hand), the
    weekly recipes load. That run can be older than the two newest finished ones."""
    migrate(db)
    ts = _ago(130)
    db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, processed_at) VALUES (111, 'auctions', %s, %s)",
        (ts, ts),
    )
    seen = {"house": 111, "streams": {"auctions": ts.isoformat()}}
    keep = {
        # the last generation that saw house 111's newest snapshot
        _run(db, "opportunities", 130, detail=seen),
        # crafting: the last full run of the house, behind a newer one-user run
        _run(db, "crafting", 125, detail=seen),
        _run(db, "crafting", 110, detail={**seen, "user": 2}),
        # the last hourly rollup, behind a newer `fah rollup --from`
        _run(db, "rollup", 120, detail={"rows": 5}),
        _run(db, "rollup", 100, detail={"rows": 5, "from": "2027-01-01", "to": "2027-01-02"}),
        # the last recipes load that worked, behind two failures
        _run(db, "recipes", 140),
        _run(db, "recipes", 100, "failed"),
        _run(db, "recipes", 95, "failed"),
    }
    gone = {
        _run(db, "opportunities", 135, detail=seen),
        _run(db, "crafting", 128, detail=seen),
        _run(db, "crafting", 115, detail={**seen, "user": 2}),
        _run(db, "rollup", 125, detail={"rows": 5}),
        _run(db, "recipes", 145),
    }
    # the other houses' runs since then are the two newest finished ones of each job
    for job in ("opportunities", "crafting"):
        for hours in (2, 1):
            keep.add(_run(db, job, hours / 24, detail={"house": 114, "streams": {}}))
    for hours in (2, 1):
        keep.add(_run(db, "rollup", hours / 24, "failed"))

    def readers() -> tuple[Any, ...]:
        return (
            generate.unseen_streams(db, "opportunities", 111),
            generate.unseen_streams(db, "crafting", 111),
            db.execute(
                "SELECT max(started_at) FROM job_run WHERE job = 'rollup' AND status = 'ok'"
                " AND NOT coalesce(detail ? 'from', false)"
            ).fetchone(),
            rollup.rollup_due(db, NOW),
            recipes_due(db),
        )

    before = readers()
    assert before[:2] == (False, False)  # nothing new for house 111

    jobs.prune_logs(db, NOW)

    assert _ids(db, "job_run", "job_run_id") == keep
    assert not gone & keep
    assert readers() == before


def test_the_newest_diagnostic_of_each_name_house_and_stream_is_kept(
    db: psycopg.Connection,
) -> None:
    """The System page shows the newest row per name and house, the weekly model check
    reads its own newest row, and `schema_drift` is read per stream of a house."""
    migrate(db)
    keep = {
        _diag(db, "forecast_quality", 150, 111, {"skill": 0.2}),
        _diag(db, "forecast_quality", 100, 114, {"skill": 0.1}),
        _diag(db, "D3", 95),
        # no house (NULL) is a group of its own, apart from a house's rows of the name
        _diag(db, "lifecycle_gate", 100),
        _diag(db, "lifecycle_gate", 5, 111),
        # a drift of the auctions stream that no later snapshot resolved, and a newer
        # row of the same house for the other stream
        _diag(
            db, "schema_drift", 100, 111, {"kind": "auctions", "ts": "2027-02-21T00:00:00+00:00"}
        ),
        _diag(
            db, "schema_drift", 5, 111, {"kind": "commodities", "ts": "2027-05-27T00:00:00+00:00"}
        ),
    }
    gone = {
        _diag(db, "forecast_quality", 200, 111, {"skill": 0.3}),
        _diag(db, "forecast_quality", 101, 114, {"skill": 0.3}),
        _diag(db, "D3", 96),
        _diag(
            db, "schema_drift", 120, 111, {"kind": "auctions", "ts": "2027-02-01T00:00:00+00:00"}
        ),
    }
    settings = replace(Settings(), data_dir=Path("/nonexistent"))
    before = engine.system_state(db, settings, NOW).drift
    assert set(before) == {"111:auctions", "111:commodities"}

    counts = jobs.prune_logs(db, NOW)

    assert counts["diagnostic"] == len(gone)
    assert _ids(db, "diagnostic", "diagnostic_id") == keep
    assert engine.system_state(db, settings, NOW).drift == before


def test_the_alert_history_keeps_the_rows_a_reader_needs(db: psycopg.Connection) -> None:
    """Whatever their age: the newest event of each rule ("Last fired" on the Alerts
    page) and the newest digest of each user (the next digest lists what that one did
    not). Everything else goes after 90 days, also an event Discord never got."""
    migrate(db)
    row = db.execute(
        "INSERT INTO alert_rule (user_id, kind, params) VALUES (1, 'price_below', %s)"
        " RETURNING rule_id",
        (Jsonb({"sku_id": 1, "house_id": 111, "price": 100}),),
    ).fetchone()
    assert row is not None
    rule = int(row[0])
    keep = {
        _event(db, "price_below", 120, rule=rule, subject="1"),
        _event(db, "digest", 100, subject="s2", payload={"keys": ["k1", "k2"], "n": 2}),
        _event(db, "test", 3),
    }
    gone = {
        _event(db, "price_below", 150, rule=rule, subject="1"),
        _event(db, "digest", 101, subject="s1", payload={"keys": ["k0"], "n": 1}),
        _event(db, "briefing", 100, subject="2027-02-21T08:00:00+01:00"),
        _event(db, "test", 95, delivered=False),
        _event(db, "disk", 91, user=None),
    }

    def readers() -> tuple[Any, ...]:
        return (
            db.execute(
                "SELECT max(fired_at) FROM alert_event WHERE rule_id = %s", (rule,)
            ).fetchone(),
            db.execute(
                "SELECT subject, payload->'keys' FROM alert_event WHERE user_id = 1"
                " AND kind = 'digest' ORDER BY fired_at DESC LIMIT 1"
            ).fetchone(),
        )

    before = readers()
    # a rule that has held for 200 days: its firing state is not history
    db.execute(
        "INSERT INTO alert_state (rule_id, subject, since) VALUES (%s, '1', %s)", (rule, _ago(200))
    )

    counts = jobs.prune_logs(db, NOW)

    assert counts["alert_event"] == len(gone)
    assert _ids(db, "alert_event", "event_id") == keep
    assert readers() == before
    assert engine.load_active(db, [rule]) == {rule: {"1"}}  # it would fire again otherwise


def test_the_daily_maintenance_prunes_the_logs(db: psycopg.Connection, tmp_path: Path) -> None:
    migrate(db)
    db.execute(
        "INSERT INTO job_run (job, started_at, finished_at, status)"
        " SELECT 'poll', now() - make_interval(days => d), now(), 'ok'"
        " FROM unnest(ARRAY[91, 2, 1]) d"
    )
    db.execute(
        "INSERT INTO diagnostic (name, run_at, result)"
        " SELECT 'sizes', now() - make_interval(days => d), '{}' FROM unnest(ARRAY[91, 1]) d"
    )
    detail = maintenance.run_daily(db, replace(Settings(), data_dir=tmp_path))
    assert detail["logs_pruned"] == {"job_run": 1, "diagnostic": 1, "alert_event": 0}
    row = db.execute(
        "SELECT detail->'logs_pruned' FROM job_run WHERE job = 'maintenance'"
    ).fetchone()
    assert row is not None and row[0] == detail["logs_pruned"]


def _fill_a_year(conn: psycopg.Connection) -> None:
    """About 490,000 rows over the three tables, a year to `NOW` (review P15, C-8)."""
    conn.execute("INSERT INTO app_user (username) SELECT 'u' || g FROM generate_series(2, 20) g")
    conn.execute(
        "INSERT INTO alert_rule (user_id, kind, params)"
        " SELECT u.user_id, 'price_below', '{}' FROM app_user u, generate_series(1, 5)"
    )
    # 26 runs an hour: six pipeline and poll runs, the hourly jobs of three houses
    conn.execute(
        "INSERT INTO job_run (job, started_at, finished_at, status, detail)"
        " SELECT j.job, t.at + make_interval(secs => j.n), t.at + make_interval(secs => j.n + 5),"
        "  'ok', jsonb_build_object('house', 111 + 3 * (j.n %% 3), 'rows', j.n)"
        " FROM generate_series(%s::timestamptz - interval '365 days', %s, interval '1 hour') t(at),"
        " (SELECT (ARRAY['pipeline', 'poll', 'rollup', 'rates', 'stats', 'opportunities',"
        "   'crafting', 'alerts'])[1 + n %% 8] AS job, n FROM generate_series(0, 25) n) j",
        (NOW, NOW),
    )
    # 6 normalize_counters an hour, 27 daily rows
    conn.execute(
        "INSERT INTO diagnostic (name, run_at, house_id, ok, result)"
        " SELECT 'normalize_counters', t.at, h, NULL, jsonb_build_object('kind', k)"
        " FROM generate_series(%s::timestamptz - interval '365 days', %s, interval '1 hour') t(at),"
        " unnest(ARRAY[111, 114, 117]) h, unnest(ARRAY['auctions', 'commodities']) k",
        (NOW, NOW),
    )
    conn.execute(
        "INSERT INTO diagnostic (name, run_at, house_id, ok, result)"
        " SELECT n, t.at, h, true, jsonb_build_object('kind', k)"
        " FROM generate_series(%s::timestamptz - interval '365 days', %s, interval '1 day') t(at),"
        " unnest(ARRAY['D1', 'D2', 'D4', 'lifecycle']) n,"
        " unnest(ARRAY[111, 114, 117]) h, unnest(ARRAY['auctions', 'commodities']) k",
        (NOW, NOW),
    )
    # a digest per user and hour, an event of each of 100 rules every 20 hours
    conn.execute(
        "INSERT INTO alert_event (user_id, kind, subject, fired_at, payload)"
        " SELECT u.user_id, 'digest', t.at::text, t.at, '{\"keys\": [], \"n\": 0}'"
        " FROM generate_series(%s::timestamptz - interval '365 days', %s, interval '1 hour') t(at),"
        " app_user u",
        (NOW, NOW),
    )
    conn.execute(
        "INSERT INTO alert_event (user_id, rule_id, kind, subject, fired_at)"
        " SELECT r.user_id, r.rule_id, 'price_below', '1', t.at"
        " FROM generate_series(%s::timestamptz - interval '365 days', %s, interval '20 hours')"
        "  t(at), alert_rule r WHERE r.user_id IS NOT NULL",
        (NOW, NOW),
    )
    conn.execute("ANALYZE")


def test_the_daily_log_prune_reads_by_index_not_the_whole_tables(db: psycopg.Connection) -> None:
    """On a year of rows: after the first run has removed what was older, the run of
    the next day reads the day that crossed the line and probes for what to keep."""
    migrate(db)
    _fill_a_year(db)
    row = db.execute(
        "SELECT (SELECT count(*) FROM job_run) + (SELECT count(*) FROM diagnostic)"
        " + (SELECT count(*) FROM alert_event)"
    ).fetchone()
    assert row is not None
    total = int(row[0])
    assert 450_000 < total < 530_000
    first = jobs.prune_logs(db, NOW)
    assert sum(first.values()) > 0.7 * total
    db.execute("VACUUM (ANALYZE) job_run, diagnostic, alert_event")

    spy = _Spy(db)
    next_day = jobs.prune_logs(spy, NOW + timedelta(days=1))  # type: ignore[arg-type]
    assert next_day["job_run"] == 24 * 26
    assert next_day["diagnostic"] == 24 * 6 + 24
    assert next_day["alert_event"] > 24 * 20
    db.execute("VACUUM (ANALYZE) job_run, diagnostic, alert_event")
    deletes = [q for q in spy.statements if "DELETE" in str(q)]
    assert len(deletes) == 3
    for query, table in zip(deletes, ("job_run", "diagnostic", "alert_event"), strict=True):
        plan = db.execute(
            psycopg.sql.SQL("EXPLAIN (ANALYZE, FORMAT JSON) ") + psycopg.sql.SQL(query),
            {"cutoff": NOW + timedelta(days=2) - timedelta(days=jobs.LOG_RETENTION_DAYS)},
        ).fetchone()
        assert plan is not None
        assert "Seq Scan" not in str(plan[0]), table
        # the day's rows and a short probe for each: the first version read every
        # newer row of the group (some 7,000 runs of a job) for each row it tested
        assert _rows_read(plan[0][0]["Plan"], table) < 50 * next_day[table], table


# ---------------------------------------------------------------- C-6


def _hours(conn: psycopg.Connection, house: int, sku: int, ts: datetime, n: int = 1) -> None:
    conn.execute("SELECT ensure_sku_hour_partition(%s)", (ts,))
    conn.execute(
        "INSERT INTO sku_hour (house_id, sku_id, ts, snapshot_id, min_price, mkt_price, qty,"
        " n_auctions, n_bid_only, qty_5pct, qty_10pct, qty_25pct)"
        " SELECT %s, %s, %s::timestamptz + make_interval(hours => h), 1, 90, 100, 1, 1, 0, 0, 0, 0"
        " FROM generate_series(0, %s - 1) h",
        (house, sku, ts, n),
    )


def test_the_maintenance_fills_a_house_day_without_daily_rows_and_reports_a_refusal(
    db: psycopg.Connection, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One (house, day) without `sku_day` rows held back that piece and, since the
    oldest-first rule, every later one until someone ran `fah rollup`; the refusal stood
    in the job's detail only. Now the maintenance rolls such a day up first, and what the
    retention did is a `diagnostic` row the System page marks when a piece was refused."""
    migrate(db)
    day = datetime(2026, 8, 12, 10, 3, tzinfo=UTC)  # piece sku_hour_20260810
    _hours(db, 111, 1, day, 3)
    _hours(db, 114, 1, day, 3)
    _hours(db, 111, 1, datetime(2026, 8, 19, 10, 3, tzinfo=UTC))  # piece sku_hour_20260817
    db.execute("INSERT INTO snapshot (house_id, kind, ts) VALUES (111, 'auctions', %s)", (day,))
    rollup.rollup_range(db, "2026-08-12", "2026-08-19")
    db.execute("DELETE FROM sku_day WHERE house_id = 114")  # its day was never rolled up
    settings = replace(Settings(), data_dir=tmp_path, hourly_retention_days=60)
    now = datetime(2026, 12, 15, 4, 30, tzinfo=UTC)

    detail = maintenance.run_daily(db, settings, now)

    assert detail["rollup_filled"] == ["114/2026-08-12"]
    assert detail["hourly_retention"]["refused"] == {}
    assert detail["hourly_retention"]["dropped"][:2] == ["sku_hour_20260810", "sku_hour_20260817"]
    assert db.execute(
        "SELECT n_snapshots, close_mkt FROM sku_day WHERE house_id = 114 AND day = '2026-08-12'"
    ).fetchall() == [(3, 100)]
    diag = "SELECT ok, result->'refused' FROM diagnostic WHERE name = 'hourly_retention'"
    assert db.execute(diag + " ORDER BY diagnostic_id DESC LIMIT 1").fetchone() == (True, {})

    # a day that cannot be filled is refused as before, and the row says so
    _hours(db, 114, 1, datetime(2026, 8, 26, 10, 3, tzinfo=UTC))  # piece sku_hour_20260824
    monkeypatch.setattr(rollup, "fill_missing_days", lambda *a, **k: [])
    detail = maintenance.run_daily(db, settings, now)
    assert detail["hourly_retention"]["refused"] == {"sku_hour_20260824": ["114/2026-08-26"]}
    assert db.execute(diag + " ORDER BY diagnostic_id DESC LIMIT 1").fetchone() == (
        False,
        {"sku_hour_20260824": ["114/2026-08-26"]},
    )


def test_filling_a_missing_house_day_never_touches_a_daily_row_that_exists(
    db: psycopg.Connection,
) -> None:
    """The first fix proposed for C-6 rolled a piece's days up before the drop and, on a
    restored database, deleted daily rows: there `sku_day` holds every day and `sku_hour`
    only what the hourly files brought back. The fill inserts and nothing else."""
    migrate(db)
    day = datetime(2026, 8, 12, 10, 3, tzinfo=UTC)
    _hours(db, 111, 1, day)  # one hour left of a day whose daily row counts 24
    _hours(db, 114, 1, day, 3)  # hours without a daily row: the one to fill
    db.execute("INSERT INTO snapshot (house_id, kind, ts) VALUES (111, 'auctions', %s)", (day,))
    db.execute(
        "INSERT INTO sku_day (house_id, sku_id, day, close_mkt, n_snapshots) VALUES"
        " (111, 1, '2026-08-12', 555, 24),"  # more hours than are left
        " (111, 2, '2026-08-12', 777, 24),"  # a sku with no hour left at all
        " (111, 1, '2026-08-11', 444, 24),"  # a day with no hour left
        " (114, 1, '2026-08-11', 333, 24)"
    )
    before = db.execute("SELECT * FROM sku_day ORDER BY 1, 2, 3").fetchall()

    filled = rollup.fill_missing_days(db, 60, datetime(2026, 12, 15, 4, 30, tzinfo=UTC))

    assert filled == ["114/2026-08-12"]
    after = db.execute("SELECT * FROM sku_day ORDER BY 1, 2, 3").fetchall()
    assert [r for r in after if r[:3] != (114, 1, day.date())] == before
    assert len(after) == len(before) + 1
    # nothing left to fill: a second run changes nothing
    assert rollup.fill_missing_days(db, 60, datetime(2026, 12, 15, 4, 30, tzinfo=UTC)) == []
    assert db.execute("SELECT * FROM sku_day ORDER BY 1, 2, 3").fetchall() == after


# ---------------------------------------------------------------- C-11, the create half


def _ensure_in_thread(db_url: str, at: datetime, out: list[Any]) -> threading.Thread:
    def run() -> None:
        try:
            with psycopg.connect(db_url, autocommit=True) as conn:
                row = conn.execute("SELECT ensure_sku_hour_partition(%s)", (at,)).fetchone()
                out.append(row[0] if row else None)
        except psycopg.Error as exc:
            out.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    return thread


def test_two_sessions_that_make_the_same_piece_at_once_both_get_its_name(
    db: psycopg.Connection, db_url: str
) -> None:
    """The maintenance and the pipeline (or `fah replay`) can ask for a new piece at the
    same moment: the second saw no table, waited for the first and then failed with
    "relation already exists", which cost its snapshot a poll cycle."""
    migrate(db)
    at = datetime(2031, 2, 5, 12, tzinfo=UTC)
    out: list[Any] = []
    with psycopg.connect(db_url) as first:  # its transaction stays open
        first.execute("SELECT ensure_sku_hour_partition(%s)", (at,))
        second = _ensure_in_thread(db_url, at, out)
        time.sleep(0.5)  # the second now waits behind the first's piece
        assert second.is_alive()
        first.commit()
        second.join(30)
    assert out == ["sku_hour_20310203"]


def test_making_a_piece_does_not_wait_without_limit_for_its_lock(
    db: psycopg.Connection, db_url: str
) -> None:
    """A new piece needs an exclusive lock on `sku_hour`. Behind a transaction left open
    (or the nightly dump) the create waited for ever, and every reader behind it."""
    migrate(db)
    row = db.execute(
        "SELECT proconfig FROM pg_proc WHERE proname = 'ensure_sku_hour_partition'"
    ).fetchone()
    assert row is not None and row[0] == [f"lock_timeout={rollup.DROP_LOCK_TIMEOUT}"]
    # the same setting, shortened for the test
    db.execute("ALTER FUNCTION ensure_sku_hour_partition(timestamptz) SET lock_timeout = '300ms'")
    at = datetime(2031, 2, 5, 12, tzinfo=UTC)
    out: list[Any] = []
    with psycopg.connect(db_url) as reader:  # a transaction that stays open
        reader.execute("SELECT count(*) FROM sku_hour")
        run = _ensure_in_thread(db_url, at, out)
        run.join(10)
        waited = run.is_alive()
        reader.rollback()
        run.join(30)
    assert not waited
    assert isinstance(out[0], psycopg.errors.LockNotAvailable)
    # nothing is left half made: the next call makes the piece
    assert db.execute("SELECT ensure_sku_hour_partition(%s)", (at,)).fetchone() == (
        "sku_hour_20310203",
    )
    # a piece that exists needs no lock at all (the pipeline's call for every snapshot)
    with psycopg.connect(db_url) as reader:
        reader.execute("SELECT count(*) FROM sku_hour")
        assert db.execute("SELECT ensure_sku_hour_partition(%s)", (at,)).fetchone() == (
            "sku_hour_20310203",
        )


# ---------------------------------------------------------------- the retention cutoff


def test_hourly_retention_counts_from_the_newest_processed_snapshot_not_from_the_clock(
    db: psycopg.Connection,
) -> None:
    """While nothing is collected (the worker down for weeks, a stream the API changed)
    the clock went on and the retention dropped pieces the statistics still read: they
    look back from the newest snapshot, not from today."""
    migrate(db)
    start = datetime(2031, 1, 6, 12, 3, tzinfo=UTC)  # a Monday
    for week in range(8):  # pieces of 6 January to 24 February
        _hours(db, 111, 1, start + timedelta(weeks=week))
    last = start + timedelta(weeks=7)
    db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, processed_at) VALUES (111, 'auctions', %s, %s)",
        (last, last),
    )
    rollup.rollup_range(db, "2031-01-06", "2031-02-24")
    back = datetime(2031, 5, 1, 4, 30, tzinfo=UTC)  # the worker runs again, nothing new yet

    res = rollup.apply_hourly_retention(db, 30, back)

    # 30 days before the newest snapshot (25 January): the pieces wholly older go
    assert [d for d in res["dropped"] if d.startswith("sku_hour_2031")] == [
        "sku_hour_20310106",
        "sku_hour_20310113",
    ]
    assert res["cutoff"] == (last - timedelta(days=30)).isoformat()
    assert db.execute("SELECT count(*) FROM sku_hour").fetchone() == (6,)
    assert rollup.fill_missing_days(db, 30, back) == []

    # with a snapshot of today the clock and the data agree again
    db.execute(
        "INSERT INTO snapshot (house_id, kind, ts, processed_at) VALUES (111, 'auctions', %s, %s)",
        (back, back),
    )
    res = rollup.apply_hourly_retention(db, 30, back)
    assert len([d for d in res["dropped"] if d.startswith("sku_hour_2031")]) == 6
    # a snapshot stamped in the future never moves the line past the clock
    assert rollup.retention_cutoff(db, 30, back - timedelta(days=5)) == back - timedelta(days=35)


# ---------------------------------------------------------------- the rollup's delete


def test_the_hourly_rollup_does_not_read_all_of_sku_day_to_delete_two_days(
    db: psycopg.Connection,
) -> None:
    """Replacing a range's rows deleted by day alone. No index of `sku_day` leads with
    the day, so every hour the whole table was read (646 ms at 2.4 M rows, growing by
    100,000 rows a day)."""
    migrate(db)
    db.execute(
        "INSERT INTO sku_day (house_id, sku_id, day, n_snapshots)"
        " SELECT h, s, date '2026-01-01' + d, 1"
        " FROM unnest(ARRAY[111, 114, 117]) h, generate_series(1, 500) s,"
        " generate_series(0, 299) d"
    )
    db.execute("ANALYZE sku_day")
    _hours(db, 111, 1, datetime(2026, 10, 26, 10, 3, tzinfo=UTC))
    first, last = date(2026, 10, 26), date(2026, 10, 27)
    params = {
        "lo": rollup.day_start(first),
        "hi": rollup.day_start(last + timedelta(days=1)),
        "first": first,
        "last": last,
        "keep": [],
        "houses": [111, 114, 117],
    }
    create, trim, delete, _upsert = rollup._ROLLUP_SQL
    with db.transaction() as tx:
        db.execute(create, params)
        db.execute(trim, params)
        plan = db.execute("EXPLAIN (ANALYZE, FORMAT JSON) " + delete, params).fetchone()
        raise psycopg.Rollback(tx)
    assert plan is not None
    # the two days of three houses (3,000 rows), not all 450,000
    assert _rows_read(plan[0][0]["Plan"], "sku_day") <= 3_000

    # and it still replaces the range for every house: rows whose hours are gone go
    assert rollup.rollup_range(db, first, last) == 1
    assert db.execute(
        "SELECT house_id, count(*) FROM sku_day WHERE day BETWEEN %s AND %s GROUP BY 1",
        (first, last),
    ).fetchall() == [(111, 1)]
    assert db.execute("SELECT count(*) FROM sku_day").fetchone() == (450_000 - 3_000 + 1,)


# ---------------------------------------------------------------- the recorded sizes


def test_the_recorded_table_sizes_cover_every_table(db: psycopg.Connection) -> None:
    """The daily `sizes` row listed eight tables by hand: `opportunity`, the statistics,
    the ledger and the alert tables, all added later, were in no figure but the total."""
    migrate(db)
    _hours(db, 111, 1, datetime(2031, 2, 5, 12, 3, tzinfo=UTC))
    sizes = maintenance.table_sizes(db)
    tables = {
        str(r[0])
        for r in db.execute(
            "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
            " WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relispartition"
        )
    }
    assert {
        "opportunity",
        "sku_stats",
        "sku_latest",
        "trade",
        "alert_event",
        "craft_calc",
    } <= tables
    assert set(sizes) == tables | {"database"}
    # a partitioned table is the sum of its pieces, and a piece is no entry of its own
    piece = db.execute("SELECT pg_total_relation_size('sku_hour_20310203')").fetchone()
    assert piece is not None and sizes["sku_hour"] >= piece[0] > 0
    assert sum(v for t, v in sizes.items() if t != "database") <= sizes["database"]


# ---------------------------------------------------------------- what `fah restore` prints


def _restore_result(**over: Any) -> dict[str, Any]:
    return {
        "dump": "x.dump",
        "into": "scratch",
        "seconds": 1.5,
        "hourly_files": 32,
        "hourly_rows": 1000,
        "hourly_skipped": 0,
        "after_dump_files": 0,
        "after_dump_rows": 0,
        "daily_files": 40,
        "daily_rows": 80,
        "counts": {"sku_hour": {"expected": 1000, "restored": 1000}},
        "migrated": [],
        "ok": True,
    } | over


@pytest.mark.parametrize(
    ("over", "lines"),
    [
        ({}, []),
        (
            {"hourly_skipped": 7},
            ["7 hourly files of days before the oldest sku_hour piece were not loaded"],
        ),
        (
            {"after_dump_files": 4, "after_dump_rows": 60},
            [
                "not the newest dump: 4 day files after its last snapshot were not loaded,"
                " 60 later sku_hour rows deleted, the last two days rolled up again"
            ],
        ),
    ],
)
def test_fah_restore_says_what_it_left_out(
    over: dict[str, Any], lines: list[str], monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    """Restore skips hourly files of dropped pieces and, for an older dump, everything
    after the dump's last snapshot; the command printed only what it had loaded."""
    from fah import cli
    from fah.db import backup

    monkeypatch.setenv("DATABASE_URL", "postgresql://nobody@127.0.0.1:1/none")
    monkeypatch.setattr(backup, "restore", lambda *a, **k: _restore_result(**over))
    assert cli.main(["restore", "x.dump", "--into", "scratch"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[-1] == "restore OK: every count matches"
    assert [x for x in out if "not loaded" in x] == lines
