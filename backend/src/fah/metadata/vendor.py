"""Vendor-sold items (spec 01 section 6; P03 task 8).

`vendor_items.yaml` names items by exact English name. Each name must resolve to
exactly one item id; zero or several matches is a load error. Names resolve through
Blizzard's item search (it covers items that never reach the auction house), and each
resolved item's metadata is stored like any other. Price = `price` override, else
`vendor_list_price / purchase_quantity`, rounded half up.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg
import yaml

from fah.blizzard import BlizzardClient
from fah.metadata.parse import parse_blizzard_item

log = logging.getLogger(__name__)

DEFAULT_PATH = Path(__file__).with_name("vendor_items.yaml")
STATIC = "static-forever"
MAX_SEARCH_PAGES = 20


class VendorListError(ValueError):
    """The YAML is malformed or a name does not resolve to exactly one item."""


@dataclass(frozen=True)
class Entry:
    name: str
    price: int | None = None
    note: str | None = None


def parse_entries(text: str) -> list[Entry]:
    """Entries from the YAML text. Pure."""
    doc = yaml.safe_load(text)
    if not isinstance(doc, dict) or not isinstance(doc.get("items"), list):
        raise VendorListError("vendor list must be a mapping with an 'items' list")
    out: list[Entry] = []
    seen: set[str] = set()
    for i, e in enumerate(doc["items"]):
        if not isinstance(e, dict) or not isinstance(e.get("name"), str) or not e["name"]:
            raise VendorListError(f"entry {i}: needs a 'name'")
        unknown = set(e) - {"name", "price", "note"}
        if unknown:
            raise VendorListError(f"{e['name']}: unknown keys {sorted(unknown)}")
        price = e.get("price")
        if price is not None and (isinstance(price, bool) or not isinstance(price, int)
                                  or price < 1):  # fmt: skip
            raise VendorListError(f"{e['name']}: price must be a whole number of copper, 1 or more")
        if e["name"] in seen:
            raise VendorListError(f"{e['name']}: listed twice")
        seen.add(e["name"])
        note = e.get("note")
        out.append(Entry(e["name"], price, str(note) if note is not None else None))
    return out


def unit_price(list_price: int | None, quantity: int | None) -> int | None:
    """Copper per unit, rounded half up; None when the API gives no list price."""
    if list_price is None:
        return None
    q = quantity or 1
    return (2 * list_price + q) // (2 * q)


def resolve(
    entries: Iterable[Entry], search: Callable[[str], list[dict[str, Any]]]
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """`(name -> item document, errors)`. `search(name)` returns item documents whose
    English name may match; only exact matches count. Pure apart from `search`."""
    found: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for e in entries:
        hits = {d["id"]: d for d in search(e.name) if _english(d) == e.name}
        if len(hits) == 1:
            found[e.name] = next(iter(hits.values()))
        elif not hits:
            errors.append(f"{e.name}: no item has this exact name")
        else:
            errors.append(f"{e.name}: ambiguous, items {sorted(hits)}")
    return found, errors


def _english(doc: dict[str, Any]) -> str | None:
    name = doc.get("name")
    if isinstance(name, dict):
        return name.get("en_GB") or name.get("en_US")
    return name if isinstance(name, str) else None


def blizzard_search(bz: BlizzardClient) -> Callable[[str], list[dict[str, Any]]]:
    def search(name: str) -> list[dict[str, Any]]:
        docs: list[dict[str, Any]] = []
        page = 1
        while page <= MAX_SEARCH_PAGES:
            r = bz.get(
                "/data/wow/search/item",
                STATIC,
                params={
                    "name.en_US": name,
                    "orderby": "id",
                    "_pageSize": "100",
                    "_page": str(page),
                },
            )
            if r.status != 200:
                if page > 1:  # a part of the matches cannot show "exactly one item"
                    raise VendorListError(f"{name}: search page {page} answered HTTP {r.status}")
                break
            body = r.json()
            docs += [x["data"] for x in body.get("results", []) if "data" in x]
            if body.get("resultCountCapped") is True:
                # The API left matches out (fixture `search_item_class9.json`). Whether a
                # name search is ever capped is not measured, so this is not an error yet.
                log.warning("vendor search %r: result list capped by the API", name)
            if page >= int(body.get("pageCount") or 1):
                return docs
            page += 1
        if page > MAX_SEARCH_PAGES:
            raise VendorListError(f"{name}: more than {MAX_SEARCH_PAGES} search pages")
        return docs

    return search


def load(conn: psycopg.Connection, bz: BlizzardClient, path: Path = DEFAULT_PATH) -> dict[str, Any]:
    """Resolve the list, store the items' metadata, replace `vendor_item`. Raises
    `VendorListError` (and changes nothing) on any unresolved or ambiguous name."""
    from fah.metadata.job import store_item  # avoid an import cycle

    entries = parse_entries(path.read_text())
    found, errors = resolve(entries, blizzard_search(bz))
    if errors:
        raise VendorListError("; ".join(errors))
    rows: list[tuple[int, int, str | None]] = []
    for e in entries:
        doc = bz.get_json(f"/data/wow/item/{found[e.name]['id']}", STATIC)
        if doc is None:
            raise VendorListError(f"{e.name}: item {found[e.name]['id']} vanished")
        item = parse_blizzard_item(doc)
        price = (
            e.price
            if e.price is not None
            else unit_price(item["vendor_list_price"], item["purchase_quantity"])
        )
        if price is None:
            raise VendorListError(f"{e.name}: no list price in the API; add a price override")
        store_item(conn, item, doc)
        rows.append((item["item_id"], price, e.note))
    with conn.transaction():
        conn.execute("DELETE FROM vendor_item")
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO vendor_item (item_id, price, note) VALUES (%s, %s, %s)", rows
            )
    log.info("vendor list loaded: %d items", len(rows))
    return {
        "items": len(rows),
        "prices": {e.name: r[1] for e, r in zip(entries, rows, strict=True)},
    }
