"""Regression tests for the item metadata defects of the P15 review
(docs/plan/review-P15.md, section A.2)."""

# ruff: noqa: F811 - the metadata fixtures are imported, then named as test arguments

from __future__ import annotations

import re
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
from fah.metadata import icons, vendor
from fah.metadata import job as metadata
from fah.metadata.parse import parse_wowhead_tooltip, wowhead_sell_price
from fah.metadata.tooltip import sanitize
from fah.metadata.wowhead import MAX_PAUSE_S, PAUSE_S, WowheadClient, WowheadError
from tests.test_metadata_job import (  # noqa: F401 - fixtures
    FIX,
    JPEG,
    Net,
    clients,
    fixture,
    item,
    mdb,
    net,
    run,
    seed,
)

Clients = tuple[BlizzardClient, WowheadClient, httpx.Client]


def clients_with(net: Net, special: Callable[[httpx.Request], httpx.Response | None]) -> Clients:
    """Clients whose requests go to `special` first, then to `net`."""

    def handler(request: httpx.Request) -> httpx.Response:
        answer = special(request)
        return net.handler(request) if answer is None else answer

    transport = httpx.MockTransport(handler)
    bz = BlizzardClient(
        "id", Secret("secret"), "eu", transport=transport, sleep=lambda s: None, max_rps=1e9
    )
    wh = WowheadClient(httpx.Client(transport=transport), sleep=lambda s: None)
    return bz, wh, httpx.Client(transport=transport)


def in_an_hour(ts: datetime) -> bool:
    now = datetime.now(UTC)
    return now + timedelta(minutes=50) < ts < now + timedelta(minutes=70)


# ---------------------------------------------------------------- A-21


