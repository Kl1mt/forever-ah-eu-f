"""Regression tests for the item metadata defects of the P15 review
(docs/plan/review-P15.md, section A.2)."""

# ruff: noqa: F811 - the metadata fixtures are imported, then named as test arguments

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest

from fah.metadata import job as metadata
from tests.test_metadata_job import Net, clients, fixture, item, mdb, net, run, seed  # noqa: F401 - fixtures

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
