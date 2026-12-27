"""Dev dataset (spec 10 section 6): a small slice of the VPS database and archive for
development sessions. Market data only; trades and settings are never exported.

`export_dev` writes Parquet files and a manifest to `data/export/dev/`; `import_dev`
loads them into an empty database and data directory. The normalized snapshots are cut
to the exported skus to stay under the size budget. The skus are the most traded ones of
each house, and a few more where the page checks need an item that is not among them.
"""

from __future__ import annotations

import json
import logging
import shutil
from datetime import UTC, datetime, timedelta
from itertools import batched
from pathlib import Path
from typing import Any

import polars as pl
import psycopg
from psycopg import sql

from fah.analytics.latest import (
    RATE_WINDOW_DAYS,
    house_as_of,
    newest_snapshot,
    refresh_all,
)
from fah.collector import archive
from fah.pipeline.run import PIPELINE_VERSION

log = logging.getLogger(__name__)

SIZE_LIMIT = 250 * 1024 * 1024  # as LIMIT in deploy/publish-dev-data.sh
NORM_HOURS = 48  # the default window of normalized snapshots; `raw_days` widens it
PART_ROWS = 20_000  # `_frame` turns the rows of a table into frames in parts of this size

# table -> SELECT list; JSON columns as text so Parquet and COPY handle them plainly.
# `item.raw` (the stored API documents) is left out: large and not needed.
_ITEM_COLS = (
    "item_id, name, is_commodity, status, first_seen, fetched_at, name_i18n::text AS"
    " name_i18n, quality, class_id, subclass_id, class_name, subclass_name, item_level,"
    " required_level, inventory_type, vendor_sell, vendor_list_price, purchase_quantity,"
    " max_stack, is_stackable, icon, icon_status, source, retry_at"
)
# Not `tooltip`, `tooltip_at`: the export is public and the HTML is Wowhead's (P15). A
# loaded row has `tooltip_at` NULL, so a worker with network access fetches it again.
_SUFFIX_COLS = "bonus_key, suffix_name, status, source, sample_item_id, fetched_at"
_SNAPSHOT_COLS = (
    "snapshot_id, house_id, kind, ts, prev_ts, fetched_at, n_rows, bytes, norm_path,"
    " processed_at, pipeline_version, flows_done, lifecycle::text AS lifecycle"
)


def _frame(
    conn: psycopg.Connection, query: sql.Composable | str, params: Any = None
) -> pl.DataFrame:
    """The rows of `query`, read in parts: the export runs beside the worker, in its container.
    An hourly row takes about 2.7 KB as Python values and under 0.2 KB in a frame, and 30 days
    of the exported skus are 800,000 rows."""
    parts: list[pl.DataFrame] = []
    with conn.cursor() as cur:
        stream = cur.stream(query, params, size=1_000)  # type: ignore[arg-type]
        for rows in batched(stream, PART_ROWS, strict=False):
            names = [d.name for d in cur.description or []]
            parts.append(pl.DataFrame(rows, schema=names, orient="row", infer_schema_length=None))
    if not parts:  # a stream without rows does not name its columns
        empty = conn.execute(query, params)  # type: ignore[arg-type]
        return pl.DataFrame(schema={d.name: pl.String for d in empty.description or []})
    # relaxed: a column that is NULL in every row of a part has no type there
    return pl.concat(parts, how="vertical_relaxed")


_RANKED_SCHEMA = {
    "house_id": pl.Int64,
    "sku_id": pl.Int64,
    "item_id": pl.Int64,
    "bonus_key": pl.String,
    "gold": pl.Int64,
    "qty": pl.Int64,
    "rk": pl.Int64,
}


