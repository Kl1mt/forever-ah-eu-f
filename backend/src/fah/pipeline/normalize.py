"""Raw snapshot JSON to normalized listing rows (spec 03 section 1), with the drift
validation of spec 01 section 4. Pure: no database, no network, no files."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Literal

import orjson
import polars as pl

Kind = Literal["auctions", "commodities"]
KINDS: tuple[Kind, ...] = ("auctions", "commodities")

TIME_LEFT: dict[str, int] = {"SHORT": 0, "MEDIUM": 1, "LONG": 2, "VERY_LONG": 3}

NORM_SCHEMA: dict[str, pl.DataType] = {
    "auction_id": pl.Int64(),
    "item_id": pl.Int32(),
    "bonus_key": pl.String(),
    "qty": pl.Int32(),
    "unit_price": pl.Int64(),
    "bid": pl.Int64(),
    "time_left": pl.UInt8(),
    "extra": pl.String(),
}

# Keys a row may carry. Anything else is "unknown": counted and kept in `extra`.
_ROW_KEYS: dict[Kind, frozenset[str]] = {
    "auctions": frozenset({"id", "item", "buyout", "bid", "quantity", "time_left"}),
    "commodities": frozenset({"id", "item", "quantity", "unit_price", "time_left"}),
}
_ITEM_KEYS: dict[Kind, frozenset[str]] = {
    "auctions": frozenset({"id", "bonus_lists", "modifiers", "context"}),
    # Commodity items carry only `id` (FACTS); a bonus list there would be news.
    "commodities": frozenset({"id", "modifiers", "context"}),
}
# Item keys kept in `extra` although known (spec 03: not part of the sku in version 1).
_ITEM_EXTRA_KEYS = ("modifiers", "context")

_I32_MAX = 2**31 - 1
_I64_MAX = 2**63 - 1


class SchemaDriftError(ValueError):
    """The snapshot does not have the shape FACTS.md describes. Keep the body, skip
    processing, raise the `schema_drift` alert."""


@dataclass
class NormalizeStats:
    n_raw: int = 0
    n_rows: int = 0
    dropped_no_price: int = 0
    qty_gt1_auctions: int = 0
    duplicate_ids: int = 0
    with_modifiers: int = 0
    with_context: int = 0
    unknown_keys: Counter[str] = field(default_factory=Counter)

    def as_dict(self) -> dict[str, Any]:
        return {
            "n_raw": self.n_raw,
            "n_rows": self.n_rows,
            "dropped_no_price": self.dropped_no_price,
            "qty_gt1_auctions": self.qty_gt1_auctions,
            "duplicate_ids": self.duplicate_ids,
            "with_modifiers": self.with_modifiers,
            "with_context": self.with_context,
            "unknown_keys": dict(self.unknown_keys),
        }


def _int(value: Any, what: str, i: int, *, maximum: int = _I64_MAX) -> int:
    # bool is an int subclass; a JSON true is not a number here.
    if not isinstance(value, int) or isinstance(value, bool):
        raise SchemaDriftError(f"row {i}: {what} is not an integer: {value!r}")
    if value < 0:
        raise SchemaDriftError(f"row {i}: {what} is negative: {value}")
    if value > maximum:
        raise SchemaDriftError(f"row {i}: {what} is out of range: {value}")
    return value


def bonus_key(bonus_lists: Any, i: int = 0) -> str:
    """Bonus ids sorted ascending and joined with '.'; '' when absent or empty."""
    if bonus_lists is None:
        return ""
    if not isinstance(bonus_lists, list):
        raise SchemaDriftError(f"row {i}: item.bonus_lists is not a list")
    ids = sorted(_int(b, "bonus id", i, maximum=_I32_MAX) for b in bonus_lists)
    return ".".join(str(b) for b in ids)


def empty_frame() -> pl.DataFrame:
    return pl.DataFrame(schema=NORM_SCHEMA)


# A real market does not halve between two snapshots: a response with under half the
# rows of the one before is a cut-off answer, and every listing missing from it would be
# booked as sold, expired or cancelled (spec 01 section 4; P15 finding A-12). Measured on
# the VPS, 2026-12-15 to 12-18, 77 transitions a stream: smallest ratio 0.856 within an
# hour and 0.734 across the 179-minute maintenance gap.
COLLAPSE_RATIO_PCT = 50


def normalize(
    payload: bytes | dict[str, Any],
    kind: Kind,
    *,
    prev_n_rows: int | None = None,
    prev_gap_min: int | None = None,
    max_gap_min: int = 180,
) -> tuple[pl.DataFrame, NormalizeStats]:
    """Normalize one snapshot body.

    `prev_n_rows` is the row count of the stream's previous snapshot; an empty list
    after a non-empty snapshot is drift, not an empty market. `prev_gap_min` is how many
    minutes ago that snapshot was taken: up to `max_gap_min` (the longest gap over which
    flows are computed) a snapshot with under half its rows is drift too; after a longer
    gap the low count is taken as real, and no flows are computed across it anyway.
    Returns the frame sorted by `item_id, bonus_key, unit_price` (nulls last) and the
    counters.
    """
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}")
    doc = orjson.loads(payload) if isinstance(payload, bytes | bytearray) else payload
    if not isinstance(doc, dict):
        raise SchemaDriftError("top level is not a JSON object")
    rows = doc.get("auctions")
    if not isinstance(rows, list):
        raise SchemaDriftError("top-level key 'auctions' is missing or not a list")
    if not rows and prev_n_rows:
        raise SchemaDriftError(
            f"'auctions' is empty but the previous snapshot had {prev_n_rows} rows"
        )

    stats = NormalizeStats(n_raw=len(rows))
    row_keys = _ROW_KEYS[kind]
    item_keys = _ITEM_KEYS[kind]
    auction_ids: list[int] = []
    item_ids: list[int] = []
    bonus_keys: list[str] = []
    qtys: list[int] = []
    prices: list[int | None] = []
    bids: list[int | None] = []
    time_lefts: list[int] = []
    extras: list[str | None] = []

    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise SchemaDriftError(f"row {i} is not an object")
        try:
            raw_id = row["id"]
            item = row["item"]
            raw_qty = row["quantity"]
            raw_tl = row["time_left"]
            raw_unit = row["unit_price"] if kind == "commodities" else None
        except KeyError as exc:
            raise SchemaDriftError(f"row {i} ({kind}) lacks required key {exc.args[0]!r}") from None
        if not isinstance(item, dict) or "id" not in item:
            raise SchemaDriftError(f"row {i}: 'item' is not an object with 'id'")

        extra: dict[str, Any] = {}
        for key in row.keys() - row_keys:
            stats.unknown_keys[key] += 1
            extra[key] = row[key]
        for key in item.keys() - item_keys:
            stats.unknown_keys[f"item.{key}"] += 1
            extra[f"item.{key}"] = item[key]
        for key in _ITEM_EXTRA_KEYS:
            if key in item:
                extra[key] = item[key]
        if "modifiers" in item:
            stats.with_modifiers += 1
        if "context" in item:
            stats.with_context += 1

        tl = TIME_LEFT.get(raw_tl) if isinstance(raw_tl, str) else None
        if tl is None:
            raise SchemaDriftError(f"row {i}: unknown time_left {raw_tl!r}")
        qty = _int(raw_qty, "quantity", i, maximum=_I32_MAX)
        if qty == 0:
            raise SchemaDriftError(f"row {i}: quantity is 0")

        unit: int | None
        bid: int | None
        if kind == "commodities":
            unit = _int(raw_unit, "unit_price", i)
            bid = None
            if unit == 0:  # not a price (P15, A-13): dropped and counted, never stored as 0
                stats.dropped_no_price += 1
                continue
        else:
            buyout = row.get("buyout")
            buyout = None if buyout is None else _int(buyout, "buyout", i)
            raw_bid = row.get("bid")
            bid = None if raw_bid is None else _int(raw_bid, "bid", i)
            if not buyout:  # absent or 0: no buyout
                unit = None
            else:
                if qty > 1:
                    stats.qty_gt1_auctions += 1
                unit = buyout // qty or None  # under one copper a unit: no unit price
            if unit is None and not bid:
                stats.dropped_no_price += 1
                continue

        auction_ids.append(_int(raw_id, "id", i))
        item_ids.append(_int(item["id"], "item.id", i, maximum=_I32_MAX))
        bonus_keys.append("" if kind == "commodities" else bonus_key(item.get("bonus_lists"), i))
        qtys.append(qty)
        prices.append(unit)
        bids.append(bid)
        time_lefts.append(tl)
        extras.append(orjson.dumps(extra, option=orjson.OPT_SORT_KEYS).decode() if extra else None)

    frame = pl.DataFrame(
        {
            "auction_id": auction_ids,
            "item_id": item_ids,
            "bonus_key": bonus_keys,
            "qty": qtys,
            "unit_price": prices,
            "bid": bids,
            "time_left": time_lefts,
            "extra": extras,
        },
        schema=NORM_SCHEMA,
    ).sort(["item_id", "bonus_key", "unit_price", "auction_id"], nulls_last=True)
    if frame.is_empty() and prev_n_rows:
        # Every row lost its price (for example `buyout` renamed): not an empty market.
        raise SchemaDriftError(
            f"all {len(rows)} rows were dropped for lack of a price but the previous"
            f" snapshot had {prev_n_rows} rows"
        )
    frame, stats.duplicate_ids = resolve_repeated_ids(frame)
    stats.n_rows = frame.height
    if (
        prev_n_rows
        and prev_gap_min is not None
        and prev_gap_min <= max_gap_min
        and frame.height * 100 < prev_n_rows * COLLAPSE_RATIO_PCT
    ):
        raise SchemaDriftError(
            f"{frame.height} rows, under {COLLAPSE_RATIO_PCT}% of the {prev_n_rows} rows of the"
            f" snapshot {prev_gap_min} minutes before"
        )
    return frame, stats


def resolve_repeated_ids(frame: pl.DataFrame) -> tuple[pl.DataFrame, int]:
    """One row per auction id; returns the frame and the number of rows dropped.

    FACTS.md (measured on the VPS, P15): an auctions response now and then holds one
    auction twice, each time one with a bid; the copies are identical or differ in `bid`
    only. One row is kept, with the higher bid (no number is computed from `bid`). The
    lifecycle keys its state by id: a repeated id doubled that auction's rows. Copies
    that differ in anything else were never seen and are refused as drift."""
    if frame["auction_id"].n_unique() == frame.height:
        return frame, 0
    copies = frame.filter(pl.col("auction_id").is_duplicated())
    distinct = copies.unique(subset=[c for c in frame.columns if c != "bid"])
    conflicts = distinct.height - distinct["auction_id"].n_unique()
    if conflicts:
        raise SchemaDriftError(f"{conflicts} auction ids appear more than once with different rows")
    kept = frame.with_columns(pl.col("bid").max().over("auction_id")).unique(
        subset="auction_id", keep="first", maintain_order=True
    )
    return kept, frame.height - kept.height
