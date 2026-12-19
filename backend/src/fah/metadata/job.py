"""The metadata job (spec 01 section 5; P03 tasks 1 to 6).

The queue is the `item` table (migration 0003): an item is due when it was never
fetched, when its `retry_at` has passed, or when its row is older than 30 days.
Due items are taken in order of how many auctions list them now (`book_level`): never
fetched items before refreshes and, in each of the two, items waiting for a retry last.

Each run does, within a call budget and a deadline:
1. items: Blizzard `item/{id}`; on 404 the Wowhead tooltip; both missing -> 'unknown',
   retried after 7 days. A transport or server failure retries after an hour. A row that
   came from Blizzard is never replaced by Wowhead's: on a 404 it is kept and asked
   again after 7 days.
2. suffix names: one Wowhead tooltip with `?bonus=` per bonus key not yet named.
3. tooltips: the Wowhead tooltip HTML of every named item that has none yet (P08).
4. icons: Blizzard media for Blizzard items, the Wowhead icon name otherwise; each icon
   file is downloaded once. An icon the host does not have is 'missing'; a failure that
   may pass (the media call, no answer, 429, a server error) leaves the icon to do, and
   the next run tries it again.

One bad document (not JSON, a wrong type, a value the table cannot hold) fails its own
item only: it is logged and marked for a later try, and the run goes on.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import psycopg
from psycopg.types.json import Jsonb

from fah.blizzard import BlizzardClient, BlizzardError
from fah.metadata import icons
from fah.metadata.parse import (
    MetadataParseError,
    parse_blizzard_item,
    parse_blizzard_media,
    parse_wowhead_tooltip,
    suffix_from_tooltip,
    wowhead_bonus_param,
)
from fah.metadata.wowhead import WowheadClient, WowheadError

log = logging.getLogger(__name__)

STATIC = "static-forever"
REFRESH_AFTER = timedelta(days=30)
UNKNOWN_RETRY = timedelta(days=7)
FAILURE_RETRY = timedelta(hours=1)
SUFFIX_RETRY = timedelta(days=7)
BATCH = 100
# Advisory lock class (its own: 4040 streams, 7310 ledger, 0x0C4AF7 crafting): one
# metadata run at a time, the worker's or a `fah items` command's (P15, finding A-28).
METADATA_LOCK = 5151
# Icon downloads that may fail in passing before the icon step ends for this run: an
# icon host that is down is not asked for every waiting icon at every run.
ICON_FAILURES_PER_RUN = 3

ITEM_COLUMNS = [
    "name",
    "name_i18n",
    "quality",
    "class_id",
    "subclass_id",
    "class_name",
    "subclass_name",
    "item_level",
    "required_level",
    "inventory_type",
    "vendor_sell",
    "vendor_list_price",
    "purchase_quantity",
    "max_stack",
    "is_stackable",
    "skill_profession_id",
    "skill_level",
    "source",
]


@dataclass
class Budget:
    """Calls left for this run and the time it must end by."""

    blizzard: int
    wowhead: int
    deadline: datetime | None = None
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))

    def out_of_time(self) -> bool:
        return self.deadline is not None and self.clock() >= self.deadline


@dataclass
class Counters:
    items_blizzard: int = 0
    items_wowhead: int = 0
    items_unknown: int = 0
    items_kept: int = 0
    items_failed: int = 0
    items_deferred: int = 0
    wowhead_failed: int = 0
    suffixes_named: int = 0
    suffixes_none: int = 0
    suffixes_failed: int = 0
    tooltips_ok: int = 0
    tooltips_none: int = 0
    tooltips_failed: int = 0
    icons_ok: int = 0
    icons_missing: int = 0
    blizzard_calls: int = 0
    wowhead_calls: int = 0

    def as_dict(self) -> dict[str, int]:
        return dict(self.__dict__)


# -- queue --------------------------------------------------------------------

_LISTED = """
    SELECT s.item_id, sum(b.n_auctions) AS n
    FROM book_level b JOIN sku s USING (sku_id) GROUP BY s.item_id