def _ranked_skus(conn: psycopg.Connection, since: datetime) -> pl.DataFrame:
    """Every sku seen on a house since `since`, ranked per house by gold traded
    (estimated sales value, then listed quantity for skus without flows yet)."""
    rows = conn.execute(
        "SELECT h.house_id, h.sku_id, s.item_id, s.bonus_key, h.gold, h.qty,"
        " row_number() OVER (PARTITION BY h.house_id ORDER BY h.gold DESC, h.qty DESC, h.sku_id)"
        " FROM (SELECT house_id, sku_id, coalesce(sum(sold_value), 0)::bigint AS gold,"
        "   sum(qty)::bigint AS qty FROM sku_hour WHERE ts > %s GROUP BY house_id, sku_id) h"
        " JOIN sku s USING (sku_id)",
        (since,),
    ).fetchall()
    return pl.DataFrame(rows, schema=_RANKED_SCHEMA, orient="row")


def _top(ranked: pl.DataFrame, top: int) -> pl.DataFrame:
    return (
        ranked.filter(pl.col("rk") <= top).select("house_id", "sku_id").sort("house_id", "sku_id")
    )


def top_skus(conn: psycopg.Connection, since: datetime, top: int) -> pl.DataFrame:
    """`(house_id, sku_id)`: the `top` skus per house by gold traded since `since`."""
    return _top(_ranked_skus(conn, since), top)


def _market_now(conn: psycopg.Connection) -> pl.DataFrame:
    """`(house_id, sku_id, kind, young)` of every sku on the market at the newest snapshot
    of its stream, as `sku_latest` will hold them once the export is loaded. `young`: too few
    covered hours for a sales rate (spec 04 section 6)."""
    listed: list[tuple[int, int, str, bool]] = []
    streams = conn.execute("SELECT DISTINCT house_id, kind FROM snapshot ORDER BY 1, 2").fetchall()
    young: dict[int, set[int]] = {}
    for house in {int(h) for h, _ in streams}:
        rows = conn.execute(
            "SELECT sku_id FROM sales_rates(%s, %s, %s) WHERE sold_per_day IS NULL",
            (house, house_as_of(conn, house), RATE_WINDOW_DAYS),
        )
        young[house] = {int(r[0]) for r in rows}
    for house, kind in streams:
        newest = newest_snapshot(conn, house, kind)
        if newest is None:
            continue
        rows = conn.execute(
            "SELECT sku_id FROM sku_hour"
            " WHERE house_id = %s AND ts = %s AND snapshot_id = %s AND qty > 0",
            (house, newest[1], newest[0]),
        )
        listed += [(house, int(r[0]), kind, int(r[0]) in young[house]) for r in rows]
    return pl.DataFrame(
        listed,
        schema={"house_id": pl.Int64, "sku_id": pl.Int64, "kind": pl.String, "young": pl.Boolean},
        orient="row",
    ).unique(["house_id", "sku_id"], keep="first", maintain_order=True)


# The items that the page checks need beside the most traded ones (frontend/e2e/market.cjs)
VARIANTS = "gear item with two variants"
LITTLE_HISTORY = "item with little history"


def _variants(skus: pl.DataFrame) -> pl.DataFrame:
    """Two skus of one gear item, at least one of them on the market: both on the same house
    if there are such, else on two houses, else one of them off the market. Among those, the
    item that needs the fewest additions, then the most traded. Empty if there is none."""
    best_first = skus.filter(pl.col("kind").is_null() | (pl.col("kind") == "auctions")).sort(
        [pl.col("kind").is_not_null(), "chosen", "gold", "qty", "sku_id", "house_id"],
        descending=[True, True, True, True, False, False],
    )
    listed = best_first.filter(pl.col("kind").is_not_null())
    for pool, key in ((listed, ["house_id", "item_id"]), (best_first, ["item_id"])):
        pairs = (
            pool.unique([*key, "sku_id"], keep="first", maintain_order=True)
            .filter(pl.int_range(pl.len()).over(key) < 2)
            .filter(
                pl.len().over(key) == 2,
                # the page check finds a single listed variant by its bonus key
                (pl.col("kind").is_not_null() & (pl.col("bonus_key") != "")).any().over(key)
                | pl.col("kind").is_not_null().all().over(key),
            )
            .with_columns(
                n_chosen=pl.col("chosen").sum().over(key),
                n_listed=pl.col("kind").is_not_null().sum().over(key),
                pair_gold=pl.col("gold").sum().over(key),
            )
            .sort(
                ["n_listed", "n_chosen", "pair_gold", *key, "sku_id"],
                descending=[True, True, True, *(False for _ in key), False],
            )
        )
        if pairs.height:
            return pairs.head(2).select(skus.columns)
    return skus.clear()


