"""Spec 10 section 6: export and import of the dev dataset."""

from __future__ import annotations

import tracemalloc
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import orjson
import polars as pl
import psycopg
import pytest

from fah import devdata
from fah.analytics import rollup
from fah.collector import archive
from fah.db.migrate import migrate
from fah.pipeline import run
from tests.conftest import FIXTURES

pytestmark = pytest.mark.db

TS = datetime(2026, 12, 15, 12, 3, 28, tzinfo=UTC)
COM = orjson.loads((FIXTURES / "commodities_111.json").read_bytes())


def _dump(conn: psycopg.Connection, skus: list[int]) -> dict[str, Any]:
    return {
        "sku_hour": conn.execute(
            "SELECT * FROM sku_hour WHERE sku_id = ANY(%s) ORDER BY 1, 2, 3", (skus,)
        ).fetchall(),
        "sku_day": conn.execute(
            "SELECT * FROM sku_day WHERE sku_id = ANY(%s) ORDER BY 1, 2, 3", (skus,)
        ).fetchall(),
        "snapshot": conn.execute(
            "SELECT snapshot_id, ts, prev_ts, flows_done, lifecycle FROM snapshot ORDER BY 1"
        ).fetchall(),
        "item": conn.execute(
            "SELECT item_id, name, is_commodity, first_seen FROM item WHERE item_id IN"
            " (SELECT item_id FROM sku WHERE sku_id = ANY(%s)) ORDER BY 1",
            (skus,),
        ).fetchall(),
    }


def test_export_import_round_trip(db: psycopg.Connection, tmp_path: Path) -> None:
    migrate(db)
    data = tmp_path / "data"
    for step in range(2):
        ts = TS + timedelta(hours=step)
        rows = COM["auctions"][step * 7 :]
        body = orjson.dumps({"auctions": rows})
        run.ingest(db, data / "raw", house=111, kind="commodities", ts=ts, body=body, fetched_at=ts)
    rollup.rollup_range(db, TS.date(), TS.date())
    now = TS + timedelta(hours=2)

    m = devdata.export_dev(db, data, days=21, top=5, now=now)
    assert m["rows"]["sku"] == 5 and m["norm_snapshots"] == 2
    # nothing to add: all of it is two hours old, and no gear is on the market
    assert (m["added"], m["lacking"]) == ([], [devdata.VARIANTS])
    assert m["bytes"] < devdata.SIZE_LIMIT
    skus = [r[0] for r in db.execute("SELECT sku_id FROM sku ORDER BY 1").fetchall()]
    chosen = devdata.top_skus(db, now - timedelta(days=21), 5)["sku_id"].to_list()
    before = _dump(db, chosen)
    assert len(before["sku_hour"]) > 0 and len(skus) > 5

    db.execute("DROP SCHEMA public CASCADE")
    db.execute("CREATE SCHEMA public")
    fresh = tmp_path / "fresh"
    counts = devdata.import_dev(db, fresh, data / "export" / "dev")
    assert counts["norm_files"] == 2
    assert _dump(db, chosen) == before
    norm = archive.list_snapshots(fresh / "raw", "norm", 111, "commodities")
    assert [s.ts for s in norm] == [TS, TS + timedelta(hours=1)]
    with pytest.raises(RuntimeError):
        devdata.import_dev(db, fresh, data / "export" / "dev")
    assert devdata.import_dev(db, fresh, data / "export" / "dev", force=True)["sku"] == 5


