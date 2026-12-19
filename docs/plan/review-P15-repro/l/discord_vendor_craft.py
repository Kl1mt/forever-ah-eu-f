"""L-3: the Discord line of an opportunity alert (and of each digest row) says
"buy up to N at or below X, list at Y" for every strategy, also for a vendor flip (sold
to a vendor, never listed) and for a craft (the reagents are bought, the product is
crafted; `limit` is the highest reagent limit, `qty` the number of products).
Run from the worktree's backend directory: uv run python <this file>"""
from fah.alerts import channels as ch

base = {"house_id": 111, "sell_house": 111, "sku_id": 1, "item_id": 2589, "name": "Linen Cloth",
        "qty": 20, "limit": 12, "sell_price": 13, "cons_profit": 20, "confidence": 1.0}
wrong = []
for strategy in ("vendor", "craft"):
    text = ch.line(ch.Event(1, "opportunity", {**base, "strategy": strategy}), "", {111: "Alliance"})
    print(strategy, "->", text)
    if strategy == "vendor" and "list at" in text:
        wrong.append("vendor flip: told to list at the vendor price")
    if strategy == "craft" and "buy up to 20 at or below" in text:
        wrong.append("craft: told to buy up to 20 of the product at the reagent limit")
assert not wrong, wrong
