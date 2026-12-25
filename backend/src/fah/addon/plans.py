"""Which plan a purchase or a craft may have followed (spec 13 section 3.10).

The page offers it and never links it by itself, because the link feeds the score of the advice.
For the same reason only plans that this user could see are offered (spec 07 sections 4 and 6b,
spec 08 section 4).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import fields
from datetime import UTC, datetime, timedelta

import psycopg

from fah.addon.model import BLACKWATER, Opened, Plan, Proposal
from fah.strategy import craft_job, generate, personal
from fah.strategy.strategies import Opportunity

# How long before a purchase or a craft its plan may have been made. Plans are made anew after
# every snapshot, and when one ended is not stored.
PURCHASE = timedelta(hours=2)
CRAFT = timedelta(hours=24)

# In both queries the time stands twice: beside each entry, and once for all of them, because
# only the second one can use the index on `generated_at`. Units and money are NUMERIC: those of
# many letters can be one purchase.
# Of the plans for one purchase the newest of each kind counts, and of these the best, as on the
# Dashboard. The goods can only be carried to the home house of the character or to Blackwater.
_PURCHASES = """
SELECT DISTINCT ON (key) key, opp_id, strategy, nullif(sell_house, buy_house)
FROM (
  SELECT DISTINCT ON (k.key, o.strategy, o.sell_house)
         k.key, o.opp_id, o.strategy, o.buy_house, o.sell_house, o.score, o.generated_at
  FROM unnest(%(key)s::text[], %(ts)s::timestamptz[], %(home)s::int[], %(house)s::int[],
              %(sku)s::int[], %(qty)s::numeric[], %(total)s::numeric[])
    AS k(key, ts, home, house, sku, qty, total)
  JOIN opportunity o ON o.sku_id = k.sku AND o.buy_house = k.house
   AND o.sell_house IN (o.buy_house, k.home, %(neutral)s)
   AND o.generated_at > k.ts - %(window)s AND o.generated_at <= k.ts
   AND o.max_buy_price * k.qty >= k.total
  WHERE o.generated_at > %(first)s - %(window)s AND o.generated_at <= %(last)s
    AND o.strategy <> 'craft' AND (o.profile IS NULL OR o.profile = %(profile)s)
    AND o.buy_house = ANY(%(houses)s) AND o.sell_house = ANY(%(houses)s)
    AND (o.strategy NOT IN ('dip', 'cycle') OR o.buy_house = %(home_house)s)
  ORDER BY k.key, o.strategy, o.sell_house, o.generated_at DESC, o.opp_id DESC
) newest
ORDER BY key, score DESC, generated_at DESC, opp_id DESC
"""
# The columns of an `Opportunity`, in the order of its fields.
_OPPORTUNITY = ", ".join(f"o.{f.name}" for f in fields(Opportunity) if f.name != "details")
_CRAFTS = f"""
SELECT k.key, o.opp_id, o.details->>'tier', {_OPPORTUNITY}
FROM unnest(%(key)s::text[], %(ts)s::timestamptz[], %(recipe)s::bigint[]) AS k(key, ts, recipe)
JOIN opportunity o ON o.recipe_id = k.recipe
 AND o.generated_at > k.ts - %(window)s AND o.generated_at <= k.ts
WHERE o.generated_at > %(first)s - %(window)s AND o.generated_at <= %(last)s
  AND o.strategy = 'craft' AND o.user_id = %(owner)s
  AND o.buy_house = ANY(%(houses)s) AND o.sell_house = ANY(%(houses)s)
ORDER BY o.generated_at, o.opp_id
"""  # noqa: S608 - only the names of columns are put in


def fitting(conn: psycopg.Connection, uid: int, opened: Opened) -> dict[str, Plan]:
    """The plan that each open purchase and craft may have followed, by the key of the entry. None
    for an entry that a trade logged by hand may be: that trade keeps the link it has."""
    settings = generate.load_settings(conn, uid)
    user = {
        "profile": settings.profile,
        "home_house": settings.home_house,
        "neutral": BLACKWATER,
        "houses": list(generate.trade_houses(settings, generate.load_houses(conn))),
        "owner": craft_job.craft_owner(craft_job.load_craft_settings(conn, uid), uid),
    }
    # Goods that cost nothing make a craft look better than its plan, so it gets none.
    first = opened.first.rows if opened.first else ()
    free = {new.key for new in first if new.why == "unknown"}
    entries = [p for p in opened.found.proposals if p.hand is None]
    purchases = [p for p in entries if p.kind == "purchase"]
    crafts = [p for p in entries if p.kind == "craft" and p.key not in free]
    out: dict[str, Plan] = {}
    for group in _together(purchases, PURCHASE):
        rows = [p.rows[0] for p in group]  # a house or an item that is asked is NULL: no plan
        goods = {
            "home": [p.home for p in group],
            "house": [r.house for r in rows],
            "sku": [r.sku for r in rows],
            "qty": [r.qty for r in rows],
            "total": [r.total for r in rows],
        }
        found = conn.execute(_PURCHASES, user | _when(group, PURCHASE) | goods)
        out |= {key: Plan(*plan) for key, *plan in found}
    for group in _together(crafts, CRAFT):
        recipes = {"recipe": [p.ability for p in group]}
        found = conn.execute(_CRAFTS, user | _when(group, CRAFT) | recipes)
        for key, opp_id, tier, *columns in found:
            # Stored is what the most daring profile sees; what this user sees is decided here.
            if personal.craft_for(Opportunity(*columns), tier, settings) is not None:
                out[key] = Plan(opp_id, "craft")  # the newest comes last and stays
    return out


def _together(entries: Iterable[Proposal], window: timedelta) -> Iterator[list[Proposal]]:
    """Entries that share a query. It reads all plans of the time they span, so a pause that is
    an hour longer than the window ends a group. The entries come in the order of time."""
    pause = window.total_seconds() + 3600
    group: list[Proposal] = []
    for p in entries:
        if group and p.ts - group[-1].ts >= pause:
            yield group
            group = []
        group.append(p)
    if group:
        yield group


def _when(group: list[Proposal], window: timedelta) -> dict[str, object]:
    times = [datetime.fromtimestamp(p.ts, UTC) for p in group]
    return {
        "key": [p.key for p in group],
        "ts": times,
        "first": times[0],
        "last": times[-1],
        "window": window,
    }