@pytest.mark.db
def test_a_blizzard_404_at_the_refresh_keeps_the_blizzard_item(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    """A-21: at the 30-day refresh Blizzard answered 404 for an item it gave before; the
    item went to Wowhead and `store_item` replaced class, level and list price by NULL."""
    seed(mdb, {3041: 10})
    net.wowhead["3041"] = fixture("wowhead_3041.json")
    run(mdb, clients, tmp_path)
    before = item(mdb, 3041)
    assert (before["source"], before["class_id"], before["vendor_list_price"]) == (
        "blizzard",
        2,
        18846,
    )

    mdb.execute("UPDATE item SET fetched_at = now() - interval '31 days'")
    del net.blizzard["/data/wow/item/3041"]
    net.calls.clear()
    detail = run(mdb, clients, tmp_path)

    after = item(mdb, 3041)
    kept = ("source", "status", "name", "class_id", "subclass_id", "item_level", "required_level",
            "inventory_type", "vendor_sell", "vendor_list_price", "raw")  # fmt: skip
    assert {k: after[k] for k in kept} == {k: before[k] for k in kept}
    assert "nether.wowhead.com/forever/tooltip/item/3041" not in net.calls
    assert (detail["items_kept"], detail["items_wowhead"]) == (1, 0)
    # asked again in a week, not at once and not every hour
    assert after["retry_at"] > datetime.now(UTC) + timedelta(days=6)
    assert metadata.due_items(mdb, 10) == []


# ---------------------------------------------------------------- A-22


def _empty_200(path: str) -> Callable[[httpx.Request], httpx.Response | None]:
    return lambda request: httpx.Response(200, content=b"") if request.url.path == path else None


@pytest.mark.db
@pytest.mark.parametrize("case", ["quality is a string", "empty 200", "level 70000", "NUL"])
def test_one_bad_item_document_does_not_stop_the_queue(
    mdb: psycopg.Connection, net: Net, tmp_path: Path, case: str
) -> None:
    """A-22: one bad response raised out of the run; the item stayed first in the queue,
    so the metadata job failed at the same item every run."""
    bad = 2589 if case == "NUL" else 3041
    seed(mdb, {bad: 10, 3010: 5})
    special: Callable[[httpx.Request], httpx.Response | None] = lambda request: None  # noqa: E731
    if case == "quality is a string":
        net.blizzard["/data/wow/item/3041"] = {**fixture("item_3041.json"), "quality": "RARE"}
    elif case == "empty 200":
        special = _empty_200("/data/wow/item/3041")
    elif case == "level 70000":  # item_level is a SMALLINT
        net.blizzard["/data/wow/item/3041"] = {**fixture("item_3041.json"), "level": 70000}
    else:  # PostgreSQL text and jsonb cannot hold a NUL
        doc = fixture("wowhead_2589.json")
        net.wowhead["2589"] = {**doc, "tooltip": doc["tooltip"] + "\x00"}

    detail = run(mdb, clients_with(net, special), tmp_path)

    assert (detail["items_failed"], detail["items_blizzard"]) == (1, 1)
    assert item(mdb, 3010)["status"] == "ok"  # the item behind the bad one
    row = item(mdb, bad)
    assert row["status"] == "pending" and in_an_hour(row["retry_at"])
    assert metadata.due_items(mdb, 10) == []
    assert detail["blizzard_calls"] >= 2  # the failed call is charged to the budget


@pytest.mark.db
def test_a_bad_tooltip_document_does_not_stop_the_tooltip_and_suffix_steps(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    """A-22: a NUL in the HTML of an extra tooltip or of a `?bonus=` tooltip."""
    seed(mdb, {14176: 9, 3041: 5, 3010: 1}, bonus={14176: "12742"})
    net.blizzard["/data/wow/item/14176"] = {**fixture("item_3010.json"), "id": 14176}
    bonus = fixture("wowhead_14176_bonus_12742.json")
    net.wowhead["14176?bonus=12742"] = {**bonus, "tooltip": bonus["tooltip"] + "\x00"}
    net.wowhead["14176"] = {**bonus, "tooltip": "\x00" + bonus["tooltip"]}
    net.wowhead["3041"] = fixture("wowhead_3041.json")

    detail = run(mdb, clients, tmp_path)

    assert mdb.execute("SELECT status, suffix_name, tooltip FROM bonus_suffix").fetchall() == [
        ("failed", None, None)
    ]
    assert metadata.due_bonus_keys(mdb, 10) == []  # again after 7 days
    assert item(mdb, 14176)["tooltip_status"] == "failed"  # again after a day
    assert item(mdb, 3041)["tooltip_status"] == "ok"  # the items behind it
    assert item(mdb, 3010)["tooltip_status"] == "none"
    assert (detail["suffixes_failed"], detail["suffixes_named"]) == (1, 0)
    assert (detail["tooltips_failed"], detail["tooltips_ok"], detail["tooltips_none"]) == (1, 1, 1)


@pytest.mark.db
def test_a_bad_icon_does_not_stop_the_icon_step(
    mdb: psycopg.Connection, net: Net, tmp_path: Path
) -> None:
    """A-22: an unsafe icon name from Wowhead and an empty 200 for a media document."""
    seed(mdb, {2589: 9, 3041: 5, 6948: 1})
    net.wowhead["2589"] = {**fixture("wowhead_2589.json"), "icon": "../../etc/passwd"}
    net.wowhead["6948"] = fixture("wowhead_6948.json")
    cl = clients_with(net, _empty_200("/data/wow/media/item/3041"))

    detail = run(mdb, cl, tmp_path)

    assert item(mdb, 2589)["icon_status"] == "missing"  # it can never be a file name
    assert item(mdb, 3041)["icon_status"] is None  # the media document: again next run
    hearth = item(mdb, 6948)  # the icon behind them
    assert (hearth["icon"], hearth["icon_status"]) == ("inv_misc_rune_01", "ok")
    assert (detail["icons_ok"], detail["icons_missing"]) == (1, 1)
    assert not list(tmp_path.rglob("passwd*"))


# ---------------------------------------------------------------- A-24, A-25

ICON_HOSTS = ("wow.zamimg.com", "render.worldofwarcraft.com")


def _icon_host(answer: list[Any]) -> Callable[[httpx.Request], httpx.Response | None]:
    """Icon requests get `answer[0]`: a status, an exception to raise, or None (healthy)."""

    def special(request: httpx.Request) -> httpx.Response | None:
        if request.url.host not in ICON_HOSTS or answer[0] is None:
            return None
        if isinstance(answer[0], int):
            return httpx.Response(answer[0])
        raise answer[0]

    return special


@pytest.mark.db
@pytest.mark.parametrize("failure", [503, 429, httpx.ConnectError("down")])
def test_a_passing_icon_failure_is_tried_again(
    mdb: psycopg.Connection, net: Net, tmp_path: Path, failure: Any
) -> None:
    """A-24: one failed download (no answer, 429, a server error) stored the icon as
    'missing', which nothing ever tries again."""
    seed(mdb, {2589: 5, 3041: 1})
    answer = [failure]
    cl = clients_with(net, _icon_host(answer))

    detail = run(mdb, cl, tmp_path)
    assert item(mdb, 2589)["icon_status"] is None and item(mdb, 3041)["icon_status"] is None
    assert (detail["icons_ok"], detail["icons_missing"]) == (0, 0)

    answer[0] = None  # the host is back
    detail = run(mdb, cl, tmp_path)
    assert item(mdb, 2589)["icon_status"] == "ok" and item(mdb, 3041)["icon_status"] == "ok"
    assert detail["icons_ok"] == 2


@pytest.mark.db
def test_an_icon_the_host_does_not_have_is_missing(
    mdb: psycopg.Connection, net: Net, tmp_path: Path
) -> None:
    seed(mdb, {2589: 5})
    detail = run(mdb, clients_with(net, _icon_host([404])), tmp_path)
    assert item(mdb, 2589)["icon_status"] == "missing" and detail["icons_missing"] == 1


@pytest.mark.db
def test_icon_downloads_stop_for_the_run_when_the_host_keeps_failing(
    mdb: psycopg.Connection, net: Net, tmp_path: Path
) -> None:
    """A-24: an icon that stays to do must not be asked for by every run of an outage
    without a limit: after a few passing failures the step waits for the next run."""
    ids = range(90001, 90011)
    seed(mdb, dict.fromkeys(ids, 1))
    for i in ids:
        net.wowhead[str(i)] = {**fixture("wowhead_2589.json"), "icon": f"icon_{i}"}
    asked: list[str] = []

    def special(request: httpx.Request) -> httpx.Response | None:
        if request.url.host not in ICON_HOSTS:
            return None
        asked.append(request.url.path)
        return httpx.Response(503)

    run(mdb, clients_with(net, special), tmp_path)
    assert len(asked) == 1 + metadata.ICON_FAILURES_PER_RUN  # the placeholder, then the limit
    left = mdb.execute("SELECT count(*) FROM item WHERE icon_status IS NULL").fetchone()
    assert left == (10,)


@pytest.mark.db
def test_a_media_document_that_always_fails_does_not_block_the_icons_behind_it(
    mdb: psycopg.Connection, net: Net, tmp_path: Path
) -> None:
    """A-25: the icon step returned at the first media failure, and the item with the
    failing document is first again at every run."""
    seed(mdb, {3041: 10, 2589: 1})

    def special(request: httpx.Request) -> httpx.Response | None:
        return httpx.Response(500) if request.url.path == "/data/wow/media/item/3041" else None

    cl = clients_with(net, special)
    for _ in range(2):
        detail = run(mdb, cl, tmp_path)
        assert item(mdb, 3041)["icon_status"] is None  # again next run
    assert item(mdb, 2589)["icon_status"] == "ok"
    assert detail["icons_missing"] == 0


# ---------------------------------------------------------------- A-26


@pytest.mark.db
def test_a_retried_item_goes_behind_the_items_not_yet_tried(
    mdb: psycopg.Connection, net: Net, tmp_path: Path
) -> None:
    """A-26: an item that fails comes due again after an hour and, being listed most,
    was first in the queue each time: with a small budget nothing behind it was fetched."""
    seed(mdb, {7537: 50, 3010: 5, 3041: 1})

    def special(request: httpx.Request) -> httpx.Response | None:
        return httpx.Response(500) if request.url.path == "/data/wow/item/7537" else None

    def one_call() -> dict[str, Any]:
        return run(mdb, clients_with(net, special), tmp_path, metadata.Budget(1, 10))

    assert one_call()["items_failed"] == 1  # most listed: it is first once
    for fetched in (3010, 3041):
        mdb.execute("UPDATE item SET retry_at = now() - interval '1 minute' WHERE item_id = 7537")
        assert metadata.due_items(mdb, 10)[-1] == 7537
        assert one_call()["items_blizzard"] == 1
        assert item(mdb, fetched)["status"] == "ok"
    assert metadata.due_items(mdb, 10) == [7537]

    # the same among rows due for their refresh: the one waiting for a retry is last
    mdb.execute("UPDATE item SET fetched_at = now() - interval '31 days' WHERE status = 'ok'")
    mdb.execute("UPDATE item SET retry_at = now() - interval '1 minute' WHERE item_id = 3010")
    mdb.execute("UPDATE item SET retry_at = now() - interval '1 minute' WHERE item_id = 7537")
    assert metadata.due_items(mdb, 10) == [7537, 3041, 3010]  # a never fetched item is first


# ---------------------------------------------------------------- A-27


def _wowhead(answers: list[httpx.Response]) -> tuple[WowheadClient, list[float], list[str]]:
    """A client on a clock that stands still; `answers` first, then 200."""
    t = [0.0]
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return answers.pop(0) if answers else httpx.Response(200, json={"name": "x"})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    return WowheadClient(http, clock=lambda: t[0], sleep=lambda s: None), t, asked


@pytest.mark.parametrize(
    ("answer", "pause"),
    [
        (httpx.Response(429, headers={"Retry-After": "120"}), 120.0),
        (httpx.Response(429), PAUSE_S),
        (httpx.Response(403), PAUSE_S),
        (httpx.Response(503, headers={"Retry-After": "30"}), 30.0),
        (httpx.Response(429, headers={"Retry-After": "86400"}), MAX_PAUSE_S),
    ],
)
def test_wowhead_refusal_is_one_request_and_a_pause(answer: httpx.Response, pause: float) -> None:
    """A-27: a 429 was asked three times within one budgeted call, `Retry-After` was not
    read, and after a 403 the next item was asked a second later."""
    wh, t, asked = _wowhead([answer])
    with pytest.raises(WowheadError, match=f"HTTP {answer.status_code}"):
        wh.tooltip(1)
    assert len(asked) == 1 and wh.paused()
    t[0] = pause - 1
    with pytest.raises(WowheadError, match="paused"):
        wh.tooltip(2)
    assert len(asked) == 1  # nothing is sent during the pause
    t[0] = pause + 1
    assert not wh.paused() and wh.tooltip(3) == {"name": "x"}


@pytest.mark.db
def test_a_paused_wowhead_client_is_not_asked_by_the_job(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    """A-27: once Wowhead refuses, the run leaves the rest of its Wowhead work for later
    instead of spending a request, or a failed mark, on each item."""
    seed(mdb, {2589: 9, 7537: 5, 14176: 3}, bonus={14176: "12742"})
    net.blizzard["/data/wow/item/14176"] = {**fixture("item_3010.json"), "id": 14176}
    net.wowhead_status = 403

    detail = run(mdb, clients, tmp_path)

    assert len([c for c in net.calls if c.startswith("nether")]) == 1
    assert (detail["items_failed"], detail["items_deferred"]) == (1, 1)
    assert mdb.execute("SELECT count(*) FROM bonus_suffix").fetchone() == (0,)  # not 'failed'
    assert item(mdb, 14176)["tooltip_status"] is None
    assert (detail["suffixes_failed"], detail["tooltips_failed"]) == (0, 0)


# ---------------------------------------------------------------- A-28


def test_two_downloads_of_one_icon_do_not_share_a_temporary_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A-28: the worker and `fah items backfill` can download the same icon at the same
    time. Both wrote `{icon}.tmp`: one could rename the file the other had just emptied,
    which left a 0-byte icon that then counted as downloaded."""
    renamed: list[Path] = []
    replace = Path.replace

    def spy(self: Path, target: Path) -> Path:
        renamed.append(self)
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", spy)
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=JPEG)))
    for _ in range(2):  # two runs, each sure that the icon is not there yet
        assert icons.fetch(http, tmp_path, "inv_fabric_linen_01") == "ok"
        assert (tmp_path / "inv_fabric_linen_01.jpg").read_bytes() == JPEG
        (tmp_path / "inv_fabric_linen_01.jpg").unlink()
    assert len(renamed) == 2 and renamed[0] != renamed[1]
    assert list(tmp_path.iterdir()) == []  # no temporary file is left behind


# ---------------------------------------------------------------- A-29

_AGE = "UPDATE bonus_suffix SET fetched_at = fetched_at - interval '8 days'," \
       " tooltip_at = tooltip_at - interval '8 days'"  # fmt: skip


def _named_key_without_tooltip(mdb: psycopg.Connection, net: Net, clients: Any, tmp: Path) -> None:
    """Key 12742 on item 14176, named, its tooltip not stored (as before migration 0008)."""
    seed(mdb, {14176: 3}, bonus={14176: "12742"})
    net.blizzard["/data/wow/item/14176"] = {**fixture("item_3010.json"), "id": 14176}
    run(mdb, clients, tmp)
    mdb.execute("UPDATE bonus_suffix SET tooltip = NULL, tooltip_at = NULL")
    assert metadata.due_bonus_keys(mdb, 10) == [("12742", 14176)]


@pytest.mark.db
def test_a_failed_bonus_tooltip_refetch_is_tried_again_after_a_week(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    """A-29: the failed re-fetch set `tooltip_at`, and a named key with `tooltip_at` set
    was never due again, so its tooltip was never stored."""
    _named_key_without_tooltip(mdb, net, clients, tmp_path)
    net.wowhead_status = 503
    run(mdb, clients, tmp_path)
    assert metadata.due_bonus_keys(mdb, 10) == []  # not at once
    mdb.execute(_AGE)
    assert metadata.due_bonus_keys(mdb, 10) == [("12742", 14176)]
    net.wowhead_status = None
    run(mdb, clients, tmp_path)
    row = mdb.execute("SELECT suffix_name, status, tooltip FROM bonus_suffix").fetchone()
    assert row is not None and row[:2] == ("of Frost Protection", "ok")
    assert "Watcher's Boots of Frost Protection" in row[2]
    assert metadata.due_bonus_keys(mdb, 10) == []


@pytest.mark.db
def test_a_refetch_that_shows_no_suffix_keeps_the_name(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    """A-29: a re-fetch whose tooltip shows no suffix replaced a stored name by 'none'."""
    _named_key_without_tooltip(mdb, net, clients, tmp_path)
    doc = fixture("wowhead_14176_bonus_12742.json")
    plain = doc["tooltip"].replace("Watcher's Boots of Frost Protection", "Watcher's Boots")
    net.wowhead["14176?bonus=12742"] = {**doc, "tooltip": plain}
    detail = run(mdb, clients, tmp_path)
    assert detail["suffixes_none"] == 1
    row = mdb.execute(
        "SELECT suffix_name, status, sample_item_id, tooltip FROM bonus_suffix"
    ).fetchone()
    assert row == ("of Frost Protection", "ok", 14176, None)  # not the plain tooltip either
    names = mdb.execute("SELECT suffix_name FROM sku WHERE bonus_key <> ''").fetchall()
    assert names == [("of Frost Protection",)]
    assert metadata.due_bonus_keys(mdb, 10) == []


@pytest.mark.db
def test_a_failed_bonus_key_is_tried_with_the_next_item(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    """A-29: the sample was always the smallest item id, so a key whose first item has
    no `?bonus=` tooltip (404) failed every week although another item names it."""
    seed(mdb, {6560: 2, 14176: 3}, bonus={6560: "12742", 14176: "12742"})
    net.blizzard["/data/wow/item/14176"] = {**fixture("item_3010.json"), "id": 14176}
    net.blizzard["/data/wow/item/6560"] = {**fixture("item_3010.json"), "id": 6560}
    run(mdb, clients, tmp_path)  # 6560?bonus=12742 is a 404
    assert mdb.execute("SELECT status, sample_item_id FROM bonus_suffix").fetchall() == [
        ("failed", 6560)
    ]
    assert metadata.due_bonus_keys(mdb, 10) == []
    mdb.execute(_AGE)
    assert metadata.due_bonus_keys(mdb, 10) == [("12742", 14176)]
    del net.wowhead["14176?bonus=12742"]  # this one fails too: back to the first item
    run(mdb, clients, tmp_path)
    mdb.execute(_AGE)
    assert metadata.due_bonus_keys(mdb, 10) == [("12742", 6560)]
    run(mdb, clients, tmp_path)
    mdb.execute(_AGE)
    net.wowhead["14176?bonus=12742"] = fixture("wowhead_14176_bonus_12742.json")
    detail = run(mdb, clients, tmp_path)
    assert detail["suffixes_named"] == 1
    assert mdb.execute("SELECT status, sample_item_id FROM bonus_suffix").fetchall() == [
        ("ok", 14176)
    ]


# ---------------------------------------------------------------- A-30


def test_the_sanitiser_keeps_tooltip_classes_only() -> None:
    """A-30: any class token passed, so a hostile tooltip could use the app's utility
    classes (`fixed inset-0 z-50`) to cover the page."""
    hostile = '<div class="fixed inset-0 z-50 bg-black q2 whtt-extra"><b class="hidden">x</b></div>'
    assert sanitize(hostile) == '<div class="q2 whtt-extra"><b>x</b></div>'
    assert sanitize('<span class="quote q12 Q1 money whtt- moneygold toycolor q">x</span>') == (
        '<span class="moneygold toycolor q">x</span>'
    )
    # every class of the recorded tooltips is still there
    for path in sorted(FIX.glob("wowhead_*.json")):
        html = orjson.loads(path.read_bytes()).get("tooltip") or ""
        classes = re.findall(r'class="([^"]*)"', html)
        assert re.findall(r'class="([^"]*)"', sanitize(html) or "") == classes, path.name


# ---------------------------------------------------------------- A-31


def test_a_vendor_price_of_zero_is_refused() -> None:
    """A-31: `price: 0` was accepted, and a reagent that costs nothing makes every craft
    that uses it look cheaper than it is."""
    with pytest.raises(vendor.VendorListError, match="Salt: price must be"):
        vendor.parse_entries("items:\n  - name: Salt\n    price: 0\n")
    assert vendor.parse_entries("items:\n  - name: Salt\n    price: 1\n")[0].price == 1
    assert vendor.parse_entries(vendor.DEFAULT_PATH.read_text())  # the shipped list still loads


# ---------------------------------------------------------------- A-32


def _search(net: Net, pages: dict[str, Any]) -> Any:
    """Blizzard's item search answering `pages` by page number (a missing page: 404)."""

    def special(request: httpx.Request) -> httpx.Response | None:
        if request.url.path != "/data/wow/search/item":
            return None
        body = pages.get(request.url.params["_page"])
        return httpx.Response(404) if body is None else httpx.Response(200, json=body)

    return vendor.blizzard_search(clients_with(net, special)[0])


def test_a_search_page_that_fails_is_a_load_error(
    net: Net, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A-32: a 404 on a later page ended the listing quietly, so a name could resolve to
    "exactly one item" from half of the results."""
    vial = {"id": 3371, "name": {"en_US": "Empty Vial"}}
    search = _search(net, {"1": {"pageCount": 2, "results": [{"data": vial}]}})
    with pytest.raises(vendor.VendorListError, match="Empty Vial: search page 2"):
        search("Empty Vial")
    with pytest.raises(vendor.VendorListError, match="search page 2"):
        vendor.resolve([vendor.Entry("Empty Vial")], search)
    # every page answered: as before
    other = {"id": 5, "name": {"en_US": "Empty Mana Gem"}}
    pages = {"1": {"pageCount": 2, "results": [{"data": vial}]},
             "2": {"pageCount": 2, "results": [{"data": other}]}}  # fmt: skip
    assert [d["id"] for d in _search(net, pages)("Empty Vial")] == [3371, 5]
    monkeypatch.setattr(vendor, "MAX_SEARCH_PAGES", 1)  # more pages than the loader reads
    with pytest.raises(vendor.VendorListError, match="more than 1 search pages"):
        _search(net, pages)("Empty Vial")


def test_a_capped_search_is_reported(net: Net, caplog: pytest.LogCaptureFixture) -> None:
    """A-32: `resultCountCapped` (fixture `search_item_class9.json`: the API returned a
    part of the matches only) was not read."""
    capped = fixture("search_item_class9.json")
    assert capped["resultCountCapped"] is True and capped["pageCount"] == 1
    with caplog.at_level("WARNING", logger="fah.metadata.vendor"):
        docs = _search(net, {"1": capped})("Pattern")
    assert len(docs) == len(capped["results"])
    assert "Pattern" in caplog.text and "capped" in caplog.text
    caplog.clear()
    with caplog.at_level("WARNING", logger="fah.metadata.vendor"):
        _search(net, {"1": {**capped, "resultCountCapped": False}})("Pattern")
    assert caplog.text == ""


# ---------------------------------------------------------------- A-33

_OWN_13C = '<div class="whtt-sellprice">Sell Price: <span class="moneycopper">13</span></div>'


@pytest.mark.parametrize(
    "inner",
    [
        # an unknown coin between two known ones: was 1g 0s 20c
        'Sell Price: <span class="moneygold">1</span> <span class="moneyplatinum">5</span>'
        ' <span class="moneycopper">20</span>',
        # a number in another format: was 20c
        'Sell Price: <span class="moneysilver">1.5</span> <span class="moneycopper">20</span>',
        # the same coin twice: was 7s
        'Sell Price: <span class="moneysilver">3</span> <span class="moneysilver">4</span>',
        # no coin at all: raised, and the whole item became 'unknown'
        "Sell Price: soon",
        "",
    ],
)
def test_a_sell_price_block_that_is_not_understood_gives_no_price(inner: str) -> None:
    """A-33: a block understood in part gave the sum of that part without a word; a
    block with no coin made the whole item 'unknown' although its name was there."""
    doc = fixture("wowhead_2589.json")
    assert _OWN_13C in doc["tooltip"]
    doc["tooltip"] = doc["tooltip"].replace(_OWN_13C, f'<div class="whtt-sellprice">{inner}</div>')
    row = parse_wowhead_tooltip(2589, doc)
    assert row["vendor_sell"] is None  # unknown, never a part of the price
    assert (row["name"], row["quality"], row["max_stack"]) == ("Linen Cloth", 1, 20)
    assert wowhead_sell_price(_OWN_13C) == 13


# ---------------------------------------------------------------- A-20


def test_a_recipe_without_a_sell_price_does_not_take_the_crafted_items() -> None:
    """A-20: the first sell-price block anywhere in the tooltip was read. A recipe's
    tooltip carries the crafted item's tooltip after its own part (fixture 6271: the
    vest's name as a link to item 6239, then the vest's stats and its 1s 60c), so a
    recipe with no sell price of its own would have got the crafted item's."""
    doc = fixture("wowhead_6271.json")
    own = '<div class="whtt-sellprice">Sell Price: <span class="moneycopper">50</span></div>'
    vest = '<span class="q2"><a href="/forever/item=6239/red-linen-vest">Red Linen Vest</a></span>'
    assert doc["tooltip"].index(own) < doc["tooltip"].index(vest)
    assert parse_wowhead_tooltip(6271, doc)["vendor_sell"] == 50

    doc["tooltip"] = doc["tooltip"].replace(own, "")
    assert doc["tooltip"].count("whtt-sellprice") == 1  # the vest's is still there
    row = parse_wowhead_tooltip(6271, doc)
    assert row["vendor_sell"] is None  # not 160
    assert row["name"] == "Pattern: Red Linen Vest"


@pytest.mark.parametrize(
    ("name", "copper"),
    [
        ("wowhead_3041.json", 3769),
        ("wowhead_2589.json", 13),
        ("wowhead_19019.json", 255355),
        ("wowhead_14176_bonus_12742.json", 920),
        ("wowhead_6948.json", None),
        ("wowhead_16680.json", 13535),
    ],
)
def test_the_own_sell_price_of_every_recorded_tooltip(name: str, copper: int | None) -> None:
    assert wowhead_sell_price(fixture(name)["tooltip"]) == copper


def test_a_set_piece_keeps_its_own_sell_price() -> None:
    """A-20, the other side: a set piece links the other pieces of its set before its
    sell price (fixture 16680, recorded 2026-12-18). Those links are not the tooltip of
    another item, so the price after them is the item's own. The first VPS check for
    A-20 listed 114 such pieces; their stored prices were right."""
    tooltip = fixture("wowhead_16680.json")["tooltip"]
    first_link = tooltip.index("/forever/item=")
    assert first_link < tooltip.index("whtt-sellprice")
    assert tooltip.count("whtt-sellprice") == 1
    assert parse_wowhead_tooltip(16680, fixture("wowhead_16680.json"))["vendor_sell"] == 13535


# ---------------------------------------------------------------- area K: spec 01 values


@pytest.mark.parametrize(
    ("answer", "pause"),
    [
        (httpx.Response(429), 600.0),
        (httpx.Response(403), 600.0),
        (httpx.Response(429, headers={"Retry-After": "3600"}), 3600.0),
        (httpx.Response(429, headers={"Retry-After": "3601"}), 3600.0),
        (httpx.Response(503, headers={"Retry-After": "86400"}), 3600.0),
    ],
)
def test_a_wowhead_pause_is_10_minutes_and_at_most_an_hour(
    answer: httpx.Response, pause: float
) -> None:
    """Spec 01 section 5, step 2: "the client pauses for the time named (10 minutes
    when none is named, at most an hour)". (Area K: the test of A-27 reads the two
    constants it tests; the suite passed with 5 minutes and with two hours.)"""
    wh, t, asked = _wowhead([answer])
    with pytest.raises(WowheadError):
        wh.tooltip(1)
    t[0] = pause - 1
    assert wh.paused()
    t[0] = pause + 1
    assert not wh.paused() and len(asked) == 1


@pytest.mark.parametrize(("pages", "error"), [(20, False), (21, True)])
def test_a_name_search_reads_up_to_20_pages(net: Net, pages: int, error: bool) -> None:
    """Spec 01 section 6: "A later page that does not answer 200, or more than 20
    pages, is a load error too". (Area K: the test of A-32 sets the limit to 1; the
    suite passed with 21.)"""
    body = {
        str(p): {"pageCount": pages, "results": [{"data": {"id": p, "name": {"en_US": "X"}}}]}
        for p in range(1, pages + 1)
    }
    if error:
        with pytest.raises(vendor.VendorListError, match="more than 20 search pages"):
            _search(net, body)("X")
    else:
        assert [d["id"] for d in _search(net, body)("X")] == list(range(1, 21))


@pytest.mark.db
def test_the_icon_step_ends_after_three_failed_downloads(
    mdb: psycopg.Connection, net: Net, tmp_path: Path
) -> None:
    """Spec 01 section 5: "after three such downloads the icon step ends for the run".
    (Area K: the test of A-24 reads the constant it tests; the suite passed with 4.)
    Ten items wait for an icon and the host answers 503: the placeholder and three
    icons are asked for."""
    ids = range(90001, 90011)
    seed(mdb, dict.fromkeys(ids, 1))
    for i in ids:
        net.wowhead[str(i)] = {**fixture("wowhead_2589.json"), "icon": f"icon_{i}"}
    asked: list[str] = []

    def special(request: httpx.Request) -> httpx.Response | None:
        if request.url.host not in ICON_HOSTS:
            return None
        asked.append(request.url.path)
        return httpx.Response(503)

    run(mdb, clients_with(net, special), tmp_path)
    assert len(asked) == 4
