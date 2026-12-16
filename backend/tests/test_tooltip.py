"""Item tooltips (P08 task 13; spec 01 section 5 "Tooltips"): the sanitiser, the metadata
job filling the gap, and `GET /api/sku/{id}/tooltip`."""

# ruff: noqa: F811 - the metadata fixtures are imported, then named as test arguments

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import ConnectionPool

from fah.api.app import create_app, make_pool
from fah.metadata import job as metadata
from fah.metadata.tooltip import sanitize
from tests.test_api import BASE, CSRF, PASSWORD, _settings
from tests.test_metadata_job import Net, clients, fixture, item, mdb, net, run, seed  # noqa: F401 - fixtures

# ---------------------------------------------------------------- sanitiser


def test_sanitiser_strips_scripts_and_event_attributes() -> None:
    html = (
        '<table><tr><td onclick="x()"><b class="q2" style="color:red" onmouseover="y()">Boots'
        "</b><script>alert(1)</script><img src=x onerror=alert(2)>"
        '<a href="javascript:alert(3)" class="q2">use</a><!-- c -->'
        "<style>body{}</style><iframe src='//evil'>t</iframe></td></tr></table>"
    )
    out = sanitize(html)
    assert out == '<table><tr><td><b class="q2">Boots</b><a class="q2">use</a></td></tr></table>'


def test_sanitiser_keeps_the_allowed_subset_and_escapes_text() -> None:
    assert sanitize('<div class="whtt-sellprice">Sell <span class="moneygold">1</span></div>') == (
        '<div class="whtt-sellprice">Sell <span class="moneygold">1</span></div>'
    )
    assert sanitize("a &lt;b&gt; <br/> <p>para</p> <i>x</i>") == "a &lt;b&gt; <br> para x"
    assert sanitize('<span class="q1 bad&quot;onload=x">t</span>') == '<span class="q1">t</span>'
    # unclosed tags are closed; stray closing tags dropped
    assert sanitize("<table><tr><td>x") == "<table><tr><td>x</td></tr></table>"
    assert sanitize("</div>x</b>") == "x"
    assert (
        sanitize("") is None and sanitize(None) is None and sanitize("<script>x</script>") is None
    )


def test_sanitiser_on_a_real_tooltip() -> None:
    doc = fixture("wowhead_19019.json")
    out = sanitize(doc["tooltip"])
    assert out is not None
    assert '<b class="q5">Thunderfury, Blessed Blade of the Windseeker</b>' in out
    assert '<div class="whtt-sellprice">Sell Price: <span class="moneygold">25</span>' in out
    assert "href" not in out and "<!--" not in out and "id=" not in out


# ---------------------------------------------------------------- metadata job