def test_export_has_no_user_data(db: psycopg.Connection, tmp_path: Path) -> None:
    """P10 acceptance: no `trade`, `setting`, `watchlist` or `alert` rows in the export, and
    nothing that the in-game addon recorded (P18)."""
    migrate(db)
    data = tmp_path / "data"
    body = orjson.dumps({"auctions": COM["auctions"]})
    run.ingest(db, data / "raw", house=111, kind="commodities", ts=TS, body=body, fetched_at=TS)
    sku = db.execute("SELECT min(sku_id) FROM sku").fetchone()[0]  # type: ignore[index]
    marker = "secret-user-note-7f3a"
    db.execute(
        "INSERT INTO trade (user_id, ts, house_id, sku_id, side, qty, unit_price, total, note)"
        " VALUES (1, %s, 111, %s, 'buy', 1, 5, 5, %s)",
        (TS, sku, marker),
    )
    db.execute(
        "INSERT INTO setting (key, value) VALUES ('x_marker', to_jsonb(%s::text))", (marker,)
    )
    db.execute(
        "INSERT INTO watchlist (user_id, sku_id, house_id, note) VALUES (1, %s, 111, %s)",
        (sku, marker),
    )
    db.execute("INSERT INTO wallet_log (user_id, ts, copper) VALUES (1, %s, 123456789)", (TS,))
    db.execute(
        "INSERT INTO addon_character (guid, user_id, name, faction, house_id, include)"
        " VALUES ('Player-1-0000000A', 1, %s, 'Alliance', 111, true)",
        (marker,),
    )
    db.execute(
        "INSERT INTO addon_record (user_id, record_id, guid, ts, kind, payload)"
        " VALUES (1, 'AAAA0001-1-1', 'Player-1-0000000A', %s, 'letter',"
        " jsonb_build_object('name', %s::text))",
        (TS, marker),
    )
    db.execute(
        "INSERT INTO addon_trade (trade_id, user_id, record_id, booking)"
        " SELECT trade_id, 1, %s, 1 FROM trade",
        (marker,),
    )
    devdata.export_dev(db, data, days=21, top=5, now=TS + timedelta(hours=1))
    out = data / "export" / "dev"
    names = {p.stem for p in out.glob("*.parquet")}
    assert names == {
        "item",
        "sku",
        "bonus_suffix",
        "vendor_item",
        "snapshot",
        "sku_hour",
        "sku_day",
    }
    assert not any(
        n.startswith(("trade", "setting", "watchlist", "alert", "wallet", "user", "addon"))
        for n in names
    )
    for p in out.rglob("*"):
        if p.is_file():
            assert marker.encode() not in p.read_bytes(), p


def test_export_has_no_tooltip_html(db: psycopg.Connection, tmp_path: Path) -> None:
    """P15: the export goes to a public branch; Wowhead's tooltip HTML stays out of it,
    for a bonus suffix as for an item."""
    migrate(db)
    data = tmp_path / "data"
    body = orjson.dumps({"auctions": COM["auctions"]})
    run.ingest(db, data / "raw", house=111, kind="commodities", ts=TS, body=body, fetched_at=TS)
    marker = "<table><tr><td>wowhead-tooltip-5c1e</td></tr></table>"
    db.execute(
        "INSERT INTO bonus_suffix (bonus_key, suffix_name, status, source, sample_item_id,"
        " tooltip, tooltip_at) VALUES ('1707', 'of the Monkey', 'ok', 'wowhead', 1, %s, %s)",
        (marker, TS),
    )
    devdata.export_dev(db, data, days=21, top=5, now=TS + timedelta(hours=1))
    out = data / "export" / "dev"
    assert pl.read_parquet(out / "bonus_suffix.parquet").columns == [
        "bonus_key",
        "suffix_name",
        "status",
        "source",
        "sample_item_id",
        "fetched_at",
    ]
    for p in out.rglob("*"):
        if p.is_file():
            assert b"wowhead-tooltip-5c1e" not in p.read_bytes(), p


def test_raw_days_widens_the_window_of_books(db: psycopg.Connection, tmp_path: Path) -> None:
    """P16: the backtest replays more order books than the default 48 hours."""
    migrate(db)
    data = tmp_path / "data"
    body = orjson.dumps({"auctions": COM["auctions"]})
    for days in (0, 3, 5):
        ts = TS + timedelta(days=days)
        run.ingest(db, data / "raw", house=111, kind="commodities", ts=ts, body=body, fetched_at=ts)
    now = TS + timedelta(days=5, hours=1)
    m = devdata.export_dev(db, data, top=5, now=now)
    assert (m["norm_snapshots"], m["norm_hours"]) == (1, 48)
    m = devdata.export_dev(db, data, top=5, raw_days=3, now=now)
    assert (m["norm_snapshots"], m["norm_hours"]) == (2, 72)
    m = devdata.export_dev(db, data, top=5, raw_days=14, now=now)
    assert m["norm_snapshots"] == 3


# `late` is NULL in every row of the first parts, `never` in all
_TABLE = (
    "SELECT i AS n, CASE WHEN i > 6 THEN i * 1.5::float8 END AS late, NULL::int AS never,"
    " 'sku ' || i AS name, timestamptz '2026-12-15 12:03:28Z' + i * interval '1 hour' AS ts"
    " FROM generate_series(1, %s) i ORDER BY i"
)