def _little_history(skus: pl.DataFrame) -> pl.DataFrame:
    """The most traded sku on the market without a sales rate for lack of hours."""
    return (
        skus.filter(pl.col("young").fill_null(False))
        .sort(
            ["gold", "qty", "sku_id", "house_id"],
            descending=[True, True, False, False],
        )
        .head(1)
    )


def missing_examples(skus: pl.DataFrame) -> tuple[pl.DataFrame, list[str]]:
    """What the chosen skus lack for the page checks: `(house_id, sku_id, why)` to add, and
    the kinds of item that no sku of the window can serve. Pure. `skus`: one row per house and
    sku with `item_id, bonus_key, gold, qty, chosen` and, for those on the market at the newest
    snapshot, `kind` and `young`."""
    added: list[tuple[int, int, str]] = []
    lacking: list[str] = []
    for why, find in ((VARIANTS, _variants), (LITTLE_HISTORY, _little_history)):
        if find(skus.filter("chosen")).height:
            continue
        found = find(skus)
        if not found.height:
            lacking.append(why)
        new = found.filter(~pl.col("chosen")).select("house_id", "sku_id")
        added += [(h, s, why) for h, s in new.iter_rows()]
        # an added variant may be the item with little history too
        skus = skus.with_columns(
            chosen=pl.col("chosen")
            | pl.struct("house_id", "sku_id").is_in(new.to_struct().implode())
        )
    frame = pl.DataFrame(
        added,
        schema={"house_id": pl.Int64, "sku_id": pl.Int64, "why": pl.String},
        orient="row",
    )
    return frame, lacking