@pytest.mark.db
def test_job_stores_tooltips_for_both_sources(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    seed(mdb, {3041: 10, 2589: 5, 3010: 1})
    net.wowhead["3041"] = fixture("wowhead_3041.json")  # a Blizzard item, extra call
    detail = run(mdb, clients, tmp_path)
    gun = item(mdb, 3041)
    assert gun["source"] == "blizzard" and gun["tooltip_status"] == "ok"
    assert gun["tooltip"] == fixture("wowhead_3041.json")["tooltip"]
    linen = item(mdb, 2589)  # Wowhead-sourced: stored with the item, no second call
    assert linen["tooltip_status"] == "ok" and linen["tooltip"].startswith("<table>")
    assert item(mdb, 3010)["tooltip_status"] == "none"  # Wowhead 404
    assert (detail["tooltips_ok"], detail["tooltips_none"]) == (1, 1)
    calls = [c for c in net.calls if c.startswith("nether")]
    assert calls.count("nether.wowhead.com/forever/tooltip/item/2589") == 1
    assert metadata.due_tooltips(mdb, 10) == []


@pytest.mark.db
def test_tooltip_failure_retries_and_budget(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    seed(mdb, {3041: 10})
    run(mdb, clients, tmp_path, metadata.Budget(blizzard=10, wowhead=0))
    assert item(mdb, 3041)["tooltip_status"] is None  # no Wowhead budget: still due
    assert metadata.due_tooltips(mdb, 10) == [3041]
    net.wowhead_status = 503
    detail = run(mdb, clients, tmp_path)
    assert detail["tooltips_failed"] == 1 and item(mdb, 3041)["tooltip_status"] == "failed"
    assert metadata.due_tooltips(mdb, 10) == []  # retried after a day
    mdb.execute("UPDATE item SET tooltip_at = now() - interval '25 hours'")
    assert metadata.due_tooltips(mdb, 10) == [3041]


@pytest.mark.db
def test_bonus_tooltip_stored_and_old_keys_refetched(
    mdb: psycopg.Connection, net: Net, clients: Any, tmp_path: Path
) -> None:
    seed(mdb, {14176: 3}, bonus={14176: "12742"})
    net.blizzard["/data/wow/item/14176"] = {**fixture("item_3010.json"), "id": 14176}
    run(mdb, clients, tmp_path)
    row = mdb.execute("SELECT suffix_name, tooltip, sample_item_id FROM bonus_suffix").fetchone()
    assert row is not None and row[0] == "of Frost Protection" and row[2] == 14176
    assert "Watcher's Boots of Frost Protection" in row[1]
    # a key named before migration 0008 has no tooltip: fetched again, name kept on failure
    mdb.execute("UPDATE bonus_suffix SET tooltip = NULL, tooltip_at = NULL")
    assert metadata.due_bonus_keys(mdb, 10) == [("12742", 14176)]
    net.wowhead_status = 503
    run(mdb, clients, tmp_path)
    row = mdb.execute("SELECT suffix_name, status, tooltip_at FROM bonus_suffix").fetchone()
    assert row is not None and row[:2] == ("of Frost Protection", "ok") and row[2] is not None
    assert metadata.due_bonus_keys(mdb, 10) == []
    net.wowhead_status = None
    mdb.execute("UPDATE bonus_suffix SET tooltip_at = NULL")
    run(mdb, clients, tmp_path)
    (tip,) = mdb.execute("SELECT tooltip FROM bonus_suffix").fetchone() or (None,)
    assert tip and "Frost Protection" in tip


# ---------------------------------------------------------------- endpoint


@pytest.fixture
def tapi(mdb: psycopg.Connection, db_url: str, tmp_path: Path) -> Iterator[TestClient]:
    item_tip = fixture("wowhead_6271.json")["tooltip"]
    bonus_tip = fixture("wowhead_14176_bonus_12742.json")["tooltip"]
    for item_id, tip in ((14176, item_tip), (6560, item_tip), (2589, None)):
        mdb.execute(
            "INSERT INTO item (item_id, name, status, tooltip, tooltip_status)"
            " VALUES (%s, 'x', 'ok', %s, %s)",
            (item_id, tip, "ok" if tip else "none"),
        )
    for sku, item_id, key, suffix in (
        (1, 14176, "", None),
        (2, 14176, "12742", "of Frost Protection"),
        (3, 6560, "12742", "of Frost Protection"),
        (4, 2589, "", None),
    ):
        mdb.execute(
            "INSERT INTO sku (sku_id, item_id, bonus_key, suffix_name) VALUES (%s, %s, %s, %s)",
            (sku, item_id, key, suffix),
        )
    mdb.execute(
        "INSERT INTO bonus_suffix (bonus_key, suffix_name, status, source, sample_item_id,"
        " tooltip, tooltip_at) VALUES ('12742', 'of Frost Protection', 'ok', 'wowhead', 14176,"
        " %s, now())",
        (bonus_tip + '<script>alert("x")</script>',),
    )
    settings = _settings(tmp_path, db_url)
    pool: ConnectionPool = make_pool(settings, open_now=True)
    try:
        with TestClient(create_app(settings, pool=pool), base_url=BASE, headers=CSRF) as client:
            assert (
                client.post(
                    "/api/login", json={"username": "admin", "password": PASSWORD}
                ).status_code
                == 200
            )
            yield client
    finally:
        pool.close()


def _tip(c: TestClient, sku: int, status: int = 200) -> Any:
    r = c.get(f"/api/sku/{sku}/tooltip")
    assert r.status_code == status, r.text
    return r.json()


@pytest.mark.db
def test_endpoint_suffixed_plain_and_missing(tapi: TestClient) -> None:
    bonus = _tip(tapi, 2)  # suffixed sku of the sample item: its bonus tooltip
    assert bonus["source"] == "bonus" and bonus["suffix"] is None
    assert "Watcher's Boots of Frost Protection" in bonus["html"]
    assert "script" not in bonus["html"]
    plain = _tip(tapi, 1)
    assert plain["source"] == "item" and "Frost Protection" not in plain["html"]
    # same key on another item: that item's tooltip, with the suffix it lacks named
    other = _tip(tapi, 3)
    assert other["source"] == "item" and other["suffix"] == "of Frost Protection"
    assert _tip(tapi, 4) == {"html": None, "source": None, "suffix": None}
    _tip(tapi, 99, 404)
    assert tapi.get("/api/sku/1/tooltip").headers["cache-control"].startswith("private")