"""


def due_items(conn: psycopg.Connection, limit: int) -> list[int]:
    """Item ids due for a fetch, most listed first. An item that waits for a retry (it
    failed, or no Wowhead call was left) goes behind those not tried yet, so items that
    keep failing cannot use up the budget before the others."""
    rows = conn.execute(
        f"WITH listed AS ({_LISTED})"  # noqa: S608 (constant SQL)
        " SELECT i.item_id FROM item i LEFT JOIN listed l USING (item_id)"
        " WHERE (i.retry_at IS NULL AND (i.status = 'pending' OR i.fetched_at < now() - %s))"
        "    OR i.retry_at <= now()"
        " ORDER BY (i.status = 'pending') DESC, (i.retry_at IS NULL) DESC,"
        "   coalesce(l.n, 0) DESC, i.item_id"
        " LIMIT %s",
        (REFRESH_AFTER, limit),
    ).fetchall()
    return [int(r[0]) for r in rows]


def queue_size(conn: psycopg.Connection) -> int:
    row = conn.execute(
        "SELECT count(*) FROM item"
        " WHERE (retry_at IS NULL AND (status = 'pending' OR fetched_at < now() - %s))"
        "    OR retry_at <= now()",
        (REFRESH_AFTER,),
    ).fetchone()
    return int(row[0]) if row else 0


# -- storing --------------------------------------------------------------------


def store_item(conn: psycopg.Connection, row: dict[str, Any], raw: Any) -> None:
    """Write a parsed item. A Wowhead row also sets the icon name; a changed icon is
    downloaded again."""
    values = [Jsonb(row[c]) if c == "name_i18n" and row[c] is not None else row[c]
              for c in ITEM_COLUMNS]  # fmt: skip
    sets = ", ".join(f"{c} = %s" for c in ITEM_COLUMNS)
    icon_sql = ""
    params: list[Any] = [*values]
    if row.get("icon"):
        icon_sql = (
            ", icon_status = CASE WHEN item.icon IS DISTINCT FROM %s THEN NULL"
            " ELSE item.icon_status END, icon = %s"
        )
        params += [row["icon"], row["icon"]]
    elif row["source"] == "wowhead":
        icon_sql = ", icon = NULL, icon_status = 'missing'"
    conn.execute("INSERT INTO item (item_id) VALUES (%s) ON CONFLICT DO NOTHING", (row["item_id"],))
    conn.execute(
        f"UPDATE item SET {sets}{icon_sql}, status = 'ok', fetched_at = now(),"  # noqa: S608
        " retry_at = NULL, raw = %s WHERE item_id = %s",
        (*params, Jsonb(raw), row["item_id"]),
    )
    if row["source"] == "wowhead" and isinstance(raw, dict):
        html = raw.get("tooltip")
        conn.execute(
            "UPDATE item SET tooltip = %s, tooltip_status = %s, tooltip_at = now()"
            " WHERE item_id = %s",
            (html if isinstance(html, str) else None, "ok" if html else "none", row["item_id"]),
        )


def blizzard_rows(conn: psycopg.Connection, ids: list[int]) -> set[int]:
    """Those of `ids` whose stored row came from Blizzard."""
    rows = conn.execute(
        "SELECT item_id FROM item WHERE item_id = ANY(%s) AND status = 'ok'"
        " AND source = 'blizzard'",
        (ids,),
    ).fetchall()
    return {int(r[0]) for r in rows}


def mark(conn: psycopg.Connection, item_id: int, *, unknown: bool, retry: timedelta) -> None:
    """Both sources missing (`unknown`) or a failure: retry later; keep any old data."""
    if unknown:
        conn.execute(
            "UPDATE item SET status = CASE WHEN status = 'ok' THEN 'ok' ELSE 'unknown' END,"
            " retry_at = now() + %s, fetched_at = coalesce(fetched_at, now())"
            " WHERE item_id = %s",
            (retry, item_id),
        )
    else:
        conn.execute("UPDATE item SET retry_at = now() + %s WHERE item_id = %s", (retry, item_id))


def _warn(what: str, key: object, exc: Exception) -> None:
    """One bad document must not end the run: log it and go on with the next."""
    log.warning("%s %s: %s: %s", what, key, type(exc).__name__, str(exc)[:200])


# -- step 1: items ------------------------------------------------------------------


def fetch_item(
    bz: BlizzardClient,
    wh: WowheadClient,
    item_id: int,
    c: Counters,
    *,
    wowhead_allowed: bool = True,
    blizzard_row: bool = False,
) -> tuple[str, dict[str, Any] | None, Any]:
    """`(outcome, row, raw)` where outcome is 'blizzard', 'wowhead', 'unknown', 'failed',
    'deferred' (Blizzard does not know it and no Wowhead call is left) or 'kept'
    (`blizzard_row`: the stored row came from Blizzard, which has no usable document
    now; Wowhead is not asked). Network only."""
    try:
        c.blizzard_calls += 1
        r = bz.get(f"/data/wow/item/{item_id}", STATIC)
    except BlizzardError as exc:
        log.warning("item %d: %s", item_id, exc)
        return "failed", None, None
    if r.status == 200:
        raw = r.json()
        try:
            return "blizzard", parse_blizzard_item(raw), raw
        except MetadataParseError as exc:
            log.warning("item %d: Blizzard document not parsed: %s", item_id, exc)
    if blizzard_row:
        # Wowhead has no class, level, skill or list price: its row would wipe them.
        log.info("item %d: no Blizzard document now (HTTP %d); row kept", item_id, r.status)
        return "kept", None, None
    if not wowhead_allowed:
        return "deferred", None, None
    try:
        c.wowhead_calls += 1
        doc = wh.tooltip(item_id)
    except WowheadError as exc:
        log.warning("item %d: %s", item_id, exc)
        c.wowhead_failed += 1
        return "failed", None, None
    if doc is None:
        return "unknown", None, None
    try:
        return "wowhead", parse_wowhead_tooltip(item_id, doc), doc
    except MetadataParseError as exc:
        log.warning("item %d: Wowhead tooltip not parsed: %s", item_id, exc)
        return "unknown", None, None


def run_items(
    conn: psycopg.Connection,
    bz: BlizzardClient,
    wh: WowheadClient,
    budget: Budget,
    c: Counters,
    should_stop: Callable[[], bool],
) -> None:
    while True:
        ids = due_items(conn, BATCH)
        if not ids:
            return
        from_blizzard = blizzard_rows(conn, ids)
        for item_id in ids:
            if budget.blizzard <= 0 or should_stop() or budget.out_of_time():
                return
            b0, w0 = c.blizzard_calls, c.wowhead_calls
            try:
                outcome, row, raw = fetch_item(
                    bz,
                    wh,
                    item_id,
                    c,
                    wowhead_allowed=budget.wowhead > 0 and not wh.paused(),
                    blizzard_row=item_id in from_blizzard,
                )
                if row is not None:
                    store_item(conn, row, raw)
            except Exception as exc:
                _warn("item", item_id, exc)
                outcome, row = "failed", None
            finally:
                budget.blizzard -= c.blizzard_calls - b0
                budget.wowhead -= c.wowhead_calls - w0
            if row is not None:
                if outcome == "blizzard":
                    c.items_blizzard += 1
                else:
                    c.items_wowhead += 1
            elif outcome == "unknown":
                mark(conn, item_id, unknown=True, retry=UNKNOWN_RETRY)
                c.items_unknown += 1
            elif outcome == "kept":  # the status stays 'ok', the old data stays
                mark(conn, item_id, unknown=True, retry=UNKNOWN_RETRY)
                c.items_kept += 1
            elif outcome == "deferred":  # Wowhead calls used up: next hour
                mark(conn, item_id, unknown=False, retry=FAILURE_RETRY)
                c.items_deferred += 1
            else:
                mark(conn, item_id, unknown=False, retry=FAILURE_RETRY)
                c.items_failed += 1


# -- step 2: suffix names ------------------------------------------------------------


def due_bonus_keys(conn: psycopg.Connection, limit: int) -> list[tuple[str, int]]:
    """`(bonus_key, sample item id)` without a suffix name yet, most listed first; then
    keys without a stored tooltip (named before migration 0008, or its fetch failed),
    a week after the last try. The sample is the smallest item id with the key; a key
    that failed is tried with the next item (a 404 may be the item's, not the bonus's)."""
    rows = conn.execute(
        "WITH listed AS ("
        "  SELECT s.bonus_key, sum(b.n_auctions) AS n FROM book_level b"
        "  JOIN sku s USING (sku_id) WHERE s.bonus_key <> '' GROUP BY s.bonus_key),"
        " todo AS ("
        "  SELECT s.bonus_key, coalesce("
        "    min(s.item_id) FILTER (WHERE bs.status = 'failed' AND s.item_id > bs.sample_item_id),"
        "    min(s.item_id)) AS item_id FROM sku s"
        "  JOIN item i USING (item_id)"
        "  LEFT JOIN bonus_suffix bs USING (bonus_key)"
        "  WHERE s.bonus_key <> '' AND i.status = 'ok'"
        "    AND (bs.bonus_key IS NULL"
        "         OR (bs.status = 'failed' AND bs.fetched_at < now() - %s)"
        "         OR (bs.tooltip IS NULL AND bs.status <> 'failed' AND bs.source <> 'manual'"
        "             AND (bs.tooltip_at IS NULL OR bs.tooltip_at < now() - %s)))"
        "  GROUP BY s.bonus_key)"
        " SELECT t.bonus_key, t.item_id FROM todo t LEFT JOIN listed l USING (bonus_key)"
        " LEFT JOIN bonus_suffix b2 USING (bonus_key)"
        " ORDER BY (b2.bonus_key IS NULL) DESC, coalesce(l.n, 0) DESC, t.bonus_key LIMIT %s",
        (SUFFIX_RETRY, SUFFIX_RETRY, limit),
    ).fetchall()
    return [(str(r[0]), int(r[1])) for r in rows]


def apply_suffixes(conn: psycopg.Connection) -> int:
    """Copy named suffixes onto skus. Returns the rows changed."""
    cur = conn.execute(
        "UPDATE sku s SET suffix_name = b.suffix_name FROM bonus_suffix b"
        " WHERE s.bonus_key = b.bonus_key AND b.status = 'ok'"
        "   AND s.suffix_name IS DISTINCT FROM b.suffix_name"
    )
    return cur.rowcount


def run_suffixes(
    conn: psycopg.Connection,
    wh: WowheadClient,
    budget: Budget,
    c: Counters,
    should_stop: Callable[[], bool],
) -> None:
    while True:
        todo = due_bonus_keys(conn, BATCH)
        if not todo:
            break
        for bonus_key, item_id in todo:
            if budget.wowhead <= 0 or wh.paused() or should_stop() or budget.out_of_time():
                apply_suffixes(conn)
                return
            budget.wowhead -= 1
            c.wowhead_calls += 1
            try:
                doc = wh.tooltip(item_id, bonus=wowhead_bonus_param(bonus_key))
            except WowheadError as exc:
                log.warning("bonus %s: %s", bonus_key, exc)
                doc, status, name = None, "failed", None
                c.wowhead_failed += 1
            else:
                # A 404 says nothing about the bonus: try again later (maybe another item).
                name = suffix_from_tooltip(str(doc.get("name") or ""), doc) if doc else None
                status = "ok" if name else "none" if doc else "failed"
            html = doc.get("tooltip") if doc else None
            # A re-fetch (for the tooltip) keeps what was found earlier when it fails, and
            # when it shows no suffix where a name is stored (its tooltip is then not the
            # suffixed one). A key that had failed takes the new try, sample item included.
            keep = (
                "bonus_suffix.status <> 'failed' AND (EXCLUDED.status = 'failed'"
                " OR (EXCLUDED.status = 'none' AND bonus_suffix.status = 'ok'))"
            )
            sql = (
                "INSERT INTO bonus_suffix (bonus_key, suffix_name, status, source,"  # noqa: S608
                " sample_item_id, fetched_at, tooltip, tooltip_at)"
                " VALUES (%s, %s, %s, 'wowhead', %s, now(), %s, now())"
                " ON CONFLICT (bonus_key) DO UPDATE SET"
                f" suffix_name = CASE WHEN {keep}"
                "   THEN bonus_suffix.suffix_name ELSE EXCLUDED.suffix_name END,"
                f" status = CASE WHEN {keep}"
                "   THEN bonus_suffix.status ELSE EXCLUDED.status END,"
                f" sample_item_id = CASE WHEN {keep}"
                "   THEN bonus_suffix.sample_item_id ELSE EXCLUDED.sample_item_id END,"
                " fetched_at = now(),"
                f" tooltip = CASE WHEN {keep} THEN bonus_suffix.tooltip"
                "   ELSE coalesce(EXCLUDED.tooltip, bonus_suffix.tooltip) END,"
                # the time of the last try: a key without a tooltip is due a week after it
                " tooltip_at = now()"
                " WHERE bonus_suffix.source <> 'manual'"
            )
            params = (bonus_key, name, status, item_id, html if isinstance(html, str) else None)
            try:
                conn.execute(sql, params)
            except Exception as exc:  # e.g. a NUL in the HTML: a failed try
                _warn("bonus", bonus_key, exc)
                status = "failed"
                conn.execute(sql, (bonus_key, None, status, item_id, None))
            if status == "ok":
                c.suffixes_named += 1
            elif status == "none":
                c.suffixes_none += 1
            else:
                c.suffixes_failed += 1
    apply_suffixes(conn)


# -- step 3: tooltips of Blizzard-sourced items -------------------------------------

TOOLTIP_RETRY = timedelta(days=1)


def due_tooltips(conn: psycopg.Connection, limit: int) -> list[int]:
    """Named items without a stored tooltip, most listed first. Wowhead-sourced items
    got theirs with the item; a failure is retried after a day."""
    rows = conn.execute(
        f"WITH listed AS ({_LISTED})"  # noqa: S608 - fixed query text
        " SELECT i.item_id FROM item i LEFT JOIN listed l USING (item_id)"
        " WHERE i.status = 'ok'"
        "   AND (i.tooltip_status IS NULL"
        "        OR (i.tooltip_status = 'failed' AND i.tooltip_at < now() - %s))"
        " ORDER BY coalesce(l.n, 0) DESC, i.item_id LIMIT %s",
        (TOOLTIP_RETRY, limit),
    ).fetchall()
    return [int(r[0]) for r in rows]


def run_tooltips(
    conn: psycopg.Connection,
    wh: WowheadClient,
    budget: Budget,
    c: Counters,
    should_stop: Callable[[], bool],
) -> None:
    while True:
        todo = due_tooltips(conn, BATCH)
        if not todo:
            return
        for item_id in todo:
            if budget.wowhead <= 0 or wh.paused() or should_stop() or budget.out_of_time():
                return
            budget.wowhead -= 1
            c.wowhead_calls += 1
            try:
                doc = wh.tooltip(item_id)
            except WowheadError as exc:
                log.warning("tooltip %s: %s", item_id, exc)
                c.wowhead_failed += 1
                html, status = None, "failed"
            else:
                raw = doc.get("tooltip") if doc else None
                html = raw if isinstance(raw, str) and raw else None
                status = "ok" if html else "none"
            sql = (
                "UPDATE item SET tooltip = coalesce(%s, tooltip), tooltip_status = %s,"
                " tooltip_at = now() WHERE item_id = %s"
            )
            try:
                conn.execute(sql, (html, status, item_id))
            except Exception as exc:  # e.g. a NUL in the HTML: a failed try
                _warn("tooltip", item_id, exc)
                status = "failed"
                conn.execute(sql, (None, status, item_id))
            if status == "ok":
                c.tooltips_ok += 1
            elif status == "none":
                c.tooltips_none += 1
            else:
                c.tooltips_failed += 1


# -- step 4: icons --------------------------------------------------------------------


def run_icons(
    conn: psycopg.Connection,
    bz: BlizzardClient,
    http: httpx.Client,
    icons_dir: Path,
    budget: Budget,
    c: Counters,
    should_stop: Callable[[], bool],
) -> None:
    icons.ensure_placeholder(http, icons_dir)
    later: list[int] = []  # tried in this run without a result: due again next run
    failures = 0
    while True:
        rows = conn.execute(
            f"WITH listed AS ({_LISTED})"  # noqa: S608 (constant SQL)
            " SELECT i.item_id, i.source, i.icon FROM item i LEFT JOIN listed l USING (item_id)"
            " WHERE i.status = 'ok' AND i.icon_status IS NULL AND NOT (i.item_id = ANY(%s))"
            " ORDER BY coalesce(l.n, 0) DESC, i.item_id LIMIT %s",
            (later, BATCH),
        ).fetchall()
        if not rows:
            return
        for item_id, source, icon in rows:
            if should_stop() or budget.out_of_time():
                return
            url = None
            try:
                if source == "blizzard" and icon is None:
                    if budget.blizzard <= 0:
                        return
                    budget.blizzard -= 1
                    c.blizzard_calls += 1
                    r = bz.get(f"/data/wow/media/item/{item_id}", STATIC)
                    found = parse_blizzard_media(r.json()) if r.status == 200 else None
                    if found:
                        icon, url = found
                state = icons.fetch(http, icons_dir, icon, url) if icon else "missing"
            except Exception as exc:  # the media call too: the icons behind it go on
                _warn("icon of item", item_id, exc)
                later.append(item_id)
                continue
            if state == "failed":
                later.append(item_id)
                failures += 1
                if failures >= ICON_FAILURES_PER_RUN:
                    return
                continue
            conn.execute(
                "UPDATE item SET icon = %s, icon_status = %s WHERE item_id = %s",
                (icon, state, item_id),
            )
            if state == "ok":
                c.icons_ok += 1
            else:
                c.icons_missing += 1


# -- the job --------------------------------------------------------------------------


@contextmanager
def lock(
    conn: psycopg.Connection, *, wait: bool, waiting: Callable[[], None] = lambda: None
) -> Iterator[bool]:
    """Hold the metadata lock for the block; yields whether it is held. Two runs at
    once would fetch the same items twice and write the same rows. With `wait` the
    lock is waited for (`waiting()` is called first when it is taken); without, the
    block gets False and must do nothing. A session lock: it ends with the connection."""
    key = (METADATA_LOCK, 0)
    held = bool(conn.execute("SELECT pg_try_advisory_lock(%s, %s)", key).fetchone()[0])  # type: ignore[index]
    if not held and wait:
        waiting()
        conn.execute("SELECT pg_advisory_lock(%s, %s)", key)
        held = True
    try:
        yield held
    finally:
        if held:
            with suppress(psycopg.Error):  # a lost connection has released it already
                conn.execute("SELECT pg_advisory_unlock(%s, %s)", key)


def run(
    conn: psycopg.Connection,
    bz: BlizzardClient,
    wh: WowheadClient,
    http: httpx.Client,
    icons_dir: Path,
    budget: Budget,
    should_stop: Callable[[], bool] = lambda: False,
) -> dict[str, Any]:
    """One metadata run. `conn` in autocommit mode. Returns the counters."""
    c = Counters()
    run_items(conn, bz, wh, budget, c, should_stop)
    run_suffixes(conn, wh, budget, c, should_stop)
    run_tooltips(conn, wh, budget, c, should_stop)
    run_icons(conn, bz, http, icons_dir, budget, c, should_stop)
    detail: dict[str, Any] = c.as_dict()
    detail["queue_left"] = queue_size(conn)
    return detail