def export_dev(
    conn: psycopg.Connection,
    data_dir: Path,
    *,
    days: int = 21,
    top: int = 400,
    raw_days: int | None = None,
    out: Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """`raw_days`: days of normalized snapshots to include (None: `NORM_HOURS`); the
    backtest replays them (P16)."""
    now = now or datetime.now(UTC)
    norm_hours = NORM_HOURS if raw_days is None else raw_days * 24
    since = now - timedelta(days=days)
    out = out or data_dir / "export" / "dev"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    with conn.transaction():
        # One view of the database: the worker goes on storing snapshots meanwhile, and an
        # added sku must be on the market of the newest snapshot that is exported.
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        ranked = _ranked_skus(conn, since)
        added, lacking = missing_examples(
            ranked.join(_market_now(conn), on=["house_id", "sku_id"], how="left").with_columns(
                chosen=pl.col("rk") <= top
            )
        )
        sel = pl.concat([_top(ranked, top), added.select("house_id", "sku_id")]).sort(
            "house_id", "sku_id"
        )
        del ranked
        conn.execute("CREATE TEMP TABLE tmp_sel (house_id INT, sku_id INT) ON COMMIT DROP")
        with conn.cursor() as cur, cur.copy("COPY tmp_sel FROM STDIN") as cp:
            for h, s in sel.iter_rows():
                cp.write_row((h, s))
        tables = {
            "item": _frame(
                conn,
                f"SELECT {_ITEM_COLS} FROM item WHERE item_id IN (SELECT DISTINCT k.item_id"  # noqa: S608
                " FROM sku k JOIN tmp_sel USING (sku_id)) OR item_id IN"
                " (SELECT item_id FROM vendor_item) ORDER BY item_id",
            ),
            "sku": _frame(
                conn,
                "SELECT * FROM sku WHERE sku_id IN (SELECT sku_id FROM tmp_sel) ORDER BY sku_id",
            ),
            "bonus_suffix": _frame(conn, f"SELECT {_SUFFIX_COLS} FROM bonus_suffix ORDER BY 1"),  # noqa: S608
            "vendor_item": _frame(conn, "SELECT * FROM vendor_item ORDER BY 1"),
            "snapshot": _frame(
                conn,
                f"SELECT {_SNAPSHOT_COLS} FROM snapshot WHERE ts > %s ORDER BY snapshot_id",  # noqa: S608
                (since,),
            ),
            "sku_hour": _frame(
                conn,
                "SELECT h.* FROM sku_hour h JOIN tmp_sel USING (house_id, sku_id)"
                " WHERE h.ts > %s ORDER BY 1, 2, 3",
                (since,),
            ),
            "sku_day": _frame(
                conn,
                "SELECT d.* FROM sku_day d JOIN tmp_sel USING (house_id, sku_id)"
                " WHERE d.day > %s ORDER BY 1, 2, 3",
                (since.date(),),
            ),
        }
    counts: dict[str, int] = {}
    for name, frame in tables.items():
        frame.write_parquet(out / f"{name}.parquet", compression="zstd", compression_level=19)
        counts[name] = frame.height

    norm = _export_norm(data_dir, out, tables["sku"], sel, now - timedelta(hours=norm_hours))
    manifest: dict[str, Any] = {
        "created_at": now.isoformat(),
        "days": days,
        "top": top,
        "added": added.to_dicts(),
        "lacking": lacking,
        "norm_hours": norm_hours,
        "pipeline_version": PIPELINE_VERSION,
        "migrations": [
            r[0] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY 1")
        ],
        "rows": counts,
        "norm_snapshots": norm,
        "bytes": _dir_size(out),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    manifest["bytes"] = _dir_size(out)
    for what in lacking:
        log.warning("dev dataset lacks a %s: the market has none", what)
    if manifest["bytes"] > SIZE_LIMIT:
        log.warning(
            "dev dataset is %.1f MB, over the %d MB budget",
            manifest["bytes"] / 2**20,
            SIZE_LIMIT // 2**20,
        )
    return manifest


def _export_norm(
    data_dir: Path, out: Path, skus: pl.DataFrame, sel: pl.DataFrame, after: datetime
) -> int:
    """The normalized snapshots after `after`, cut to the exported skus."""
    root = archive.archive_root(data_dir)
    dest = archive.archive_root(out)
    keys = sel.join(skus.select("sku_id", "item_id", "bonus_key"), on="sku_id")
    n = 0
    for house_dir in sorted((root / "norm").glob("*")) if (root / "norm").is_dir() else []:
        house = int(house_dir.name)
        wanted = keys.filter(pl.col("house_id") == house).select(
            pl.col("item_id").cast(pl.Int32), pl.col("bonus_key").cast(pl.String)
        )
        for kind in ("auctions", "commodities"):
            for snap in archive.list_snapshots(root, "norm", house, kind, after=after):
                frame = archive.read_norm(snap.path).join(
                    wanted, on=["item_id", "bonus_key"], how="semi"
                )
                archive.write_norm(dest, house, kind, snap.ts, frame)
                n += 1
    return n


def _dir_size(path: Path) -> int:
    return sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


# -- import ---------------------------------------------------------------------------------

_LOAD_ORDER = ("item", "sku", "bonus_suffix", "vendor_item", "snapshot", "sku_hour", "sku_day")


def import_dev(
    conn: psycopg.Connection, data_dir: Path, src: Path, *, force: bool = False
) -> dict[str, int]:
    """Load an export into the (migrated) database and `data_dir`. Refuses a database
    that already holds snapshots unless `force`, which first empties the market tables."""
    from fah.db.migrate import migrate

    migrate(conn)
    have = conn.execute("SELECT count(*) FROM snapshot").fetchone()
    if have and have[0] and not force:
        raise RuntimeError("the database already holds snapshots; use --force to replace them")
    counts: dict[str, int] = {}
    with conn.transaction():
        if force:
            conn.execute(
                "TRUNCATE sku_latest, sku_day, sku_hour, book_level, snapshot, bonus_suffix,"
                " sku, item CASCADE"
            )
        for name in _LOAD_ORDER:
            path = src / f"{name}.parquet"
            if not path.is_file():
                continue
            frame = pl.read_parquet(path)
            counts[name] = frame.height
            if frame.height == 0:
                continue
            if name == "sku_hour":
                conn.execute(
                    "SELECT ensure_sku_hour_partitions(%s, %s)",
                    (frame["ts"].min(), frame["ts"].max()),
                )
            cols = sql.SQL(", ").join(sql.Identifier(c) for c in frame.columns)
            conflict = sql.SQL(" ON CONFLICT DO NOTHING") if name == "vendor_item" else sql.SQL("")
            with conn.cursor() as cur:
                cur.execute(
                    sql.SQL(
                        "CREATE TEMP TABLE tmp_imp (LIKE {} INCLUDING DEFAULTS) ON COMMIT DROP"
                    ).format(sql.Identifier(name))
                )
                with cur.copy(
                    sql.SQL("COPY tmp_imp ({}) FROM STDIN (FORMAT csv, NULL '\\N')").format(cols)
                ) as cp:
                    cp.write(frame.write_csv(include_header=False, null_value="\\N"))
                cur.execute(
                    sql.SQL("INSERT INTO {} ({}) SELECT {} FROM tmp_imp{}").format(
                        sql.Identifier(name), cols, cols, conflict
                    )
                )
                cur.execute("DROP TABLE tmp_imp")
        conn.execute("SELECT setval('sku_sku_id_seq', coalesce((SELECT max(sku_id) FROM sku), 1))")
        conn.execute(
            "SELECT setval('snapshot_snapshot_id_seq',"
            " coalesce((SELECT max(snapshot_id) FROM snapshot), 1))"
        )
    norm_src = archive.archive_root(src) / "norm"
    if norm_src.is_dir():
        dest = archive.archive_root(data_dir) / "norm"
        shutil.copytree(norm_src, dest, dirs_exist_ok=True)
        counts["norm_files"] = sum(1 for _ in norm_src.rglob("*.parquet"))
    counts["book_level"] = _rebuild_books(conn, data_dir)
    counts["sku_latest"] = sum(refresh_all(conn).values())
    return counts


def _rebuild_books(conn: psycopg.Connection, data_dir: Path) -> int:
    """`book_level` is not exported; rebuild it from each stream's newest normalized
    snapshot (cut to the exported skus) so the order book has data. Returns rows."""
    from fah.pipeline.metrics import book_levels

    root = archive.archive_root(data_dir)
    total = 0
    streams = conn.execute(
        "SELECT DISTINCT ON (house_id, kind) house_id, kind, ts FROM snapshot"
        " ORDER BY house_id, kind, ts DESC"
    ).fetchall()
    skus = pl.DataFrame(
        conn.execute("SELECT item_id, bonus_key, sku_id FROM sku").fetchall(),
        schema={"item_id": pl.Int64, "bonus_key": pl.String, "sku_id": pl.Int64},
        orient="row",
    )
    for house, kind, ts in streams:
        path = archive.snapshot_path(root, "norm", house, kind, ts)
        if not path.is_file():
            continue
        frame = archive.read_norm(path).with_columns(pl.col("item_id").cast(pl.Int64))
        levels = book_levels(frame.join(skus, on=["item_id", "bonus_key"]), ["sku_id"])
        with conn.transaction(), conn.cursor() as cur:
            cur.execute("DELETE FROM book_level WHERE house_id = %s AND kind = %s", (house, kind))
            with cur.copy(
                "COPY book_level (house_id, kind, sku_id, unit_price, qty, n_auctions) FROM STDIN"
            ) as cp:
                for r in levels.iter_rows():
                    cp.write_row((house, kind, *r))
        total += levels.height
    return total
