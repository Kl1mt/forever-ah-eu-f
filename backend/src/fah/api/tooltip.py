"""`GET /api/sku/{id}/tooltip`: the stored Wowhead tooltip, sanitised (spec 01 section 5
"Tooltips", spec 09; P08 task 13).

A suffixed sku gets the `?bonus=` tooltip of its bonus key when that tooltip was fetched
for this very item (the suffix job fetches one sample item per key). Otherwise it gets
the item's plain tooltip and `suffix` names the suffix whose stats the tooltip lacks.
"""

from __future__ import annotations

from fastapi.responses import Response

from fah.api.common import JSON, ApiError
from fah.api.routes import Conn, private
from fah.metadata.tooltip import sanitize

# Tooltips change only when the metadata job refetches them.
CACHE = {"Cache-Control": "private, max-age=3600"}


@private.get("/sku/{sku_id}/tooltip")
def sku_tooltip(conn: Conn, sku_id: int) -> Response:
    row = conn.execute(
        "SELECT i.tooltip, s.bonus_key, s.suffix_name, b.tooltip, b.sample_item_id = i.item_id"
        " FROM sku s JOIN item i ON i.item_id = s.item_id"
        " LEFT JOIN bonus_suffix b ON b.bonus_key = s.bonus_key AND s.bonus_key <> ''"
        " WHERE s.sku_id = %s",
        (sku_id,),
    ).fetchone()
    if row is None:
        raise ApiError(404, f"no sku {sku_id}")
    item_html, bonus_key, suffix, bonus_html, same_item = row
    if bonus_key and bonus_html and same_item:
        html = sanitize(bonus_html)
        if html:
            return JSON({"html": html, "source": "bonus", "suffix": None}, headers=CACHE)
    html = sanitize(item_html)
    return JSON(
        {
            "html": html,
            "source": "item" if html else None,
            "suffix": suffix if bonus_key and html else None,
        },
        headers=CACHE,
    )
