"""Metadata coverage report (P03 task 7) and diagnostic D3 (task 9)."""

from __future__ import annotations

from typing import Any

import psycopg

from fah.db.jobs import record_diagnostic


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def coverage(conn: psycopg.Connection) -> dict[str, Any]:
    """Share of skus and of listed quantity (current books, all houses) with a name and
    with a vendor price, split by source ('blizzard', 'wowhead', 'unknown', 'pending')."""
    rows = conn.execute(
        "WITH listed AS (SELECT sku_id, sum(qty) AS q FROM book_level GROUP BY sku_id)"
        " SELECT coalesce(i.source, i.status) AS src, count(*) AS skus,"
        "   count(*) FILTER (WHERE i.vendor_sell IS NOT NULL) AS skus_vendor,"
        "   coalesce(sum(l.q), 0) AS qty,"
        "   coalesce(sum(l.q) FILTER (WHERE i.vendor_sell IS NOT NULL), 0) AS qty_vendor,"
        "   count(l.sku_id) AS skus_listed"
        " FROM sku s JOIN item i USING (item_id) LEFT JOIN listed l USING (sku_id)"
        " GROUP BY 1 ORDER BY 1"
    ).fetchall()
    by_source = {
        str(r[0]): {
            "skus": int(r[1]),
            "skus_vendor": int(r[2]),
            "qty": int(r[3]),
            "qty_vendor": int(r[4]),
            "skus_listed": int(r[5]),
        }
        for r in rows
    }
    named = [v for k, v in by_source.items() if k in ("blizzard", "wowhead")]
    tot_skus = sum(v["skus"] for v in by_source.values())
    tot_qty = sum(v["qty"] for v in by_source.values())
    items = conn.execute(
        "SELECT count(*), count(*) FILTER (WHERE status = 'ok'),"
        " count(*) FILTER (WHERE icon_status = 'ok'),"
        " count(*) FILTER (WHERE icon_status = 'missing') FROM item"
    ).fetchone()
    assert items is not None
    suffix = conn.execute(
        "SELECT count(*) FILTER (WHERE bonus_key <> ''),"
        " count(*) FILTER (WHERE bonus_key <> '' AND suffix_name IS NOT NULL),"
        " count(DISTINCT bonus_key) FILTER (WHERE bonus_key <> '') FROM sku"
    ).fetchone()
    assert suffix is not None
    named_keys = conn.execute(
        "SELECT count(*) FILTER (WHERE status = 'ok'), count(*) FILTER (WHERE status = 'none'),"
        " count(*) FILTER (WHERE status = 'failed') FROM bonus_suffix"
    ).fetchone()
    assert named_keys is not None
    return {
        "skus": tot_skus,
        "listed_qty": tot_qty,
        "share_skus_named": _share(sum(v["skus"] for v in named), tot_skus),
        "share_qty_named": _share(sum(v["qty"] for v in named), tot_qty),
        "share_skus_vendor_price": _share(sum(v["skus_vendor"] for v in named), tot_skus),
        "share_qty_vendor_price": _share(sum(v["qty_vendor"] for v in named), tot_qty),
        "by_source": by_source,
        "items": {
            "total": int(items[0]),
            "ok": int(items[1]),
            "icon_ok": int(items[2]),
            "icon_missing": int(items[3]),
        },
        "suffixes": {
            "skus_with_bonus": int(suffix[0]),
            "skus_named": int(suffix[1]),
            "bonus_keys": int(suffix[2]),
            "keys_named": int(named_keys[0]),
            "keys_without_suffix": int(named_keys[1]),
            "keys_failed": int(named_keys[2]),
        },
    }


def render(cov: dict[str, Any]) -> str:
    def pct(x: float | None) -> str:
        return "n/a" if x is None else f"{100 * x:.2f}%"

    lines = [
        f"skus {cov['skus']:,}, listed quantity {cov['listed_qty']:,}",
        f"named:        {pct(cov['share_skus_named'])} of skus,"
        f" {pct(cov['share_qty_named'])} of listed quantity",
        f"vendor price: {pct(cov['share_skus_vendor_price'])} of skus,"
        f" {pct(cov['share_qty_vendor_price'])} of listed quantity",
        "by source:      skus  (listed)   quantity   skus w/ vendor   qty w/ vendor",
    ]
    for src, v in cov["by_source"].items():
        lines.append(
            f"  {src:<10} {v['skus']:>8,} ({v['skus_listed']:>7,}) {v['qty']:>10,}"
            f" {v['skus_vendor']:>16,} {v['qty_vendor']:>15,}"
        )
    i, s = cov["items"], cov["suffixes"]
    lines.append(
        f"items {i['total']:,}: {i['ok']:,} with metadata; icons {i['icon_ok']:,} ok,"
        f" {i['icon_missing']:,} placeholder"
    )
    lines.append(
        f"suffixes: {s['skus_named']:,} of {s['skus_with_bonus']:,} bonus skus named;"
        f" bonus keys {s['bonus_keys']:,}: {s['keys_named']:,} named,"
        f" {s['keys_without_suffix']:,} without suffix, {s['keys_failed']:,} failed"
    )
    return "\n".join(lines)


def diagnostic_d3(conn: psycopg.Connection, *, record: bool = True) -> dict[str, Any]:
    """D3 (FACTS.md section 6): item ids listed in both the auctions and the commodities
    book of a house right now. Expected: none."""
    rows = conn.execute(
        "SELECT b.house_id, s.item_id FROM book_level b JOIN sku s USING (sku_id)"
        " GROUP BY b.house_id, s.item_id HAVING count(DISTINCT b.kind) > 1"
        " ORDER BY 1, 2"
    ).fetchall()
    per_house: dict[int, list[int]] = {}
    for house, item_id in rows:
        per_house.setdefault(int(house), []).append(int(item_id))
    checked = conn.execute(
        "SELECT b.house_id, count(DISTINCT s.item_id) FROM book_level b"
        " JOIN sku s USING (sku_id) GROUP BY 1 ORDER BY 1"
    ).fetchall()
    result = {
        "items_checked": {int(h): int(n) for h, n in checked},
        "in_both": {h: ids[:50] for h, ids in per_house.items()},
        "n_in_both": {h: len(ids) for h, ids in per_house.items()},
    }
    if record and checked:
        record_diagnostic(conn, "D3", result, ok=not rows)
    return result
