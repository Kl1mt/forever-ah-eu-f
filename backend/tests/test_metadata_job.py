"""Metadata queue, fetch order, suffixes, icons, vendor list, caps (P03)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import orjson
import psycopg
import pytest

from fah.blizzard import BlizzardClient
from fah.config import Secret
from fah.db.migrate import migrate
from fah.metadata import job as metadata
from fah.metadata import vendor
from fah.metadata.coverage import coverage, diagnostic_d3
from fah.metadata.wowhead import WowheadClient, WowheadError
from fah.worker import HourlyCaps

FIX = Path(__file__).parent / "fixtures"
JPEG = b"\xff\xd8\xff\xe0fake-jpeg"


def fixture(name: str) -> Any:
    return orjson.loads((FIX / name).read_bytes())


class Net:
    """Routes requests for the Blizzard API, Wowhead and the icon hosts."""

    def __init__(self) -> None:
        self.blizzard: dict[str, Any] = {}  # path -> document (missing: 404)
        self.wowhead: dict[str, Any] = {}  # "id" or "id?bonus=x" -> document
        self.wowhead_status: int | None = None
        self.calls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        self.calls.append(f"{url.host}{url.path}")
        if url.host == "oauth.battle.net":
            return httpx.Response(200, json={"access_token": "t", "expires_in": 86399})
        if url.host == "eu.api.blizzard.com":
            doc = self.blizzard.get(url.path)
            return httpx.Response(404) if doc is None else httpx.Response(200, json=doc)
        if url.host == "nether.wowhead.com":
            if self.wowhead_status:
                return httpx.Response(self.wowhead_status)
            key = url.path.rsplit("/", 1)[-1]
            if "bonus" in url.params:
                key += f"?bonus={url.params['bonus']}"
            doc = self.wowhead.get(key)
            return (
                httpx.Response(404, json={"error": "Entity not found"})
                if doc is None
                else httpx.Response(200, json=doc)
            )
        return httpx.Response(200, content=JPEG)  # icon hosts


@pytest.fixture
def net() -> Net:
    n = Net()
    n.blizzard["/data/wow/item/3041"] = fixture("item_3041.json")
    n.blizzard["/data/wow/item/3010"] = fixture("item_3010.json")
    n.blizzard["/data/wow/media/item/3041"] = fixture("media_item_3041.json")
    n.wowhead["2589"] = fixture("wowhead_2589.json")
    n.wowhead["14176?bonus=12742"] = fixture("wowhead_14176_bonus_12742.json")
    return n


@pytest.fixture
def clients(net: Net) -> tuple[BlizzardClient, WowheadClient, httpx.Client]:
    transport = httpx.MockTransport(net.handler)
    bz = BlizzardClient(
        "id", Secret("secret"), "eu", transport=transport, sleep=lambda s: None, max_rps=1e9
    )
    wh = WowheadClient(httpx.Client(transport=transport), sleep=lambda s: None)
    return bz, wh, httpx.Client(transport=transport)


@pytest.fixture
def mdb(db: psycopg.Connection) -> psycopg.Connection:
    migrate(db)
    return db


def seed(
    conn: psycopg.Connection, items: dict[int, int], bonus: dict[int, str] | None = None
) -> None:
    """Items with `n` listed auctions each (house 111 book), plus bonus skus."""
    for item_id, n in items.items():
        conn.execute("INSERT INTO item (item_id) VALUES (%s)", (item_id,))
        keys = [""] + ([bonus[item_id]] if bonus and item_id in bonus else [])
        for k in keys:
            sku = conn.execute(
                "INSERT INTO sku (item_id, bonus_key) VALUES (%s, %s) RETURNING sku_id",
                (item_id, k),
            ).fetchone()[0]  # type: ignore[index]
            if n:
                conn.execute(
                    "INSERT INTO book_level VALUES (111, 'auctions', %s, 100, %s, %s)",
                    (sku, n, n),
                )


def run(
    conn: psycopg.Connection,
    clients: tuple[BlizzardClient, WowheadClient, httpx.Client],
    tmp_path: Path,
    budget: metadata.Budget | None = None,
    should_stop: Callable[[], bool] = lambda: False,
) -> dict[str, Any]:
    bz, wh, http = clients
    return metadata.run(
        conn, bz, wh, http, tmp_path / "icons",
        budget or metadata.Budget(blizzard=1000, wowhead=1000), should_stop,
    )  # fmt: skip


def item(conn: psycopg.Connection, item_id: int) -> dict[str, Any]:
    cur = conn.execute("SELECT * FROM item WHERE item_id = %s", (item_id,))
    names = [d.name for d in cur.description or []]
    return dict(zip(names, cur.fetchone() or [], strict=True))


@pytest.mark.db
def test_queue_order_most_listed_first(mdb: psycopg.Connection) -> None:
    seed(mdb, {1: 0, 2: 50, 3: 5})
    assert metadata.due_items(mdb, 10) == [2, 3, 1]
    mdb.execute("UPDATE item SET status = 'ok', fetched_at = now() WHERE item_id = 2")
    mdb.execute("UPDATE item SET retry_at = now() + interval '1 hour' WHERE item_id = 3")
    assert metadata.due_items(mdb, 10) == [1]
    mdb.execute("UPDATE item SET fetched_at = now() - interval '31 days' WHERE item_id = 2")
    assert metadata.due_items(mdb, 10) == [1, 2]
    assert metadata.queue_size(mdb) == 2


@pytest.mark.db
def test_blizzard_then_wowhead_then_unknown(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    seed(mdb, {3041: 10, 2589: 5, 7537: 1})
    detail = run(mdb, clients, tmp_path)
    assert (detail["items_blizzard"], detail["items_wowhead"], detail["items_unknown"]) == (1, 1, 1)

    gun = item(mdb, 3041)
    assert (gun["name"], gun["vendor_sell"], gun["source"], gun["status"]) == (
        '"Mage-Eye" Blunderbuss',
        3769,
        "blizzard",
        "ok",
    )
    assert gun["raw"]["id"] == 3041
    assert gun["icon_status"] == "ok" and gun["icon"].isdigit()
    assert (tmp_path / "icons" / f"{gun['icon']}.jpg").read_bytes() == JPEG

    linen = item(mdb, 2589)
    assert (linen["name"], linen["vendor_sell"], linen["max_stack"], linen["source"]) == (
        "Linen Cloth",
        13,
        20,
        "wowhead",
    )
    assert linen["class_id"] is None
    assert linen["icon"] == "inv_fabric_linen_01" and linen["icon_status"] == "ok"

    missing = item(mdb, 7537)
    assert missing["status"] == "unknown" and missing["name"] is None
    assert missing["retry_at"] > datetime.now(UTC) + timedelta(days=6)
    assert (tmp_path / "icons" / "placeholder.jpg").exists()
    assert metadata.queue_size(mdb) == 0


@pytest.mark.db
def test_wowhead_failure_retries_in_an_hour(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    seed(mdb, {2589: 1})
    net.wowhead_status = 503
    detail = run(mdb, clients, tmp_path)
    assert detail["items_failed"] == 1 and detail["wowhead_failed"] == 1
    row = item(mdb, 2589)
    assert row["status"] == "pending"
    assert datetime.now(UTC) + timedelta(minutes=50) < row["retry_at"]
    assert row["retry_at"] < datetime.now(UTC) + timedelta(minutes=70)


@pytest.mark.db
def test_budget_and_stop_are_respected(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    seed(mdb, {3041: 10, 3010: 5})
    detail = run(mdb, clients, tmp_path, metadata.Budget(blizzard=1, wowhead=10))
    assert detail["blizzard_calls"] == 1 and detail["items_blizzard"] == 1
    assert item(mdb, 3010)["status"] == "pending"
    detail = run(mdb, clients, tmp_path, should_stop=lambda: True)
    assert detail["blizzard_calls"] == 0
    past = metadata.Budget(blizzard=10, wowhead=10, deadline=datetime.now(UTC) - timedelta(1))
    assert run(mdb, clients, tmp_path, past)["blizzard_calls"] == 0


@pytest.mark.db
def test_blizzard_items_continue_when_wowhead_budget_is_spent(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    seed(mdb, {2589: 10, 3041: 5})  # 2589 needs Wowhead, 3041 does not
    detail = run(mdb, clients, tmp_path, metadata.Budget(blizzard=10, wowhead=0))
    assert (detail["items_deferred"], detail["items_blizzard"]) == (1, 1)
    assert detail["wowhead_calls"] == 0
    linen = item(mdb, 2589)
    assert linen["status"] == "pending" and linen["retry_at"] > datetime.now(UTC)


@pytest.mark.db
def test_suffix_names_by_bonus_key(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    seed(mdb, {14176: 3, 6560: 2}, bonus={14176: "12742", 6560: "12742"})
    net.blizzard["/data/wow/item/14176"] = {**fixture("item_3010.json"), "id": 14176}
    net.blizzard["/data/wow/item/6560"] = {**fixture("item_3010.json"), "id": 6560}
    net.wowhead["6560?bonus=12742"] = fixture("wowhead_14176_bonus_12742.json")
    detail = run(mdb, clients, tmp_path)
    assert detail["suffixes_named"] == 1  # one tooltip names both skus
    names = mdb.execute(
        "SELECT item_id, suffix_name FROM sku WHERE bonus_key <> '' ORDER BY item_id"
    ).fetchall()
    assert names == [(6560, "of Frost Protection"), (14176, "of Frost Protection")]
    cov = coverage(mdb)
    assert cov["suffixes"]["skus_named"] == 2
    assert cov["share_qty_named"] == 1.0


@pytest.mark.db
def test_d3_finds_items_in_both_streams(mdb: psycopg.Connection) -> None:
    seed(mdb, {1: 1, 2: 1})
    mdb.execute("INSERT INTO book_level VALUES (111, 'commodities', 1, 200, 5, 1)")
    result = diagnostic_d3(mdb)
    assert result["n_in_both"] == {111: 1} and result["in_both"] == {111: [1]}
    assert mdb.execute("SELECT ok FROM diagnostic WHERE name = 'D3'").fetchone() == (False,)


# -- vendor list ------------------------------------------------------------------


def test_vendor_yaml_parses() -> None:
    entries = vendor.parse_entries(vendor.DEFAULT_PATH.read_text())
    assert len(entries) >= 25
    assert entries[0].name == "Empty Vial"


@pytest.mark.parametrize(
    "text",
    [
        "items: {}",
        "items:\n  - price: 3",
        "items:\n  - name: A\n  - name: A",
        "items:\n  - name: A\n    price: 1.5",
        "items:\n  - name: A\n    cost: 1",
    ],
)
def test_vendor_yaml_errors(text: str) -> None:
    with pytest.raises(vendor.VendorListError):
        vendor.parse_entries(text)


def test_unit_price_rounds_half_up() -> None:
    assert vendor.unit_price(20, 5) == 4
    assert vendor.unit_price(125, 5) == 25
    assert vendor.unit_price(10, 4) == 3  # 2.5 -> 3
    assert vendor.unit_price(9, 4) == 2  # 2.25 -> 2
    assert vendor.unit_price(38, None) == 38
    assert vendor.unit_price(None, 1) is None


def test_vendor_resolve_exact_names_only() -> None:
    docs = {
        "Empty Vial": [{"id": 3371, "name": {"en_US": "Empty Vial"}},
                       {"id": 5223, "name": {"en_US": "Empty Mana Gem"}}],
        "Salt": [{"id": 4289, "name": {"en_US": "Salt"}}, {"id": 9999, "name": "Salt"}],
        "Nothing": [{"id": 1, "name": {"en_US": "Nothing Here"}}],
    }  # fmt: skip
    entries = [vendor.Entry("Empty Vial"), vendor.Entry("Salt"), vendor.Entry("Nothing")]
    found, errors = vendor.resolve(entries, lambda n: docs[n])
    assert found["Empty Vial"]["id"] == 3371
    assert errors == [
        "Salt: ambiguous, items [4289, 9999]",
        "Nothing: no item has this exact name",
    ]


@pytest.mark.db
def test_vendor_load(mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path) -> None:
    vial = {**fixture("item_3010.json"), "id": 3371, "name": {"en_US": "Empty Vial"},
            "purchase_price": 20, "purchase_quantity": 5, "sell_price": 1}  # fmt: skip
    net.blizzard["/data/wow/item/3371"] = vial
    net.blizzard["/data/wow/search/item"] = {"pageCount": 1, "results": [{"data": vial}]}
    path = tmp_path / "v.yaml"
    path.write_text("items:\n  - name: Empty Vial\n  - name: Empty Vial2\n    price: 7\n")
    with pytest.raises(vendor.VendorListError, match="Empty Vial2: no item"):
        vendor.load(mdb, clients[0], path)
    assert mdb.execute("SELECT count(*) FROM vendor_item").fetchone() == (0,)
    path.write_text("items:\n  - name: Empty Vial\n    note: per vial\n")
    assert vendor.load(mdb, clients[0], path)["prices"] == {"Empty Vial": 4}
    assert mdb.execute("SELECT * FROM vendor_item").fetchall() == [(3371, 4, "per vial")]
    assert item(mdb, 3371)["name"] == "Empty Vial"


# -- clients and caps ---------------------------------------------------------------


def test_wowhead_client_paces_and_retries() -> None:
    sleeps: list[float] = []
    t = [0.0]
    statuses = [503, 503, 503]

    def handler(request: httpx.Request) -> httpx.Response:
        assert "Mozilla" in request.headers["User-Agent"]
        return httpx.Response(statuses.pop(0) if statuses else 200, json={"name": "x"})

    wh = WowheadClient(
        httpx.Client(transport=httpx.MockTransport(handler)),
        clock=lambda: t[0],
        sleep=sleeps.append,
    )
    with pytest.raises(WowheadError, match="HTTP 503"):
        wh.tooltip(1)
    assert wh.calls == 3  # one try and two retries
    assert wh.tooltip(2) == {"name": "x"}
    assert sleeps.count(1.0) >= 3  # one second between requests (the clock stands still)


def test_hourly_caps_reset_each_hour() -> None:
    caps = HourlyCaps(blizzard=10, wowhead=4)
    t0 = datetime(2026, 12, 15, 10, 5, tzinfo=UTC)
    b = caps.budget(t0, t0 + timedelta(minutes=2))
    assert (b.blizzard, b.wowhead) == (10, 4)
    caps.spend({"blizzard_calls": 7, "wowhead_calls": 4})
    b = caps.budget(t0 + timedelta(minutes=30), t0)
    assert (b.blizzard, b.wowhead) == (3, 0)
    b = caps.budget(t0 + timedelta(hours=1), t0)
    assert (b.blizzard, b.wowhead) == (10, 4)


@pytest.mark.db
def test_an_unknown_item_is_tried_again_after_7_days(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    """Spec 01 section 5, step 3: "Both answer 404 ...: store `status='unknown'`, retry
    after 7 days." (P15, area K: the test asked for more than 6 days; the suite passed
    with 14.)"""
    seed(mdb, {7537: 1})
    before = datetime.now(UTC)
    run(mdb, clients, tmp_path)
    row = item(mdb, 7537)
    assert row["status"] == "unknown"
    assert before + timedelta(days=7) <= row["retry_at"] <= datetime.now(UTC) + timedelta(days=7)


def test_the_hourly_caps_are_2000_and_600() -> None:
    """Spec 01 section 5: "at most 2,000 Blizzard and 600 Wowhead calls per clock
    hour". (P15, area K: the test of the caps sets its own; the suite passed with 3,000
    and 900.)"""
    t0 = datetime(2026, 12, 15, 10, 5, tzinfo=UTC)
    b = HourlyCaps().budget(t0, t0)
    assert (b.blizzard, b.wowhead) == (2000, 600)


@pytest.mark.db
def test_an_item_is_due_again_when_older_than_30_days(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    """Spec 01 section 5: an item "whose row is older than 30 days, is queued". (P15,
    area K: tested with 31 days only; the suite passed with 29.)"""
    seed(mdb, {3041: 10})
    run(mdb, clients, tmp_path)
    assert (metadata.queue_size(mdb), metadata.due_items(mdb, 10)) == (0, [])
    mdb.execute("UPDATE item SET fetched_at = now() - interval '29 days 23 hours'")
    assert (metadata.queue_size(mdb), metadata.due_items(mdb, 10)) == (0, [])
    mdb.execute("UPDATE item SET fetched_at = now() - interval '30 days 1 hour'")
    assert (metadata.queue_size(mdb), metadata.due_items(mdb, 10)) == (1, [3041])
