"""The user's side: uploads, answers, hand-logged trades; and the comparison with the truth."""
from __future__ import annotations

import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from collections import Counter, defaultdict  # noqa: E402
from datetime import UTC, datetime  # noqa: E402

import game13 as G  # noqa: E402
import imp13 as I  # noqa: E402

from fah.ledger import core  # noqa: E402

NAME = {i.sku: i.name for i in G.ITEMS.values()}
TOL = 60  # copper: roundings of shares are not what is tested


class Tool:
    def __init__(self, g: G.Game, kn=None, rules=None):
        self.g, self.kn, self.rules = g, kn or G.known(), rules or I.Rules()
        self.st = I.Store()
        self.asked: Counter = Counter()
        self.problems: list[str] = []
        self.forme: set[int] = set()  # events the user left out
        self.hand_ev: dict[int, set[int]] = {}  # hand trade -> events it stands for
        self.bookings: list[int] = []
        self.later_delete: list[int] = []

    # -- truth of a record or proposal
    def events(self, rids) -> set[int]:
        out: set[int] = set()
        for r in rids:
            out |= self.g.tag.get(r, set())
        return out

    def upload(self, data: bytes):
        return I.upload(self.st, data, self.g.t, self.rules)

    def interpret(self):
        return I.interpret(self.st, self.kn, self.g.t, self.rules)

    def answer(self, p) -> dict:
        """What a user does who knows what happened."""
        a: dict = {"do": "book"}
        evs = [self.g.truth[e] for e in self.events(p.records)]
        if "house" in p.ask:
            self.asked[f"{p.kind} house"] += 1
            hs = Counter(e["house"] for e in evs if "house" in e)
            a["house_id"] = hs.most_common(1)[0][0] if hs else p.home
        if "sku" in p.ask:
            self.asked[f"{p.kind} sku"] += 1
            ss = Counter(e["sku"] for e in evs if "sku" in e)
            a["sku_id"] = ss.most_common(1)[0][0]
        if "hand" in p.ask:
            self.asked[f"{p.kind} hand"] += 1
            ids = {e["id"] for e in evs}
            mine = next((t for t in p.hand if ids & self.hand_ev.get(t, set()) and t not in self.taken), None)
            a["hand"] = "take" if mine is not None and p.kind != "craft" else "both"
            if mine is not None and p.kind == "craft":
                self.later_delete.append(mine)
            elif mine is not None:
                a["row"] = mine
                self.taken.add(mine)
        return a

    def delete(self, tid: int) -> bool:
        """The user deletes a trade (a craft with its whole batch) in the trade log."""
        t = self.st.trades[tid]
        gone = [x for x in self.st.trades.values() if x.trade_id == tid or (t.batch is not None and x.batch == t.batch)]
        rest = {k: v for k, v in self.st.trades.items() if v not in gone}
        try:
            core.validate(rest.values())
        except core.LedgerError:
            return False
        self.st.trades = rest
        for x in gone:
            self.st.links.pop(x.trade_id, None)
        return True

    def book(self, policy=None, final=False) -> bool:
        """policy(p) -> None (as the page has it) | "later" | "leave" """
        res = self.interpret()
        for p in res.proposals:  # a craft of their own that does not fit: they take the addon's numbers
            if p.kind == "craft" and "hand" in p.ask:
                for tid in p.hand:
                    if self.events(p.records) & self.hand_ev.get(tid, set()) and tid in self.st.trades and self.delete(tid):
                        self.asked["own craft deleted"] += 1
        res = self.interpret()
        ans = {}
        self.taken: set[int] = set()
        for p in res.proposals:
            do = policy(p) if policy else None
            if do == "later":
                continue
            if do == "leave":
                ans[p.key] = {"do": "leave"}
                self.forme |= self.events(p.records)
                continue
            if p.ticked or p.ask or final:
                ans[p.key] = self.answer(p)
        if not ans:
            return True
        try:
            r = I.book(self.st, self.kn, self.g.t, res.rev, ans, self.rules)
        except core.LedgerError as e:
            self.problems.append(f"refused: {e}")
            return False
        self.bookings.append(r["booking"])
        for tid in self.later_delete:  # their own craft goes after the addon's numbers are in
            if tid in self.st.trades and not self.delete(tid):
                self.problems.append(f"own craft {tid} cannot be deleted")
        self.later_delete = []
        return True

    def hand(self, side, sku, qty, total, cut=0, house=111, evs=(), at=None, **kw) -> int | None:
        """The user logs a trade in the form; one the ledger refuses is not logged."""
        t = core.Trade(self.st.next_id, datetime.fromtimestamp(at or self.g.t, UTC), house, sku, side, qty,
                       (2 * total + qty) // (2 * qty), total, cut, source="form", **kw)
        try:
            core.validate([*self.st.trades.values(), t])
        except core.LedgerError:
            return None
        self.st.trades[t.trade_id] = t
        self.st.next_id += 1
        self.hand_ev[t.trade_id] = set(evs)
        self.asked[f"logged {side}"] += 1
        return t.trade_id

    def hand_craft(self, recipe, k, evs=(), need=None) -> int | None:
        rc = G.RECIPES[recipe]
        ts = datetime.fromtimestamp(self.g.t, UTC)
        batch = 1_000_000 + self.st.next_batch
        used: Counter = Counter()  # what was really used (some reagents may have come back)
        for e in evs:
            used.update(self.g.truth[e]["need"])
        used = used or Counter({G.ITEMS[n].sku: q * k for n, q in rc.need})
        rows = [core.Trade(self.st.next_id + i, ts, 111, s, "craft_in", q, 0, 0, strategy="craft", batch=batch)
                for i, (s, q) in enumerate(sorted(used.items())) if q > 0]
        rows.append(core.Trade(self.st.next_id + len(rows), ts, 111, G.ITEMS[rc.out].sku, "craft_out", rc.makes * k, 0, 0, strategy="craft", batch=batch))
        try:
            core.validate([*self.st.trades.values(), *rows])
        except core.LedgerError:
            return None
        for t in rows:
            self.st.trades[t.trade_id] = t
        self.st.next_id += len(rows)
        self.st.next_batch += 1
        self.hand_ev[rows[-1].trade_id] = set(evs)
        self.asked["logged craft"] += 1
        return rows[-1].trade_id


def reference(tool: Tool) -> list[core.Trade]:
    """The ledger of somebody who knows every event, with the same conventions (3.6 runs, 3.7, 3.8)."""
    g = tool.g
    rows: list[I.New] = []
    homes: dict = {}
    shop: list[I.ShopBuy] = []
    home = {c.name: c.home for c in g.chars.values()}
    back: Counter = Counter()
    for e in g.truth:
        if e["kind"] == "vendor_back":
            back[e["of"]] += e["qty"]
    # which casts the tool made one entry of
    run_of: dict[int, int] = {}
    for tid, rs in tool.st.links.items():
        t = tool.st.trades.get(tid)
        if t is None or t.side != "craft_out":
            continue
        evs = [x for x in tool.events(rs) if g.truth[x]["kind"] == "craft"]
        for x in evs:
            if x in run_of and run_of[x] != t.batch:
                tool.problems.append(f"craft event {x} in two entries")
            run_of[x] = t.batch
    one: dict[int, int] = {}  # event -> hand row that stands for several purchases or letters
    for tid, rs in tool.st.links.items():
        t = tool.st.trades.get(tid)
        if t is not None and t.side in ("buy", "sell") and t.source == "form":
            for x in tool.events(rs):
                if g.truth[x]["kind"] == t.side:
                    one[x] = tid
    many: dict[int, I.New] = {}
    crafts: dict = defaultdict(list)
    lost_booked = {x for tid, rs in tool.st.links.items() if tid in tool.st.trades and tool.st.trades[tid].side == "deposit_lost" for x in tool.events(rs)}
    for i, e in enumerate(g.truth):
        k, key = e["kind"], f"T{i}"
        homes[key] = home.get(e.get("char"), 111)
        if i in tool.forme:
            continue
        if k in ("buy", "sell") and i in one:
            if one[i] in many:
                w = many[one[i]].row
                w.qty, w.total, w.cut = w.qty + e["qty"], w.total + e["total"], w.cut + e.get("cut", 0)
                w.ts = e["t"] if k == "sell" else w.ts
            else:
                many[one[i]] = I.New(I.Row(e["t"], e["house"], e["sku"], k, e["qty"], e["total"], e.get("cut", 0)), key, [])
                rows.append(many[one[i]])
        elif k == "buy":
            rows.append(I.New(I.Row(e["t"], e["house"], e["sku"], "buy", e["qty"], e["total"]), key, []))
        elif k == "sell":
            rows.append(I.New(I.Row(e["t"], e["house"], e["sku"], "sell", e["qty"], e["total"], e["cut"]), key, []))
        elif k == "lost" and e["total"] > 0 and not (e["nodep"] and i not in lost_booked):
            rows.append(I.New(I.Row(e["t"], e["house"], e["sku"], "deposit_lost", e["qty"], e["total"]), key, []))
        elif k == "craft":
            crafts[run_of.get(i, f"alone{i}")].append(e)
        elif k == "vendor_sell" and e["qty"] > back[i]:
            n = e["qty"] - back[i]
            rows.append(I.New(I.Row(e["t"], None, e["sku"], "vendor_sell", n, n * (e["total"] // e["qty"])), key, []))
        elif k == "vendor_buy":
            shop.append(I.ShopBuy(key, e["start"], e["sku"], e["qty"], e["total"], e["home"], (0, i)))
    for b, es in crafts.items():
        t = max(e["t"] for e in es)
        key = f"C{b}"
        homes[key] = es[0]["house"]
        need: Counter = Counter()
        for e in es:
            need.update(e["need"])
        for s, q in need.items():
            if q:
                rows.append(I.New(I.Row(t, es[0]["house"], s, "craft_in", q, 0, batch=key, strategy="craft"), key, []))
        rows.append(I.New(I.Row(t, es[0]["house"], es[0]["out"][0], "craft_out", sum(e["out"][1] for e in es), 0, batch=key, strategy="craft"), key, []))
    rows.sort(key=lambda n: n.row.ts)
    out, _, _, _ = I.fill([], rows, homes, set(), tool.kn, shop, {}, tool.rules, {}, {})
    bat: dict = {}
    trades = []
    for i, n in enumerate(sorted(out, key=lambda n: (n.row.ts, n.kind == ""))):
        if n.row.batch is not None:
            bat.setdefault(n.row.batch, len(bat) + 1)
        trades.append(n.row.trade(i + 1, bat))
    core.validate(trades)
    return trades


def by_side(trades) -> dict:
    out: dict = defaultdict(lambda: [0, 0, 0])
    for t in trades:
        a = out[(t.side, t.sku_id)]
        a[0] += t.qty
        a[1] += t.total
        a[2] += t.cut
    return {k: tuple(v) for k, v in out.items()}


def summary(trades) -> dict:
    led = core.replay(trades)
    prof: Counter = Counter()
    for r in led.realized:
        prof[r.sku_id] += r.profit
    stock: Counter = Counter()
    cost: Counter = Counter()
    for p in led.open_positions():
        stock[p.sku_id] += p.qty
        cost[p.sku_id] += p.cost_basis
    return {"cash": sum(c for _, c in led.cash), "total_profit": sum(prof.values()), "profit": dict(prof),
            "stock": {k: v for k, v in stock.items() if v}, "cost": {k: v for k, v in cost.items() if v}}


def compare(got, want) -> list[str]:
    a, b = by_side(got), by_side(want)
    sa, sb = summary(got), summary(want)
    out = []
    for k in sorted(set(a) | set(b)):
        x, y = a.get(k, (0, 0, 0)), b.get(k, (0, 0, 0))
        if k[0] in ("move",):
            continue
        if (x[0] != y[0] and k[0] != "deposit_lost") or abs(x[1] - y[1]) > TOL or x[2] != y[2]:
            out.append(f"{k[0]} {NAME[k[1]]}: ledger {x} truth {y}")
    for f in ("cash", "total_profit"):
        if abs(sa[f] - sb[f]) > TOL:
            out.append(f"{f}: ledger {sa[f]} truth {sb[f]}")
    for f, tol in (("stock", 0), ("cost", TOL), ("profit", TOL)):
        for s in sorted(set(sa[f]) | set(sb[f])):
            x, y = sa[f].get(s, 0), sb[f].get(s, 0)
            if abs(x - y) > tol:
                out.append(f"{f} {NAME[s]}: ledger {x} truth {y}")
    return out


def wrong_rows(tool: Tool) -> list[str]:
    """The booked rows against the events of their records, one connected group at a time."""
    g, out = tool.g, []
    kinds = {"buy": "buy", "sell": "sell", "deposit_lost": "lost", "craft_out": "craft"}
    groups: dict[tuple, list] = {}  # (kind, event) -> [events, trades]
    for tid, rs in tool.st.links.items():
        t = tool.st.trades.get(tid)
        if t is None or t.source == "addon-fill" or t.side not in kinds:
            continue
        evs = {e for e in tool.events(rs) if g.truth[e]["kind"] == kinds[t.side]}
        if t.side == "buy" and not evs and any(g.truth[e]["kind"] == "vendor_buy" for e in tool.events(rs)):
            continue
        if t.side == "buy" and any(g.tag.get(r) and all(g.truth[e]["kind"] == "vendor_buy" for e in g.tag[r]) for r in rs):
            continue
        cur = [set(evs), {tid}]
        for e in evs:
            old = groups.get((t.side, e))
            if old is not None and old is not cur:
                cur[0] |= old[0]
                cur[1] |= old[1]
        if not evs:
            out.append(f"{t.side} {NAME[t.sku_id]} at {int(t.ts.timestamp()) - G.T0}: no such event ({sorted(rs)[:3]})")
        for e in cur[0]:
            groups[(t.side, e)] = cur
    done = set()
    for (side, _), (evs, tids) in groups.items():
        if id(evs) in done:
            continue
        done.add(id(evs))
        ts = [tool.st.trades[x] for x in tids]
        es = [g.truth[e] for e in evs]
        n = sum(e["out"][1] if side == "craft_out" else e["qty"] for e in es)
        m = 0 if side == "craft_out" else sum(e["total"] for e in es)
        q, tot = sum(t.qty for t in ts), sum(t.total for t in ts)
        if side == "craft_out" and any(t.source == "form" for t in ts):
            continue
        if (n, m) != (q, tot) and not (side == "deposit_lost" and abs(m - tot) <= 5 * len(es)):
            out.append(f"{side} {NAME[ts[0].sku_id]} at {int(ts[0].ts.timestamp()) - G.T0}: booked {q} for {tot}, true {n} for {m} ({sorted(r for x in tids for r in tool.st.links[x])[:4]})")
        if side in ("buy", "sell") and {t.house_id for t in ts} != {e["house"] for e in es}:
            out.append(f"{side} {NAME[ts[0].sku_id]}: house {[t.house_id for t in ts]}, true {[e['house'] for e in es]}")
    # events that should be in the ledger and are not
    have: Counter = Counter()
    for (side, e) in groups:
        have[(kinds[side], e)] += 1
    for e in g.truth:
        if e["kind"] in ("buy", "sell", "craft") and e["id"] not in tool.forme and not have[(e["kind"], e["id"])]:
            out.append(f"missing {e['kind']} {NAME[e['sku']] if 'sku' in e else e['recipe']} at {e['t'] - G.T0}: {e.get('qty')} for {e.get('total')}")
        if e["kind"] == "lost" and e["total"] > 3 and not e["nodep"] and not have[("lost", e["id"])]:
            out.append(f"missing lost {NAME[e['sku']]} at {e['t'] - G.T0}: {e['qty']} for {e['total']}")
    return out
