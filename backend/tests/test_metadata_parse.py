"""Parsers on recorded responses (P03 task 2 and 3)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import orjson
import pytest

from fah.metadata.parse import (
    MetadataParseError,
    parse_blizzard_item,
    parse_blizzard_media,
    parse_wowhead_tooltip,
    suffix_from_tooltip,
    tooltip_title,
    wowhead_bonus_param,
    wowhead_sell_price,
)

FIX = Path(__file__).parent / "fixtures"


def load(name: str) -> Any:
    return orjson.loads((FIX / name).read_bytes())


# -- Blizzard -----------------------------------------------------------------


def test_blizzard_3041_sell_price_is_3769() -> None:
    row = parse_blizzard_item(load("item_3041.json"))
    assert row["item_id"] == 3041
    assert row["name"] == '"Mage-Eye" Blunderbuss'
    assert row["vendor_sell"] == 3769
    assert row["vendor_list_price"] == 18846
    assert row["purchase_quantity"] == 1
    assert row["quality"] == 2
    assert (row["class_id"], row["subclass_id"]) == (2, 3)
    assert row["item_level"] == 31
    assert row["required_level"] == 26
    assert row["inventory_type"] == "RANGEDRIGHT"
    assert row["is_stackable"] is False
    assert row["source"] == "blizzard"
    assert row["name_i18n"]["de_DE"] == 'Donnerbüchse "Magierauge"'


def test_blizzard_reagents() -> None:
    sand = parse_blizzard_item(load("item_3010.json"))
    assert (sand["name"], sand["vendor_sell"], sand["vendor_list_price"]) == ("Fine Sand", 101, 405)
    assert sand["quality"] == 0
    assert sand["class_name"] == "Miscellaneous"
    assert sand["subclass_name"] == "Junk"
    assert sand["is_stackable"] is True
    other = parse_blizzard_item(load("item_2730.json"))
    assert (other["vendor_sell"], other["vendor_list_price"]) == (375, 1500)


def test_blizzard_sell_price_zero_and_missing() -> None:
    doc = load("item_3010.json")
    doc["sell_price"] = 0
    assert parse_blizzard_item(doc)["vendor_sell"] == 0
    del doc["sell_price"]
    assert parse_blizzard_item(doc)["vendor_sell"] is None


def test_blizzard_rejects_bad_documents() -> None:
    with pytest.raises(MetadataParseError):
        parse_blizzard_item({"name": "x"})
    doc = load("item_3010.json")
    doc["sell_price"] = "101"
    with pytest.raises(MetadataParseError):
        parse_blizzard_item(doc)


def test_blizzard_media_icon() -> None:
    icon = parse_blizzard_media(load("media_item_3041.json"))
    assert icon is not None
    stem, url = icon
    assert stem.isdigit()
    assert url.endswith(f"/{stem}.jpg")
    assert parse_blizzard_media({"assets": []}) is None


# -- Wowhead ------------------------------------------------------------------


def test_wowhead_weapon_3041_is_3769() -> None:
    row = parse_wowhead_tooltip(3041, load("wowhead_3041.json"))
    assert row["name"] == '"Mage-Eye" Blunderbuss'
    assert row["vendor_sell"] == 3769
    assert row["quality"] == 2
    assert row["icon"] == "inv_weapon_rifle_05"
    assert row["max_stack"] is None
    assert row["class_id"] is None and row["source"] == "wowhead"


def test_wowhead_commodity() -> None:
    row = parse_wowhead_tooltip(2589, load("wowhead_2589.json"))
    assert (row["name"], row["quality"], row["vendor_sell"]) == ("Linen Cloth", 1, 13)
    assert row["max_stack"] == 20
    assert row["is_stackable"] is True


def test_wowhead_gold_silver_copper() -> None:
    row = parse_wowhead_tooltip(19019, load("wowhead_19019.json"))
    assert row["vendor_sell"] == 25 * 10_000 + 53 * 100 + 55
    assert row["quality"] == 5


def test_wowhead_no_sell_price_is_null_not_zero() -> None:
    row = parse_wowhead_tooltip(6948, load("wowhead_6948.json"))
    assert row["name"] == "Hearthstone"
    assert row["vendor_sell"] is None


def test_wowhead_recipe_takes_its_own_sell_price() -> None:
    # The tooltip also carries the crafted vest's sell price (1s 60c) after its own.
    row = parse_wowhead_tooltip(6271, load("wowhead_6271.json"))
    assert row["name"] == "Pattern: Red Linen Vest"
    assert row["vendor_sell"] == 50


@pytest.mark.parametrize(
    ("snippet", "copper"),
    [
        ('<div class="whtt-sellprice">Sell Price: <span class="moneycopper">0</span></div>', 0),
        (
            '<div class="whtt-sellprice">Sell Price: <span class="moneygold">1,234</span> '
            '<span class="moneycopper">5</span></div>',
            12_340_005,
        ),
        ("no price here", None),
    ],
)
def test_sell_price_variants(snippet: str, copper: int | None) -> None:
    assert wowhead_sell_price(snippet) == copper


def test_wowhead_rejects_error_document() -> None:
    with pytest.raises(MetadataParseError):
        parse_wowhead_tooltip(8, load("wowhead_8_404.json"))


# -- suffixes -----------------------------------------------------------------


def test_suffix_from_bonus_tooltip() -> None:
    doc = load("wowhead_14176_bonus_12742.json")
    assert tooltip_title(doc) == "Watcher's Boots of Frost Protection"
    assert suffix_from_tooltip("Watcher's Boots", doc) == "of Frost Protection"
    assert suffix_from_tooltip("Something Else", doc) is None
    assert suffix_from_tooltip("Linen Cloth", load("wowhead_2589.json")) is None


def test_bonus_param() -> None:
    assert wowhead_bonus_param("12742") == "12742"
    assert wowhead_bonus_param("12742.12800") == "12742:12800"


def test_blizzard_recipe_item_skill() -> None:
    """Pattern: Mooncloth says "Requires Tailoring (230)" (P09 finding)."""
    row = parse_blizzard_item(load("item_14526.json"))
    assert row["class_id"] == 9 and row["name"] == "Pattern: Mooncloth"
    assert (row["skill_profession_id"], row["skill_level"]) == (197, 230)
    plain = parse_blizzard_item(load("item_3041.json"))
    assert (plain["skill_profession_id"], plain["skill_level"]) == (None, None)


@pytest.mark.parametrize(
    ("name", "number"),
    [("POOR", 0), ("COMMON", 1), ("UNCOMMON", 2), ("RARE", 3), ("EPIC", 4), ("LEGENDARY", 5)],
)
def test_blizzard_quality_numbers(name: str, number: int) -> None:
    """Spec 01 section 5: "`quality` (0 POOR, 1 COMMON, 2 UNCOMMON, 3 RARE, 4 EPIC, 5
    LEGENDARY)": Blizzard's type names stored as Wowhead's numbers. (P15, area K: the
    recorded items give POOR and UNCOMMON only.)"""
    doc = load("item_3041.json")
    doc["quality"] = {**doc["quality"], "type": name}
    assert parse_blizzard_item(doc)["quality"] == number
