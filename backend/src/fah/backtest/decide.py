"""What the tool would have advised at a recorded snapshot: the production generator,
the per-user sizing, the allocator and the sell advisor, fed with recorded books and
statistics (spec 11 section 2). Pure."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any

from fah.backtest.sim import Leg, Order, Prediction, Relist, SimState, StepView, Trade
from fah.strategy import personal
from fah.strategy import strategies as st
from fah.strategy.advisor import advise
from fah.strategy.allocator import allocate, cooldown_key
from fah.strategy.generate import HouseData, ItemInfo, generate, reachable, replan_with
from fah.strategy.planner import EPS
from fah.strategy.settings import StrategySettings

STRATEGIES = ("dip", "route", "vendor", "cycle", "craft")


@dataclass
class MarketStep:
    """The recorded market at one snapshot of the clock. `as_of` is the newest snapshot
    of any stream that belongs to the step; nothing after it is in here."""

    view: StepView
    as_of: datetime
    data: dict[int, HouseData]
    crafts: Sequence[st.Opportunity] = field(default_factory=list)


def cap_crafts(o: st.Opportunity, crafts: int) -> st.Opportunity | None:
    """The craft `o` made only `crafts` times, everything in proportion (reagents rounded
    up, money and units down); None when none is left."""
    if crafts >= o.qty:
        return o
    if crafts < 1:
        return None

    def up(n: int) -> int:
        return -(-n * crafts // o.qty)

    d = dict(o.details)
    d["units"] = math.floor(d["units"] * crafts / o.qty + EPS)
    if d["units"] < 1:
        return None
    d["shopping"] = [{**s, "qty": up(s["qty"]), "cost": up(s["cost"])} for s in d["shopping"]]
    return replace(
        o,
        qty=crafts,
        buy_cost=sum(s["cost"] for s in d["shopping"]),
        exp_profit=o.exp_profit * crafts // o.qty,
        cons_profit=o.cons_profit * crafts // o.qty,
        details=d,
    )


class Advisor:
    """One user's advice: `decide` and `reprice` for the simulator. Set `market` to the
    current step before every `Simulator.step`."""

    def __init__(
        self,
        settings: StrategySettings,
        *,
        bw: int | None,
        items: Mapping[int, ItemInfo],
        strategies: Sequence[str] = STRATEGIES,
        base_sku: Mapping[int, int] | None = None,
    ) -> None:
        if not settings.budget:
            raise ValueError("a backtest needs a budget")
        self.settings = settings
        self.home = settings.home_house
        self.bw = bw
        self.items = dict(items)
        self.strategies = frozenset(strategies)
        self.base_sku = dict(base_sku or {})  # item id -> sku, for reagents
        self.market: MarketStep | None = None

    # -- buying ---------------------------------------------------------------------------

    def _data(self, view: StepView) -> dict[int, HouseData]:
        """The step's data with the view's books (our own purchases taken off)."""
        assert self.market is not None
        return {
            h: replace(d, books=dict(view.books.get(h, {}))) for h, d in self.market.data.items()
        }

    def opportunities(self, view: StepView) -> list[st.Opportunity]:
        """What generation stores for the user's profile, and the crafts that fit it."""
        data = self._data(view)
        settings = replace(self.settings, budget=None)
        found: dict[personal.Key, st.Opportunity] = {}
        for h in reachable(self.home, self.bw):
            res = generate(
                h,
                home=self.home,
                bw=self.bw,
                data=data,
                items=self.items,
                settings=settings,
                now=view.ts,
            )
            for o in res.opportunities:
                found.setdefault(personal.key(o), o)
        assert self.market is not None
        out = list(found.values())
        crafts = (
            personal.craft_for(o, o.details.get("tier"), self.settings) for o in self.market.crafts
        )
        out += [o for o in crafts if o is not None]
        return [o for o in out if o.strategy in self.strategies]

    @staticmethod
    def ready(opps: list[st.Opportunity], now: datetime, state: SimState) -> list[st.Opportunity]:
        """Crafts cut to the cooldowns that are up at `now`: one craft per character, less
        the characters still waiting for it (another transmute counts: they share one). The
        plan itself counts the crafts of the whole horizon, so asked every hour it would
        make them every hour."""
        out: list[st.Opportunity] = []
        for o in opps:
            cooldown = cooldown_key(o)
            if cooldown is not None:
                waiting = state.on_cooldown(cooldown, now)
                r = cap_crafts(o, max(1, o.details["characters"]) - waiting)
                if r is not None:
                    out.append(r)
            else:
                out.append(o)
        return out

    def decide(self, view: StepView, state: SimState) -> list[Order]:
        data = self._data(view)
        held = state.held()
        settings = self.settings
        assert settings.budget is not None
        cap = personal.position_cap(settings)

        def plan_again(
            o: st.Opportunity, room: int | None, s: StrategySettings
        ) -> st.Opportunity | None:
            if o.strategy == "craft":
                return None
            sell = data[o.sell_house]
            return replan_with(
                o,
                room,
                s,
                buy_house=data[o.buy_house].house,
                sell_house=sell.house,
                buy_book=data[o.buy_house].books.get(o.sku_id, []),
                sell_book=sell.books.get(o.sku_id, []),
                stats=sell.stats.get(o.sku_id),
                cycle=sell.cycles.get(o.sku_id),
                effect=sell.effects.get(o.sku_id),
                info=self.items.get(o.sku_id),
                now=view.ts,
            )

        def replan(o: st.Opportunity, room: int) -> st.Opportunity | None:
            if cap is not None and o.strategy in personal.SIZED:
                room = min(room, cap - held.get(o.sku_id, 0))
                if room < 1:
                    return None
            return plan_again(o, room, settings)

        sized = [
            r
            for o in self.ready(self.opportunities(view), view.ts, state)
            if (r := personal.size(o, settings, plan_again, held.get(o.sku_id, 0))) is not None
        ]
        # as in the daily plan the stock held counts against the budget; losses do too,
        # because the plan cannot spend gold that is gone
        spent = max(sum(held.values()), settings.budget - state.cash)

        def class_of(sku: int) -> int | None:
            i = self.items.get(sku)
            return i.class_id if i else None

        plan = allocate(sized, settings.budget, class_of, replan, spent=spent)
        return [self.order(p.opp, data) for p in plan.buys]

    def order(self, o: st.Opportunity, data: Mapping[int, HouseData]) -> Order:
        d = o.details
        predicted = Prediction(
            o.buy_cost, o.exp_profit, o.cons_profit, o.days_to_sell, d.get("q"), d.get("duration")
        )
        stats = data[o.sell_house].stats.get(o.sku_id)
        common: dict[str, Any] = {
            "strategy": o.strategy,
            "sell_house": o.sell_house,
            "sku": o.sku_id,
            "sell_price": o.sell_price,
            "predicted": predicted,
        }
        if o.strategy == "craft":
            legs = tuple(
                Leg(o.buy_house, self.base_sku[s["item_id"]], s["qty"], s["limit"])
                for s in d["shopping"]
                if s["source"] == "ah"
            )
            return Order(
                **common,
                tier=d.get("tier"),
                qty=d["units"],
                duration=d["duration"] or 1440,
                legs=legs,
                craft=True,
                crafts=o.qty,
                cooldown=cooldown_key(o),
                cooldown_s=d.get("cooldown_s") or 0,
                fixed_cost=sum(s["cost"] for s in d["shopping"] if s["source"] != "ah"),
            )
        vendor = o.strategy == "vendor"
        return Order(
            **common,
            tier=None if vendor or stats is None else stats.tier,
            qty=o.qty,
            duration=1440 if vendor else d["duration"],
            legs=(Leg(o.buy_house, o.sku_id, o.qty, o.max_buy_price),),
            post_at=datetime.fromisoformat(d["sell_window"]) if o.strategy == "cycle" else None,
            to_vendor=vendor,
        )

    # -- selling again --------------------------------------------------------------------------

    def reprice(self, view: StepView, t: Trade) -> Relist | None:
        """The sell advisor's choice for units whose posting expired. No forecast is
        replayed, so the option `peak` never appears."""
        assert self.market is not None
        hd = self.market.data[t.sell_house]
        info = self.items.get(t.sku)
        basis = t.cost_left
        a = advise(
            qty=t.left,
            cost_basis=basis,
            avg_cost=(2 * basis + t.left) // (2 * t.left),
            house=hd.house,
            book=view.books.get(t.sell_house, {}).get(t.sku, []),
            stats=hd.stats.get(t.sku),
            vendor_sell=info.vendor_sell if info else None,
            settings=self.settings,
            vendor_buys=info.vendor_buys if info else True,
        )
        o = a.option
        if o is None:
            return None
        return Relist(
            price=o.price,
            duration=o.duration or 1440,
            to_vendor=o.name == "vendor",
            post_at=view.ts + timedelta(days=o.wait_days) if o.wait_days else None,
        )