@pytest.mark.parametrize("part", [1, 3, 5, 10, 11])
def test_a_table_read_in_parts_is_complete(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch, part: int
) -> None:
    monkeypatch.setattr(devdata, "PART_ROWS", part)
    frame = devdata._frame(db, _TABLE, (10,))
    assert frame.rows() == db.execute(_TABLE, (10,)).fetchall()
    types = [pl.Int64, pl.Float64, pl.Null, pl.String]
    assert [frame.schema[c] for c in ("n", "late", "never", "name")] == types
    empty = devdata._frame(db, _TABLE, (0,))
    assert (empty.height, empty.columns) == (0, ["n", "late", "never", "name", "ts"])


def test_a_large_table_is_not_in_memory_as_python_values(
    db: psycopg.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """30 days of hourly rows took 2.2 GB that way; the worker's container, in which the export
    runs, has 1.5 GB."""
    monkeypatch.setattr(devdata, "PART_ROWS", 1_000)

    def peak(rows: int) -> int:
        tracemalloc.start()
        try:
            assert devdata._frame(db, _TABLE, (rows,)).height == rows
            return tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()

    # two parts at most: the one that is read and the one before it
    assert peak(20_000) < 2 * peak(2_000)


def _auction(id_: int, item: int, bonus: int | None, qty: int = 1) -> dict[str, Any]:
    ref: dict[str, Any] = {"id": item}
    if bonus is not None:
        ref["bonus_lists"] = [bonus]
    price = {"buyout": 5000} if bonus is not None else {"unit_price": 50}
    return {"id": id_, "item": ref, "quantity": qty, "time_left": "VERY_LONG", **price}


def test_export_adds_variants_and_an_item_with_little_history(
    db: psycopg.Connection, tmp_path: Path
) -> None:
    """The page checks need items that are seldom among the most traded skus."""
    migrate(db)
    data = tmp_path / "data"
    old_goods = [_auction(i, 100 + i, None, 1000 * i) for i in range(1, 6)]
    gear = [_auction(20, 200, 12742), _auction(21, 201, 12742), _auction(22, 201, 12727)]
    steps = 18  # 51 hours: over 48 for everything but the newcomer
    for step in range(steps):
        ts = TS + timedelta(hours=3 * step)
        goods = old_goods + ([_auction(9, 109, None, 3)] if step == steps - 1 else [])
        for kind, rows in (("commodities", goods), ("auctions", gear)):
            body = orjson.dumps({"auctions": rows})
            run.ingest(db, data / "raw", house=111, kind=kind, ts=ts, body=body, fetched_at=ts)  # type: ignore[arg-type]
    rollup.rollup_range(db, TS.date(), ts.date())
    now = ts + timedelta(minutes=30)
    sku_of = {
        (i, b): s for i, b, s in db.execute("SELECT item_id, bonus_key, sku_id FROM sku").fetchall()
    }
    variants = {sku_of[201, "12742"], sku_of[201, "12727"]}
    newcomer = sku_of[109, ""]

    everything = devdata.export_dev(db, data, top=50, now=now)
    assert (everything["added"], everything["lacking"]) == ([], [])

    m = devdata.export_dev(db, data, top=2, raw_days=3, now=now)
    chosen = set(devdata.top_skus(db, now - timedelta(days=21), 2)["sku_id"].to_list())
    assert chosen == {sku_of[105, ""], sku_of[104, ""]}
    assert {(a["house_id"], a["sku_id"], a["why"]) for a in m["added"]} == {
        *((111, s, devdata.VARIANTS) for s in variants),
        (111, newcomer, devdata.LITTLE_HISTORY),
    }
    assert m["lacking"] == []

    added = [*variants, newcomer]
    before = _dump(db, added)
    db.execute("DROP SCHEMA public CASCADE")
    db.execute("CREATE SCHEMA public")
    fresh = tmp_path / "fresh"
    counts = devdata.import_dev(db, fresh, data / "export" / "dev")
    assert counts["sku"] == 5
    assert _dump(db, added) == before
    assert len(before["sku_hour"]) == 2 * steps + 1 and len(before["sku_day"]) > 2
    # what market.cjs looks for: both variants on the market, the newcomer without a rate
    latest = db.execute("SELECT sku_id, sold_per_day IS NULL, kind FROM sku_latest").fetchall()
    assert set(latest) == {
        *((s, False, "commodities") for s in chosen),
        *((s, False, "auctions") for s in variants),
        (newcomer, True, "commodities"),
    }
    in_books = db.execute("SELECT DISTINCT sku_id FROM book_level").fetchall()
    assert {s for (s,) in in_books} == chosen | set(added)
    for kind, items in (("auctions", {201}), ("commodities", {104, 105, 109})):
        norm = archive.list_snapshots(fresh / "raw", "norm", 111, kind)
        assert len(norm) == steps
        assert set(archive.read_norm(norm[-1].path)["item_id"].to_list()) == items


def _skus(*rows: tuple[int, int, int, str, int, str | None, bool, bool]) -> pl.DataFrame:
    """`(house, sku, item, bonus key, gold, kind if on the market, young, chosen)`"""
    names = ["house_id", "sku_id", "item_id", "bonus_key", "gold", "kind", "young", "chosen"]
    return pl.DataFrame(rows, schema=names, orient="row").with_columns(
        pl.col("kind").cast(pl.String), qty=pl.lit(1)
    )


A = "auctions"
OLD_STOCK = (111, 1, 10, "", 900, "commodities", False, True)
YOUNG_STOCK = (111, 2, 11, "", 800, "commodities", True, True)


@pytest.mark.parametrize(
    ("rows", "added"),
    [
        # both on the market of one house, before a more traded pair on two houses
        (
            [
                (111, 3, 20, "7", 5, A, False, False),
                (111, 4, 20, "8", 5, A, False, False),
                (111, 5, 21, "7", 70, A, False, False),
                (112, 6, 21, "8", 70, A, False, False),
            ],
            {(111, 3), (111, 4)},
        ),
        # the item with a chosen variant needs one more only, its most traded
        (
            [
                (111, 3, 20, "7", 50, A, False, False),
                (111, 4, 20, "8", 50, A, False, False),
                (111, 5, 21, "7", 9, A, False, True),
                (111, 6, 21, "8", 2, A, False, False),
                (111, 7, 21, "9", 3, A, False, False),
            ],
            {(111, 7)},
        ),
        # two houses, before a more traded pair with one off the market
        (
            [
                (111, 3, 20, "7", 5, A, False, False),
                (112, 4, 20, "8", 5, A, False, False),
                (111, 5, 21, "7", 70, A, False, False),
                (111, 6, 21, "8", 70, None, False, False),
            ],
            {(111, 3), (112, 4)},
        ),
        # one off the market; the listed one must have a bonus key for the page check
        (
            [
                (111, 3, 20, "", 70, A, False, False),
                (111, 4, 20, "8", 70, None, False, False),
                (111, 5, 21, "7", 5, A, False, False),
                (111, 6, 21, "8", 5, None, False, False),
            ],
            {(111, 5), (111, 6)},
        ),
        # the chosen skus hold a pair already
        (
            [
                (111, 3, 20, "7", 5, A, False, True),
                (112, 4, 20, "8", 5, None, False, True),
                (111, 5, 21, "7", 70, A, False, False),
                (111, 6, 21, "8", 70, A, False, False),
            ],
            set(),
        ),
    ],
)
def test_choice_of_variants(rows: list[Any], added: set[tuple[int, int]]) -> None:
    frame, lacking = devdata.missing_examples(_skus(OLD_STOCK, YOUNG_STOCK, *rows))
    assert set(frame.select("house_id", "sku_id").iter_rows()) == added
    assert set(frame["why"].to_list()) <= {devdata.VARIANTS} and lacking == []


def test_no_variants_to_choose() -> None:
    """One sku on two houses is no pair, nor are two that are both off the market."""
    rows = [
        (111, 3, 20, "7", 5, A, False, False),
        (112, 3, 20, "7", 5, A, False, False),
        (111, 5, 21, "7", 70, None, False, False),
        (111, 6, 21, "8", 70, None, False, False),
    ]
    frame, lacking = devdata.missing_examples(_skus(OLD_STOCK, YOUNG_STOCK, *rows))
    assert frame.is_empty() and lacking == [devdata.VARIANTS]


def test_choice_of_little_history() -> None:
    pair = [(111, 3, 20, "7", 5, A, False, True), (111, 4, 20, "8", 5, A, False, True)]
    young = [
        (111, 5, 12, "", 3, "commodities", True, False),
        (112, 6, 13, "", 9, "commodities", True, False),
        (112, 7, 14, "", 99, None, False, False),
    ]
    frame, lacking = devdata.missing_examples(_skus(OLD_STOCK, *pair, *young))
    assert frame.rows() == [(112, 6, devdata.LITTLE_HISTORY)] and lacking == []
    # an added variant that is young itself serves for both
    pair = [(111, 3, 20, "7", 5, A, True, False), (111, 4, 20, "8", 5, A, False, False)]
    frame, lacking = devdata.missing_examples(_skus(OLD_STOCK, *pair, *young))
    assert set(frame["sku_id"].to_list()) == {3, 4} and lacking == []
