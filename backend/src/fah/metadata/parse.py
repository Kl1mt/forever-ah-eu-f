"""Pure parsers for item metadata (spec 01 section 5). No network, no database.

- `parse_blizzard_item`: `GET /data/wow/item/{id}` JSON to `item` columns.
- `parse_blizzard_media`: `GET /data/wow/media/item/{id}` JSON to the icon name.
- `parse_wowhead_tooltip`: Wowhead tooltip JSON to `item` columns.
- `suffix_from_tooltip`: the suffix a `?bonus=` tooltip adds to the base name.
"""

from __future__ import annotations

import html
import logging
import re
from typing import Any

log = logging.getLogger(__name__)

# Blizzard quality types to Wowhead's numbers (spec 01 section 5).
QUALITY = {
    "POOR": 0,
    "COMMON": 1,
    "UNCOMMON": 2,
    "RARE": 3,
    "EPIC": 4,
    "LEGENDARY": 5,
    "ARTIFACT": 6,
    "HEIRLOOM": 7,
}
LOCALE = "en_GB"


class MetadataParseError(ValueError):
    """A response does not have the shape the parser expects."""


def _name(value: Any) -> tuple[str | None, dict[str, str] | None]:
    """`(English name, all locales)` from a locale map or a plain string."""
    if value is None:
        return None, None
    if isinstance(value, str):
        return value, None
    if isinstance(value, dict):
        name = value.get(LOCALE) or value.get("en_US")
        return (str(name) if name is not None else None), {str(k): str(v) for k, v in value.items()}
    raise MetadataParseError(f"unexpected name {type(value).__name__}")


