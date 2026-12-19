"""Trade CSV import and export (spec 09 section 3). Pure: text in, rows out.

Columns, in this order (a header line is required on import; extra columns are ignored):

| column | meaning |
|---|---|
| `ts` | time, ISO 8601 with a zone (`2026-12-20T18:04:00Z`); without a zone it is UTC |
| `house_id` | 111, 114 or 117 (the faction houses, Blackwater) |
| `sku_id` | the sku; may be empty when `item_id` is given (then the item's plain sku) |
| `item_id` | the item (export only needs it for reading; import uses it without `sku_id`) |
| `item_name` | ignored on import |
| `side` | buy, sell, vendor_sell, craft_in, craft_out, deposit_lost, adjust, move |
| `qty` | units, positive; negative only for `adjust` (units removed) |
| `unit_price` | copper per unit; may be empty when `total` is given |
| `total` | copper for the row; may be empty when `unit_price` is given |
| `cut` | the house's cut of a sale; empty: computed (spec 05 section 1) |
| `strategy` | dip, route, vendor, cycle, craft or empty |
| `opp_id` | the opportunity the trade followed, or empty |
| `batch` | a label tying one craft's `craft_in` rows to its `craft_out` row |
| `to_house` | destination house of a `move` |
| `note` | free text |
| `source` | where the row came from; empty on import: `csv` |

Export writes every column, money as integer copper, `batch` renumbered 1, 2, ... in
order of first use, so exporting, importing into an empty ledger and exporting again
gives the same text.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

COLUMNS = (
    "ts",
    "house_id",
    "sku_id",
    "item_id",
    "item_name",
    "side",
    "qty",
    "unit_price",
    "total",
    "cut",
    "strategy",
    "opp_id",
    "batch",
    "to_house",
    "note",
    "source",
)
REQUIRED = ("ts", "house_id", "side", "qty")
MAX_ROWS = 20_000


@dataclass(frozen=True, slots=True)
class Row:
    line: int
    ts: datetime
    house_id: int
    sku_id: int | None
    item_id: int | None
    side: str
    qty: int
    unit_price: int | None
    total: int | None
    cut: int | None
    strategy: str | None
    opp_id: int | None
    batch: str | None
    to_house: int | None
    note: str
    source: str


class CsvError(ValueError):
    pass


def _int(v: str, name: str) -> int | None:
    v = v.strip()
    if v == "":
        return None
    try:
        return int(v)
    except ValueError as exc:
        raise CsvError(f"{name} must be a whole number, got {v!r}") from exc


def parse_ts(v: str) -> datetime:
    v = v.strip()
    if not v:
        raise CsvError("ts is required")
    try:
        ts = datetime.fromisoformat(v.replace("Z", "+00:00"))
        # a zone can carry year 1 or year 9999 out of the calendar: OverflowError
        return ts.replace(tzinfo=UTC) if ts.tzinfo is None else ts.astimezone(UTC)
    except (ValueError, OverflowError) as exc:
        raise CsvError(f"ts must be ISO 8601, got {v[:40]!r}") from exc


def format_ts(ts: datetime) -> str:
    return ts.astimezone(UTC).isoformat().replace("+00:00", "Z")


def parse(text: str) -> tuple[list[Row], list[dict[str, Any]]]:
    """Rows and per-line errors (`{"line", "message"}`); line 1 is the header."""
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")))
    try:
        header = [h.strip().lower() for h in next(reader)]
    except StopIteration:
        return [], [{"line": 1, "message": "empty file"}]
    except csv.Error as exc:
        return [], [{"line": 1, "message": f"not readable as CSV: {exc}"}]
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        return [], [{"line": 1, "message": f"missing columns: {', '.join(missing)}"}]
    if "sku_id" not in header and "item_id" not in header:
        return [], [{"line": 1, "message": "need a sku_id or an item_id column"}]
    idx = {c: header.index(c) for c in COLUMNS if c in header}
    rows: list[Row] = []
    errors: list[dict[str, Any]] = []
    n = 1
    while True:
        n += 1
        try:
            rec = next(reader)
        except StopIteration:
            break
        except csv.Error as exc:  # e.g. a cell longer than the reader's limit
            errors.append({"line": n, "message": f"not readable as CSV: {exc}"})
            break
        if not any(x.strip() for x in rec):
            continue
        if len(rows) + len(errors) >= MAX_ROWS:
            errors.append({"line": n, "message": f"more than {MAX_ROWS} rows"})
            break

        def get(c: str, rec: list[str] = rec) -> str:
            i = idx.get(c)
            return rec[i] if i is not None and i < len(rec) else ""

        try:
            if any("\x00" in x for x in rec):
                raise CsvError("the row holds a NUL character")
            qty = _int(get("qty"), "qty")
            house = _int(get("house_id"), "house_id")
            if qty is None or house is None:
                raise CsvError("house_id and qty are required")
            sku, item = _int(get("sku_id"), "sku_id"), _int(get("item_id"), "item_id")
            if sku is None and item is None:
                raise CsvError("sku_id or item_id is required")
            rows.append(
                Row(
                    line=n,
                    ts=parse_ts(get("ts")),
                    house_id=house,
                    sku_id=sku,
                    item_id=item,
                    side=get("side").strip().lower(),
                    qty=qty,
                    unit_price=_int(get("unit_price"), "unit_price"),
                    total=_int(get("total"), "total"),
                    cut=_int(get("cut"), "cut"),
                    strategy=get("strategy").strip() or None,
                    opp_id=_int(get("opp_id"), "opp_id"),
                    batch=get("batch").strip() or None,
                    to_house=_int(get("to_house"), "to_house"),
                    note=get("note"),
                    source=get("source").strip() or "csv",
                )
            )
        except CsvError as exc:
            errors.append({"line": n, "message": str(exc)})
    return rows, errors


def export(rows: list[dict[str, Any]]) -> str:
    """CSV text of trade rows (dicts with the trade columns plus `item_id`, `item_name`),
    already in ledger order."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(COLUMNS)
    labels: dict[Any, int] = {}
    for r in rows:
        b = r.get("batch")
        if b is not None and b not in labels:
            labels[b] = len(labels) + 1
        w.writerow(
            [
                format_ts(r["ts"]),
                r["house_id"],
                r["sku_id"],
                "" if r.get("item_id") is None else r["item_id"],
                r.get("item_name") or "",
                r["side"],
                r["qty"],
                r["unit_price"],
                r["total"],
                r["cut"],
                r.get("strategy") or "",
                "" if r.get("opp_id") is None else r["opp_id"],
                "" if b is None else labels[b],
                "" if r.get("to_house") is None else r["to_house"],
                r.get("note") or "",
                r.get("source") or "",
            ]
        )
    return out.getvalue()
