"""G1 review: the ledger arithmetic (pure). Property checks on random ledgers and the
worked example of spec 09 section 3. All of these pass (checked and right).

cd wt/backend && uv run pytest tests/test_g1_core.py -q
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from fractions import Fraction

from fah.ledger import core
from fah.strategy import fees

T0 = datetime(2026, 12, 1, tzinfo=UTC)


def half_up(x: Fraction) -> int:
    return int((2 * x + 1) // 2)


def test_share_and_average_round_half_up() -> None:
    rnd = random.Random(7)
    for _ in range(20_000):
        whole = rnd.randint(1, 500)
        part = rnd.randint(0, whole)
        total = rnd.randint(0, 10**9)
        assert core.share(total, part, whole) == half_up(Fraction(total * part, whole))
    p = core.Position(111, 1, [core.Lot(3, 10, T0, 1, None, None), core.Lot(1, 0, T0, 2, None, None)])
    assert (p.qty, p.cost_basis, p.avg_cost) == (4, 10, 3)  # 2.5 -> 3


def test_spec_09_section_3_example_in_copper() -> None:
    cut = fees.cut(15 * 150, 500)
    assert (15 * 150, cut, 15 * 150 - cut) == (2250, 112, 2138)
    led = core.replay(
        [
            core.Trade(1, T0, 111, 1, "buy", 10, 100, 1000),
            core.Trade(2, T0 + timedelta(hours=1), 111, 1, "buy", 10, 120, 1200),
            core.Trade(3, T0 + timedelta(hours=2), 111, 1, "sell", 15, 150, 2250, cut),
        ]
    )
    assert sum(r.cost for r in led.realized) == 1600
    assert sum(r.profit for r in led.realized) == 538
    (pos,) = led.open_positions()
    assert (pos.qty, pos.cost_basis, pos.avg_cost) == (5, 600, 120)
    # per unit the cut would be 105 and the proceeds 2,145 (the spec's contrast)
    assert 15 * fees.cut(150, 500) == 105


def _random_ledger(rnd: random.Random, n: int) -> list[core.Trade]:
    """Valid by construction: sells, moves, crafts and write-offs never exceed the stock."""
    held: dict[tuple[int, int], int] = {}
    out: list[core.Trade] = []
    batch = 0
    for i in range(1, n + 1):
        ts = T0 + timedelta(minutes=rnd.randint(0, 3) + 5 * i)
        h, s = rnd.choice((111, 117)), rnd.randint(1, 4)
        have = held.get((h, s), 0)
        kind = rnd.choice(("buy", "buy", "sell", "vendor_sell", "adjust+", "adjust-", "move", "craft", "deposit"))
        tid = len(out) + 1
        if kind == "buy" or (have == 0 and kind != "deposit"):
            q = rnd.randint(1, 30)
            out.append(core.Trade(tid, ts, h, s, "buy", q, 0, rnd.randint(0, 5000)))
            held[(h, s)] = have + q
        elif kind == "sell":
            q = rnd.randint(1, have)
            tot = rnd.randint(0, 9000)
            out.append(core.Trade(tid, ts, h, s, "sell", q, 0, tot, fees.cut(tot, 500 if h == 111 else 1500)))
            held[(h, s)] = have - q
        elif kind == "vendor_sell":
            q = rnd.randint(1, have)
            out.append(core.Trade(tid, ts, h, s, "vendor_sell", q, 0, rnd.randint(0, 900)))
            held[(h, s)] = have - q
        elif kind == "adjust+":
            q = rnd.randint(1, 9)
            out.append(core.Trade(tid, ts, h, s, "adjust", q, 0, rnd.randint(0, 900)))
            held[(h, s)] = have + q
        elif kind == "adjust-":
            q = rnd.randint(1, have)
            out.append(core.Trade(tid, ts, h, s, "adjust", -q, 0, rnd.choice((0, 0, 50))))
            held[(h, s)] = have - q
        elif kind == "move":
            q = rnd.randint(1, have)
            to = 117 if h == 111 else 111
            out.append(core.Trade(tid, ts, h, s, "move", q, 0, 0, to_house=to))
            held[(h, s)] = have - q
            held[(to, s)] = held.get((to, s), 0) + q
        elif kind == "craft":
            q = rnd.randint(1, have)
            batch += 1
            prod = 5 + rnd.randint(0, 2)
            out.append(core.Trade(tid, ts, h, s, "craft_in", q, 0, 0, batch=batch))
            made = rnd.randint(1, 5)
            out.append(core.Trade(tid + 1, ts, h, prod, "craft_out", made, 0, 0, batch=batch))
            held[(h, s)] = have - q
            held[(h, prod)] = held.get((h, prod), 0) + made
        else:
            out.append(core.Trade(tid, ts, h, s, "deposit_lost", 1, 0, rnd.randint(1, 300)))
    return out


def test_cost_is_conserved_and_proceeds_add_up_on_random_ledgers() -> None:
    rnd = random.Random(15)
    for _round in range(300):
        trades = _random_ledger(rnd, rnd.randint(5, 120))
        led = core.replay(trades)
        by_id = {t.trade_id: t for t in trades}
        # money in: purchases and stock entered at cost
        put_in = sum(t.total for t in trades if t.side == "buy" or (t.side == "adjust" and t.qty > 0))
        deposits = sum(t.total for t in trades if t.side == "deposit_lost")
        open_cost = sum(p.cost_basis for p in led.open_positions())
        sold_cost = sum(r.cost for r in led.realized if r.side != "deposit_lost")
        assert put_in == open_cost + sold_cost  # every copper of cost is held or was sold
        assert sum(r.cost for r in led.realized if r.side == "deposit_lost") == deposits
        # each sale's realizations add up to its proceeds and its quantity, exactly
        per: dict[int, list[int]] = {}
        for r in led.realized:
            if r.side == "deposit_lost":
                continue
            a = per.setdefault(r.trade_id, [0, 0])
            a[0] += r.proceeds
            a[1] += r.qty
            assert r.qty > 0 and r.cost >= 0 and r.held_days >= 0
        for tid, (proceeds, qty) in per.items():
            t = by_id[tid]
            assert (proceeds, qty) == (t.total - t.cut, abs(t.qty))
        # quantities: what came in minus what went out, per house and sku
        qty: dict[tuple[int, int], int] = {}
        for t in trades:
            k = (t.house_id, t.sku_id)
            if t.side in ("buy", "craft_out") or (t.side == "adjust" and t.qty > 0):
                qty[k] = qty.get(k, 0) + t.qty
            elif t.side in ("sell", "vendor_sell", "craft_in") or t.side == "adjust":
                qty[k] = qty.get(k, 0) - abs(t.qty)
            elif t.side == "move":
                qty[k] = qty.get(k, 0) - t.qty
                assert t.to_house is not None
                qty[(t.to_house, t.sku_id)] = qty.get((t.to_house, t.sku_id), 0) + t.qty
        for k, p in led.positions.items():
            assert p.qty == qty.get(k, 0) >= 0
            assert all(lot.qty > 0 and lot.cost >= 0 for lot in p.lots)
            # first in, first out: the lots of a position stay in order of acquisition
            assert [(x.ts, x.trade_id) for x in p.lots] == sorted((x.ts, x.trade_id) for x in p.lots)
        # profit and loss: every grouping adds up to the total
        total = core.pnl_total(led.realized)
        for g in core.GROUPS:
            assert sum(r.profit for r in core.pnl(led.realized, g)) == total
        # cash: buys and deposits out, sales after the cut and vendor sales in
        cash = sum(c for _, c in led.cash)
        want = sum(
            -t.total if t.side in ("buy", "deposit_lost") else t.total - t.cut
            for t in trades
            if t.side in ("buy", "deposit_lost", "sell", "vendor_sell")
        )
        assert cash == want


def test_deleting_or_editing_any_trade_is_refused_or_leaves_a_consistent_ledger() -> None:
    """A change of an earlier trade never leaves negative stock: the replay either
    raises `LedgerError` naming a trade or gives a ledger with the same invariants."""
    rnd = random.Random(3)
    refused = accepted = 0
    for _round in range(150):
        trades = _random_ledger(rnd, rnd.randint(5, 60))
        victim = rnd.choice(trades)
        if rnd.random() < 0.5:
            cand = [t for t in trades if t.trade_id != victim.trade_id]
        else:
            smaller = max(1, abs(victim.qty) // 2) * (1 if victim.qty > 0 else -1)
            cand = [core.Trade(**{**_asdict(t), "qty": smaller}) if t is victim else t for t in trades]
        try:
            led = core.replay(cand)
        except core.LedgerError as exc:
            refused += 1
            assert exc.trade_id in {t.trade_id for t in cand}
            continue
        accepted += 1
        assert all(lot.qty > 0 and lot.cost >= 0 for p in led.positions.values() for lot in p.lots)
    assert refused > 10 and accepted > 10


def _asdict(t: core.Trade) -> dict[str, object]:
    return {f: getattr(t, f) for f in t.__slots__}


def test_selling_more_than_held_and_partial_lots() -> None:
    buy = core.Trade(1, T0, 111, 1, "buy", 3, 0, 100)
    try:
        core.replay([buy, core.Trade(2, T0, 111, 1, "sell", 4, 0, 10)])
        raise AssertionError("oversell accepted")
    except core.LedgerError as exc:
        assert exc.trade_id == 2 and "only 3 are held" in exc.message
    # 3 units for 100, sold one at a time: 33 (33.33), 34 (33.5 half up), 33: 100 in all
    sells = [core.Trade(2 + i, T0 + timedelta(hours=i + 1), 111, 1, "sell", 1, 0, 0) for i in range(3)]
    led = core.replay([buy, *sells])
    assert [r.cost for r in led.realized] == [33, 34, 33]
    # a sale on another house than the stock's is refused (positions are per house)
    try:
        core.replay([buy, core.Trade(2, T0, 117, 1, "sell", 1, 0, 10)])
        raise AssertionError("sale on another house accepted")
    except core.LedgerError as exc:
        assert "only 0 are held" in exc.message


def test_craft_chain_cost_follows_the_reagents() -> None:
    """Ore -> bar -> blade: each product costs what its reagents cost, first in first out."""
    tr = [
        core.Trade(1, T0, 111, 1, "buy", 10, 0, 1000),
        core.Trade(2, T0 + timedelta(hours=1), 111, 1, "buy", 10, 0, 3000),
        core.Trade(3, T0 + timedelta(hours=2), 111, 1, "craft_in", 15, 0, 0, batch=1),
        core.Trade(4, T0 + timedelta(hours=2), 111, 2, "craft_out", 5, 0, 0, batch=1),
        core.Trade(5, T0 + timedelta(hours=3), 111, 2, "craft_in", 2, 0, 0, batch=2),
        core.Trade(6, T0 + timedelta(hours=3), 111, 3, "craft_out", 1, 0, 0, batch=2),
        core.Trade(7, T0 + timedelta(hours=4), 111, 3, "sell", 1, 0, 2000, 100),
    ]
    led = core.replay(tr)
    assert led.craft_cost == {4: 1000 + 1500, 6: 1000}  # 2 of 5 bars: 2,500 x 2 / 5
    assert [r.profit for r in led.realized] == [1900 - 1000]
    pos = {p.sku_id: (p.qty, p.cost_basis) for p in led.open_positions()}
    assert pos == {1: (5, 1500), 2: (3, 1500)}
