"""Spec 11 section 7 on a synthetic market in the database and the archive: 14 days, a
known daily cycle and known sales. No look into the future, statistics equal to the live
job's, a run that stops and continues, and the stored rows."""

from __future__ import annotations

import random
from dataclasses import fields
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import polars as pl
import psycopg
import pytest

from fah.analytics import rollup, stats_job
from fah.analytics.series import realm_day
from fah.backtest import market as bm
from fah.backtest import runner
from fah.backtest.decide import MarketStep
from fah.collector import archive
from fah.db.migrate import migrate
from fah.db.users import write_characters
from fah.pipeline.normalize import NORM_SCHEMA
from fah.strategy import craft_job, generate
from fah.strategy.craft_job import CraftSettings
from fah.strategy.settings import StrategySettings
from tests.synth_house import SkuSpec, seed

pytestmark = pytest.mark.db

END = datetime(2026, 12, 30, 20, 3, tzinfo=UTC)
HOURS = 14 * 24
BOOK_HOURS = 60
CYCLE, FLAT = 1, 2


def _books(conn: psycopg.Connection, root: Path, house: int) -> None:
    """Per hour and item 100 units at the market price, 200 far above it and, every fifth
    hour for three hours, 30 cheap ones."""
    rows = conn.execute(
        "SELECT ts, sku_id, mkt_price FROM sku_hour WHERE house_id = %s AND ts > %s ORDER BY 1, 2",
        (house, END - timedelta(hours=BOOK_HOURS)),
    ).fetchall()
    by_ts: dict[datetime, list[tuple[Any, ...]]] = {}
    for ts, sku, p in rows:
        levels = [(100, p), (200, 2 * p)]
        if house == 111 and int(ts.timestamp() // 3600) % 5 < 3:
            levels.append((30, p * 6 // 10))
        for qty, price in levels:
            listing = (len(by_ts.get(ts, [])) + 1, sku, "", qty, price, None, 3, None)
            by_ts.setdefault(ts.astimezone(UTC), []).append(listing)
    for ts, listings in by_ts.items():
        frame = pl.DataFrame(listings, schema=NORM_SCHEMA, orient="row")
        archive.write_norm(root, house, "commodities", ts, frame)


@pytest.fixture
def synth(db: psycopg.Connection, tmp_path: Path) -> tuple[psycopg.Connection, Path]:
    migrate(db)
    for i in (CYCLE, FLAT):
        db.execute(
            "INSERT INTO item (item_id, name, is_commodity, status, vendor_sell, class_id)"
            " VALUES (%s, %s, true, 'ok', 100, 7)",
            (i, f"Item {i}"),
        )
        db.execute(
            "INSERT INTO sku (sku_id, item_id, bonus_key) OVERRIDING SYSTEM VALUE"
            " VALUES (%s, %s, '')",
            (i, i),
        )
    specs = [
        SkuSpec(CYCLE, 14, 6_000, amp=0.25, sold_per_hour=20, noise=0.01),
        SkuSpec(FLAT, 14, 9_000, sold_per_hour=30, noise=0.05),
    ]
    for h in (111, 117):
        seed(db, END, HOURS, specs, house_id=h, seed=h)
        _books(db, archive.archive_root(tmp_path), h)
    rollup.rollup_range(db, (END - timedelta(days=14)).date(), END.date())
    return db, tmp_path


def _steps(conn: psycopg.Connection, data: Path, end: datetime) -> list[MarketStep]:
    start = END - timedelta(hours=BOOK_HOURS - 1)
    return list(bm.RecordedMarket(conn, data, home=111, start=start, end=end).steps())


def _cut(conn: psycopg.Connection, data: Path, end: datetime) -> None:
    """Remove everything recorded after `end`, as if the collector had stopped there."""
    conn.execute("DELETE FROM sku_hour WHERE ts > %s", (end,))
    conn.execute("DELETE FROM snapshot WHERE ts > %s", (end,))
    conn.execute("DELETE FROM sku_day WHERE day > %s", (realm_day(end),))
    for h in (111, 117):
        root = archive.archive_root(data)
        for s in archive.list_snapshots(root, "norm", h, "commodities", after=end):
            s.path.unlink()


def _trades(conn: psycopg.Connection, run_id: int, before: datetime) -> list[tuple[Any, ...]]:
    return conn.execute(
        "SELECT strategy, tier, sku_id, buy_house, house_id, decided, opened, planned_qty, qty,"
        " cost, pred_cost, pred_profit, pred_cons, pred_days, pred_q FROM backtest_trade"
        " WHERE run_id = %s AND opened <= %s ORDER BY opened, strategy, sku_id, house_id, cost",
        (run_id, before),
    ).fetchall()


def _request(end: datetime | None = None) -> runner.Request:
    return runner.Request(
        specs=(runner.RunSpec("balanced"), runner.RunSpec("aggressive")),
        budget=5_000_000,
        end=end,
    )


def test_later_rows_change_nothing_before_them(synth: tuple[psycopg.Connection, Path]) -> None:
    """Spec 11 section 7, the `as_of` leak test, on the market and on the trades."""
    conn, data = synth
    cut = END - timedelta(hours=9)
    long_market = _steps(conn, data, END)[: BOOK_HOURS - 9]  # it holds the later rows
    [long_run, _] = runner.run(conn, data, _request())
    before = _trades(conn, long_run, cut)
    strategies = {r[0] for r in before}
    assert len(before) >= 5 and {"dip", "cycle"} <= strategies
    _cut(conn, data, cut)
    short_market = _steps(conn, data, cut)
    assert len(short_market) == len(long_market) == BOOK_HOURS - 9
    for a, b in zip(long_market, short_market, strict=True):
        assert (a.as_of, a.view.books, a.view.sold) == (b.as_of, b.view.books, b.view.sold)
        assert a.data == b.data
    [short_run, _] = runner.run(conn, data, _request())
    assert _trades(conn, short_run, cut) == before


def test_day_statistics_equal_the_live_jobs(
    synth: tuple[psycopg.Connection, Path], tmp_path: Path
) -> None:
    """The statistics the backtest uses on three random days are the ones the statistics
    job computes when that snapshot is the newest; the hourly part too."""
    conn, _ = synth
    house = generate.load_houses(conn)[111][0]
    start = END - timedelta(days=6)
    hist = bm.load_history(conn, house, [CYCLE, FLAT], start, END)
    for back in random.Random(3).sample(range(1, 100), 3):
        as_of = END - timedelta(hours=back)
        day = bm.day_stats(conn, hist, as_of)
        mine, cycles = bm.hour_stats(hist, day, as_of)
        with conn.transaction(force_rollback=True):
            conn.execute("DELETE FROM sku_hour WHERE ts > %s", (as_of,))
            conn.execute("DELETE FROM snapshot WHERE ts > %s", (as_of,))
            stats_job.run_house(conn, 111, tmp_path / f"s{back}", seasonal=True, full="all")
            loader = StrategySettings(tiers=("A", "B", "C", "D"))
            live, live_cycles = generate.load_stats(conn, house, loader, as_of)
            effects = generate.load_effects(conn, 111, [CYCLE, FLAT])
        assert set(live) == {CYCLE, FLAT}
        for sku, s in live.items():
            assert s.fv is not None and s.vol is not None and s.z is not None
            for f in fields(s):
                want, got = getattr(s, f.name), getattr(mine[sku], f.name)
                if f.name == "level" and want is None:
                    continue  # the live job has too few residuals for a forecast
                assert got == (pytest.approx(want) if isinstance(want, float) else want), f.name
        assert live_cycles[CYCLE].tradable
        assert cycles[CYCLE].buy_start == live_cycles[CYCLE].buy_start
        assert cycles[CYCLE].sell_start == live_cycles[CYCLE].sell_start
        assert day.effects[CYCLE] == pytest.approx(effects[CYCLE])


def _all(conn: psycopg.Connection, run_id: int) -> list[tuple[Any, ...]]:
    return [
        r[1:]
        for r in conn.execute(
            "SELECT * FROM backtest_trade WHERE run_id = %s ORDER BY trade_no", (run_id,)
        ).fetchall()
    ]


def test_an_interrupted_run_continues_with_the_same_result(
    synth: tuple[psycopg.Connection, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    conn, data = synth
    whole = runner.run(conn, data, _request())
    n = 0

    def stop(_conn: psycopg.Connection) -> float:
        nonlocal n
        n += 1
        if n == 40:
            raise KeyboardInterrupt
        return 0.0

    with monkeypatch.context() as m:
        m.setattr(runner, "wait_for_worker", stop)
        with pytest.raises(KeyboardInterrupt):
            runner.run(conn, data, _request())
    assert runner.checkpoint_path(data).is_file()
    said: list[str] = []
    again = runner.run(conn, data, _request(), say=said.append)
    assert said[0].startswith("continuing after")
    assert not runner.checkpoint_path(data).is_file()
    assert [again[0] - whole[0], again[1] - whole[1]] == [2, 2]  # the rows it had started
    for a, b in zip(whole, again, strict=True):
        assert _all(conn, a) == _all(conn, b) and _all(conn, a)
        ma, mb = (
            conn.execute("SELECT metrics FROM backtest_run WHERE run_id = %s", (i,)).fetchone()
            for i in (a, b)
        )
        assert ma is not None and mb is not None
        for m_ in (ma[0], mb[0]):
            m_.pop("seconds")
        assert ma == mb


def test_a_run_that_is_not_continued_is_marked_failed(
    synth: tuple[psycopg.Connection, Path],
) -> None:
    conn, data = synth
    runner._start_runs(conn, _request(), END - timedelta(days=1), END)
    ids = runner.run(conn, data, _request(), fresh=True)
    rows: dict[int, str] = dict(conn.execute("SELECT run_id, status FROM backtest_run").fetchall())
    assert [rows.pop(i) for i in ids] == ["ok", "ok"]
    assert set(rows.values()) == {"failed"}


def test_the_stored_rows_add_up_to_the_report(synth: tuple[psycopg.Connection, Path]) -> None:
    conn, data = synth
    [run_id, _] = runner.run(conn, data, _request())
    row = conn.execute("SELECT metrics FROM backtest_run WHERE run_id = %s", (run_id,)).fetchone()
    assert row is not None
    m = row[0]
    total = conn.execute(
        "SELECT count(*), sum(profit), sum(cost), sum(cost) FILTER (WHERE closed IS NULL),"
        " sum(left_value), sum(proceeds - fees - profit) FROM backtest_trade WHERE run_id = %s",
        (run_id,),
    ).fetchone()
    assert total is not None
    t = m["parts"]["all"]["total"]
    assert (t["trades"], t["profit"], t["capital"]) == total[:3]
    assert m["stock"] == total[4] and m["preliminary"] is True
    parts = m["parts"]
    for a, b in (("tune", "test"), ("pause", "steady")):
        for k in ("trades", "profit", "orders"):
            assert parts[a]["total"][k] + parts[b]["total"][k] == t[k]
    # cash = budget + realized profit - cost of the units left - deposits still up
    deposits = m["budget"] + t["profit"] - t["open_cost"] - m["cash"]
    assert 0 <= deposits < 100_000
    assert "PRELIMINARY" in runner.table(conn, run_id)


def test_certain_only_sells_from_the_certain_sales(
    synth: tuple[psycopg.Connection, Path],
) -> None:
    conn, data = synth
    conn.execute("UPDATE sku_hour SET sold_certain_qty = 7")
    start = END - timedelta(hours=4)
    for certain, sold in ((False, {CYCLE: 20, FLAT: 30}), (True, {CYCLE: 7, FLAT: 7})):
        m = bm.RecordedMarket(
            conn, data, home=111, start=start, end=END, certain_only=certain,
            trade_blackwater=True,
        )  # fmt: skip
        last = list(m.steps())[-1]
        assert last.view.sold == {(h, k): n for h in (111, 117) for k, n in sold.items()}
    home = bm.RecordedMarket(conn, data, home=111, start=start, end=END)  # the default
    assert home.bw is None and set(home.houses) == {111}
    assert {h for h, _ in list(home.steps())[-1].view.sold} == {111}


def test_the_backtest_waits_for_the_worker(db: psycopg.Connection) -> None:
    migrate(db)
    db.execute("INSERT INTO job_run (job) VALUES ('stats')")
    db.execute(
        "INSERT INTO job_run (job, started_at) VALUES ('pipeline', now() - interval '1 hour')"
    )

    def finish(_s: float) -> None:
        db.execute("UPDATE job_run SET status = 'ok' WHERE job = 'stats'")

    assert runner.wait_for_worker(db, finish) == runner.WAIT_SECONDS
    assert runner.wait_for_worker(db, finish) == 0  # the hour-old row is a crashed job


def test_a_craft_is_bought_made_and_sold(synth: tuple[psycopg.Connection, Path]) -> None:
    """One of the flat item and a vendor item make two of the cycle item: the reagent comes
    from the auction house a snapshot later, the vendor part at its price."""
    conn, data = synth
    conn.execute(
        "INSERT INTO item (item_id, name, is_commodity, status, vendor_sell)"
        " VALUES (3, 'Thread', true, 'ok', 5)"
    )
    conn.execute("INSERT INTO vendor_item (item_id, price) VALUES (3, 20)")
    conn.execute(
        "INSERT INTO recipe (recipe_id, profession_id, name, crafted_item_id, yield_min,"
        " yield_max, source, status) VALUES (9, 197, 'Cloth', %s, 4, 4, 'blizzard', 'ok')",
        (CYCLE,),
    )
    conn.execute(
        "INSERT INTO recipe_reagent (recipe_id, item_id, qty) VALUES (9, %s, 1), (9, 3, 2)",
        (FLAT,),
    )
    req = runner.Request((runner.RunSpec("aggressive"),), strategies=("craft",), budget=5_000_000)
    [run_id] = runner.run(conn, data, req)
    rows = conn.execute(
        "SELECT sku_id, planned_qty, qty, sold_qty, cost, pred_cost, tier FROM backtest_trade"
        " WHERE run_id = %s AND strategy = 'craft' AND sku_id = %s AND NOT unmade",
        (run_id, CYCLE),
    ).fetchall()
    assert rows and any(r[3] > 0 for r in rows)
    for _sku, planned, qty, _sold, cost, pred, tier in rows:
        assert qty == planned and qty % 4 == 0 and tier in ("A", "B", "C")
        # a flat item near 9,000 (or a cheap one near 5,400) and two threads each craft
        assert 5_000 < cost / (qty / 4) < 12_000 and pred > 0


def test_a_cooldown_recipe_is_made_once_per_cooldown_by_ones_own_characters(
    synth: tuple[psycopg.Connection, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Asked every hour, the plan would make it every hour (found on the first VPS run)."""
    conn, data = synth
    conn.execute(
        "INSERT INTO recipe (recipe_id, profession_id, name, crafted_item_id, yield_min,"
        " yield_max, cooldown_s, source, status)"
        " VALUES (9, 197, 'Cloth', %s, 4, 4, 82800, 'blizzard', 'ok')",
        (CYCLE,),
    )
    conn.execute("INSERT INTO recipe_reagent (recipe_id, item_id, qty) VALUES (9, %s, 1)", (FLAT,))
    conn.execute(  # the item that teaches it: skill 250
        "INSERT INTO item (item_id, name, is_commodity, status, class_id, subclass_id,"
        " skill_profession_id, skill_level)"
        " VALUES (4, 'Pattern: Cloth', false, 'ok', 9, 2, 197, 250)"
    )
    with pytest.raises(ValueError, match="no such user"):
        runner.user_crafting(conn, None, 111)

    def made(crafting: CraftSettings | None) -> list[datetime]:
        req = runner.Request(
            (runner.RunSpec("aggressive"),), ("craft",), budget=5_000_000, crafting=crafting
        )
        [run_id] = runner.run(conn, data, req)
        rows = conn.execute(
            "SELECT opened, qty FROM backtest_trade WHERE run_id = %s AND NOT unmade"
            " ORDER BY opened",
            (run_id,),
        ).fetchall()
        assert all(q == 4 for _t, q in rows)  # one craft of four
        return [t for t, _q in rows]

    times = made(None)
    assert len(times) > 1
    assert all(b - a >= timedelta(hours=23) for a, b in pairwise(times))
    assert made(CraftSettings({197: 148}, skills={197: [148]})) == []  # skill too low

    user = conn.execute(
        "INSERT INTO app_user (username, password_hash) VALUES ('tess', 'x') RETURNING user_id"
    ).fetchone()
    assert user is not None
    chars = [{"name": "T", "house_id": 111, "professions": [{"id": 197, "skill": 300}]}]
    write_characters(conn, user[0], chars)
    mine = runner.user_crafting(conn, None, 111)
    assert mine == runner.user_crafting(conn, "TESS", 111) and mine.skills == {197: [300]}
    assert made(mine) == times

    # a second way to the same cloth: with a cooldown of its own it is made in between,
    # sharing the first one's (the transmutes, spec 08 section 2) it is not
    conn.execute(
        "INSERT INTO recipe (recipe_id, profession_id, name, crafted_item_id, yield_min,"
        " yield_max, cooldown_s, source, status)"
        " VALUES (10, 197, 'Cloth again', %s, 4, 4, 82800, 'blizzard', 'ok')",
        (CYCLE,),
    )
    conn.execute("INSERT INTO recipe_reagent (recipe_id, item_id, qty) VALUES (10, %s, 1)", (FLAT,))
    assert len(made(None)) > len(times)
    monkeypatch.setattr(craft_job, "cooldown_groups", lambda: {9: "cloth", 10: "cloth"})
    assert made(None) == times