def _int_or_none(value: Any, what: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise MetadataParseError(f"{what} is not an integer: {value!r}")
    return value


def parse_blizzard_item(data: dict[str, Any]) -> dict[str, Any]:
    """`item` columns from a Blizzard item document. `vendor_sell` is the API's
    `sell_price` (0 means a vendor pays nothing); a missing field stays NULL."""
    if not isinstance(data, dict) or not isinstance(data.get("id"), int):
        raise MetadataParseError("item document without an integer id")
    name, name_i18n = _name(data.get("name"))
    if not name:
        raise MetadataParseError(f"item {data['id']} has no English name")
    quality_type = (data.get("quality") or {}).get("type")
    cls = data.get("item_class") or {}
    sub = data.get("item_subclass") or {}
    inv = data.get("inventory_type") or {}
    skill_profession, skill_level = blizzard_skill(data)
    return {
        "item_id": data["id"],
        "name": name,
        "name_i18n": name_i18n,
        "quality": QUALITY.get(quality_type) if quality_type is not None else None,
        "class_id": _int_or_none(cls.get("id"), "item_class.id"),
        "subclass_id": _int_or_none(sub.get("id"), "item_subclass.id"),
        "class_name": _name(cls.get("name"))[0],
        "subclass_name": _name(sub.get("name"))[0],
        "item_level": _int_or_none(data.get("level"), "level"),
        "required_level": _int_or_none(data.get("required_level"), "required_level"),
        "inventory_type": inv.get("type"),
        "vendor_sell": _int_or_none(data.get("sell_price"), "sell_price"),
        "vendor_list_price": _int_or_none(data.get("purchase_price"), "purchase_price"),
        "purchase_quantity": _int_or_none(data.get("purchase_quantity"), "purchase_quantity"),
        "is_stackable": data.get("is_stackable"),
        "max_stack": None,  # the API does not say; Wowhead does
        "skill_profession_id": skill_profession,
        "skill_level": skill_level,
        "source": "blizzard",
    }


def blizzard_skill(data: dict[str, Any]) -> tuple[int | None, int | None]:
    """`(profession id, skill)` an item requires, from `preview_item.requirements.skill`
    (recipe items: "Requires Tailoring (230)", fixture `item_14526.json`), or Nones."""
    req = ((data.get("preview_item") or {}).get("requirements") or {}).get("skill")
    if not isinstance(req, dict):
        return None, None
    pid = _int_or_none((req.get("profession") or {}).get("id"), "requirements.skill.profession.id")
    level = _int_or_none(req.get("level"), "requirements.skill.level")
    if pid is None or level is None:
        return None, None
    return pid, level


def parse_blizzard_media(data: dict[str, Any]) -> tuple[str, str] | None:
    """`(icon name, url)` from an item media document, or None without an icon asset.
    The icon name is the file data id (Blizzard serves icons by number)."""
    for asset in (data or {}).get("assets") or []:
        if asset.get("key") == "icon" and asset.get("value"):
            url = str(asset["value"])
            fid = asset.get("file_data_id")
            stem = str(fid) if isinstance(fid, int) else url.rsplit("/", 1)[-1].split(".")[0]
            return stem, url
    return None


_SELL = re.compile(r'<div class="whtt-sellprice">(.*?)</div>', re.S)
# Where the tooltip of another item starts inside this one: that item's name as a link
# in a quality span (fixture 6271: the vest a pattern teaches, after the pattern's part).
_EMBEDDED_ITEM = re.compile(r'<span class="q\d"><a href="[^"]*/item=\d')
_COIN = re.compile(r'<span class="money(gold|silver|copper)">\s*([\d,]+)\s*</span>')
_STACK = re.compile(r"Max Stack:\s*(\d+)")
_COIN_VALUE = {"gold": 10_000, "silver": 100, "copper": 1}
_BOLD_NAME = re.compile(r"<!--nstart--><b[^>]*>(.*?)</b>", re.S)


def wowhead_sell_price(tooltip: str) -> int | None:
    """Copper from the item's own `whtt-sellprice` div; None when it has none.
    A recipe's tooltip carries the crafted item's tooltip, and its sell price, after
    the recipe's own part: a div after the embedded item's name is not read, so a
    recipe without a sell price does not get the crafted item's.

    Also None (unknown) when the div is not understood in full: no coin, a coin twice,
    or any other tag left beside the coins. A part of a price would be a wrong price,
    and the rest of the item is still good."""
    embedded = _EMBEDDED_ITEM.search(tooltip)
    m = _SELL.search(tooltip, 0, embedded.start() if embedded else len(tooltip))
    if m is None:
        return None
    coins = _COIN.findall(m.group(1))
    units = {unit for unit, _ in coins}
    if not coins or len(units) != len(coins) or "<" in _COIN.sub("", m.group(1)):
        log.warning("sell price block not understood: %r", m.group(1)[:200])
        return None
    return sum(int(n.replace(",", "")) * _COIN_VALUE[unit] for unit, n in coins)


def parse_wowhead_tooltip(item_id: int, data: dict[str, Any]) -> dict[str, Any]:
    """`item` columns from a Wowhead tooltip document. Class and subclass stay NULL."""
    if not isinstance(data, dict) or not data.get("name") or "tooltip" not in data:
        raise MetadataParseError(f"item {item_id}: tooltip document without name or tooltip")
    tooltip = str(data["tooltip"])
    quality = data.get("quality")
    stack = _STACK.search(tooltip)
    return {
        "item_id": item_id,
        "name": html.unescape(str(data["name"])),
        "name_i18n": None,
        "quality": quality if isinstance(quality, int) and 0 <= quality <= 7 else None,
        "class_id": None,
        "subclass_id": None,
        "class_name": None,
        "subclass_name": None,
        "item_level": None,
        "required_level": None,
        "inventory_type": None,
        "vendor_sell": wowhead_sell_price(tooltip),
        "vendor_list_price": None,
        "purchase_quantity": None,
        "is_stackable": (int(stack.group(1)) > 1) if stack else None,
        "max_stack": int(stack.group(1)) if stack else None,
        "skill_profession_id": None,  # Wowhead names the profession only; class stays NULL
        "skill_level": None,
        "icon": str(data["icon"]) if data.get("icon") else None,
        "source": "wowhead",
    }


def tooltip_title(data: dict[str, Any]) -> str | None:
    """The bold name at the top of the tooltip (it includes a suffix when one applies)."""
    m = _BOLD_NAME.search(str((data or {}).get("tooltip") or ""))
    return html.unescape(m.group(1)).strip() if m else None


def suffix_from_tooltip(base_name: str, data: dict[str, Any]) -> str | None:
    """The suffix (e.g. 'of Frost Protection') that a `?bonus=` tooltip adds after the
    base name; None when the title is the base name or does not start with it."""
    title = tooltip_title(data)
    if not title or title == base_name or not title.startswith(base_name + " "):
        return None
    return title[len(base_name) + 1 :].strip() or None


def wowhead_bonus_param(bonus_key: str) -> str:
    """Wowhead's `bonus` query value for a sku bonus key ('12742.12800' -> '12742:12800')."""
    return ":".join(bonus_key.split("."))
