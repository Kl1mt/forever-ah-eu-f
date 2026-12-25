"""Random evenings against the prototype of spec 13. See --help."""
from __future__ import annotations

import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import argparse  # noqa: E402
import random  # noqa: E402
import traceback  # noqa: E402
from collections import Counter  # noqa: E402
from dataclasses import fields  # noqa: E402

import game13 as G  # noqa: E402
import imp13 as I  # noqa: E402
import sim13 as S  # noqa: E402

BUYS = {"Cloth": (18, 24), "Leather": (180, 260), "Dust": (300, 500), "Bolt": (60, 80)}
SELLS = {"Cloth": (28, 40), "Leather": (280, 380), "Bag": (4000, 6000), "Gloves": (3000, 4200), "Kit": (900, 1300),
         "Dust": (600, 900), "Herb": (150, 260), "Hide": (900, 1500), "Bolt": (90, 130), "Pearl": (700, 900),
         "Tunic of Agility": (30000, 50000), "Tunic of Healing": (30000, 50000), "Thread": (12, 15), "Bread": (30, 40)}
GATHER = {"main": ["Hide"], "tail": [], "herb": ["Herb"], "orc": ["Herb"]}
MIXED = {"main": ["Hide", "Leather"], "tail": ["Cloth"], "herb": ["Herb", "Bolt"], "orc": ["Herb", "Cloth"]}
CRAFT = {"main": ["gloves", "kit"], "tail": ["bolt", "bag"], "herb": [], "orc": ["kit"]}


def play(seed: int, opt, rules=None) -> dict:
    rng = random.Random(seed * 7919 + 1)
    odds = G.Odds(**{k: type(getattr(G.Odds, k))(float(v)) for k, v in (x.split("=") for x in opt.odds)})
    g = G.Game(seed, odds, maintenance=not opt.nomaint)
    names = ["main", "tail", "herb"] + (["orc"] if opt.horde else [])
    for n in names:
        g.chars[n] = G.Char(n, f"Player-6923-{n}", "Horde" if n == "orc" else "Alliance")
    pcs = [G.Computer(f"PC{i}AAAAA") for i in range(opt.pcs)]
    if rules is None:
        rules = (I.literal if opt.literal else I.Rules)(**{k: v if not v.lstrip("-").isdigit() else int(v) for k, v in (x.split("=") for x in opt.rule)})
        for f in fields(rules):
            if f.type == "bool":
                setattr(rules, f.name, bool(getattr(rules, f.name)))
    tool = S.Tool(g, rules=rules)
    olds: dict[int, G.Computer] = {}
    gather = MIXED if opt.mix else GATHER
    stat: Counter = Counter()
    booked_once: list[int] = []

    def save(final=False, only=None):
        for pc in pcs:
            if only is None and not final and opt.apart and rng.random() < 0.5:
                continue
            if only is None or pc is only:
                tool.upload(g.file(pc))

        def policy(p):
            if final:
                return None
            x = rng.random()
            whole = sum(g.truth[e]["qty"] for e in tool.events(p.records) if "qty" in g.truth[e]) == (p.rows[0].qty if p.rows else 0)
            if p.kind == "purchase" and x < opt.forme and not p.hand and whole:
                return "leave"
            return "later" if x < opt.forme + opt.stay else None

        ok = tool.book(policy, final)
        if not ok:
            stat["refused"] += 1
        if ok and final:
            again = [p for p in tool.interpret().proposals if not (p.kind == "merchant")]
            if again:
                tool.problems.append(f"proposed again: {[(p.key, p.kind) for p in again][:3]}")
        if opt.undo and tool.bookings and rng.random() < opt.undo:
            b = tool.bookings[-1] if rng.random() < 0.7 else rng.choice(tool.bookings)
            try:
                I.undo(tool.st, tool.kn, g.t, b, rules)
                stat["undone"] += 1
                if rng.random() < 0.7:
                    tool.book(None, final)
            except I.core.LedgerError:
                stat["undo refused"] += 1
        if opt.stock and final:
            pass
        return ok

    def hand_sale(x):
        """The user logs the sale while they read the letter."""
        g.go(rng.randint(5, 60))
        tool.hand("sell", x.item.sku, x.count, x.bid, x.cut, x.house, evs=[x.ev])

    def live_sale(a, n, p):
        """The user logs a sale at its notice, before the letter comes."""
        if rng.random() < opt.live:
            cut = G.fees.cut(n * a.unit, 1500 if a.house == 117 else 500)
            tid = tool.hand("sell", a.item.sku, n, n * a.unit, cut, a.house)
            if tid is not None:
                p.setdefault("then", []).append(lambda ev, tid=tid: tool.hand_ev.__setitem__(tid, {ev}))

    if opt.live:
        g.on_sale = live_sale

    def session(name, pc):
        c = g.chars[name]
        g.login(name, pc)
        for _ in range(rng.randint(5, 14)):
            g.go(rng.randint(10, 400))
            act = rng.choice(["mail", "ah", "ah", "craft", "craft", "gather", "vendor", "give", "use"])
            if act == "mail":
                keep = (lambda x: rng.random() < opt.keep) if opt.keep else (lambda x: False)
                got = [x for x in g.take(name, keep) if x.kind == "seller"]
                logged = {e for tid in tool.hand_ev if tid in tool.st.trades for e in tool.hand_ev[tid]}
                logged |= {x for tid in tool.st.links if tid in tool.st.trades for x in tool.events(tool.st.links[tid])}  # nobody logs what the import has booked
                got = [x for x in got if x.ev not in logged]
                if opt.sumhand:  # one row for all letters of an item and price
                    same = {}
                    for x in got:
                        same.setdefault((x.item.sku, x.bid // x.count, x.house), []).append(x)
                    for xs in same.values():
                        if len(xs) > 1 and rng.random() < opt.sumhand:
                            g.go(rng.randint(5, 60))
                            tool.hand("sell", xs[0].item.sku, sum(x.count for x in xs), sum(x.bid for x in xs), sum(x.cut for x in xs), xs[0].house, evs=[x.ev for x in xs])
                            got = [x for x in got if x not in xs]
                for x in got:
                    if rng.random() < opt.hand:
                        hand_sale(x)
            elif act == "gather" and gather[name]:
                g.gather(name, rng.choice(gather[name]), rng.randint(3, 25))
            elif act == "use" and opt.use:
                it = [i for i, n in c.bags.items() if n]
                if it:
                    g.use(name, rng.choice(it).name, rng.randint(1, 5))
            elif act == "vendor" and not opt.noshop:
                merchant(c)
            elif act == "give" and not opt.nogive:
                other = [x for x in names if x != name and g.chars[x].faction == c.faction]
                if other:
                    o = rng.choice(other)
                    for i, n in list(c.bags.items()):
                        if n and rng.random() < 0.4:
                            g.give(name, o, i.name, rng.randint(1, n))
            elif act == "craft":
                for r in rng.sample(CRAFT[name], len(CRAFT[name])) * rng.randint(1, 2):
                    n0 = len(g.truth)
                    k = g.craft(name, r, rng.randint(1, 8), gap=rng.randint(2, 6), back=opt.back)
                    if k and name != "orc" and rng.random() < opt.handcraft:
                        g.go(rng.randint(5, 60))
                        evs = [e["id"] for e in g.truth[n0:] if e["kind"] == "craft"]
                        done = {x for tid in tool.st.links if tid in tool.st.trades for x in tool.events(tool.st.links[tid])}
                        if not done & set(evs):  # nobody logs what the import has already booked
                            tool.hand_craft(r, k, evs)
                    if opt.uploads and rng.random() < 0.1:
                        save()
                    g.go(rng.randint(2, 60))
            elif act == "ah":
                auction_house(name, c, pc)
            if opt.uploads and rng.random() < 0.05:
                g.reload(name)
                save()
        g.logout(name)

    def merchant(c):
        steps = []
        if CRAFT[c.name] and rng.random() < 0.7:
            steps.append(("buy", "Thread", rng.choice([5, 20, 20, 40])))
        if rng.random() < 0.2:
            steps.append(("buy", "Bread", 20))
        for i, n in list(c.bags.items()):
            if n and i.vendor and i.name not in ("Thread", "Bread") and rng.random() < 0.2:
                steps.append(("sell", i.name, rng.randint(1, n)))
        if opt.buyback:
            for _ in range(rng.randint(0, 2)):
                if rng.random() < opt.buyback:
                    steps.append(("back", rng.randint(-3, -1)))
        if opt.inshop and CRAFT[c.name] and rng.random() < opt.inshop:
            steps.append(("craft", rng.choice(CRAFT[c.name]), rng.randint(1, 3)))
        if opt.inshop and rng.random() < opt.inshop:
            steps.append(("find", "Pearl", rng.randint(1, 3)))
        if opt.shuffle:
            rng.shuffle(steps)
        if steps:
            g.merchant(c.name, steps)

    def auction_house(name, c, pc):
        house = 117 if opt.bw and name != "orc" and rng.random() < 0.15 else c.home
        g.open_ah(name, house, own_list=rng.random() < 0.95)
        for _ in range(rng.randint(2, 9)):
            g.go(rng.randint(3, 90))
            if not c.ah:
                g.open_ah(name, house)
            x = rng.random()
            if x < 0.3:
                purchase(name, c, pc, house)
            elif x < 0.34:
                g.buy_item(name, rng.choice(["Tunic of Agility", "Tunic of Healing"]), rng.randint(15000, 25000),
                           how="vanish" if rng.random() < g.odds.vanish else "ok")
            elif x < 0.36 and opt.bids:
                p = rng.randint(9000, 14000)
                g.bid_low(name, "Tunic of Healing", p, 2 * p, rng.random() < 0.5, rng.uniform(0.1, 20))
            elif x < 0.9:
                sell(name, c)
            else:
                mine = [a for a in g.auctions.values() if a.char == name and a.left and a.end > g.t and a.house == house]
                if mine:
                    g.own(c)  # whoever cancels has looked at the list of their auctions
                    g.go(rng.randint(1, 4))
                for a in rng.sample(mine, min(len(mine), 3)):
                    n = g.cancel(name, a.aid)
                    if n and opt.cuts and a.item.com and rng.random() < 0.5:  # price cut: post again after taking the letter
                        pass
        if c.ah:
            g.close_ah(c)

    def purchase(name, c, pc, house):
        item = rng.choice(list(BUYS))
        q = rng.choice([1, 5, 10, 20, 40, 60, 100, 200, 330, 480])
        tot = q * rng.randint(*BUYS[item]) + rng.randint(0, q - 1)
        if q >= 5 and rng.random() < opt.split:  # planned as one, bought in two or three goes, logged as one
            k = sorted(rng.sample(range(1, q), min(q - 1, rng.randint(1, 2))))
            evs = []
            for a_, b_ in zip([0, *k], [*k, q], strict=True):
                evs.append(g.buy_com(name, item, b_ - a_, (b_ - a_) * rng.randint(*BUYS[item]) + rng.randint(0, b_ - a_ - 1)))
                g.go(rng.randint(3, 40))
            tool.hand("buy", G.ITEMS[item].sku, q, q * BUYS[item][1], 0, house, evs=evs, opp_id=5, strategy="dip")
            return
        how, cut_at = "ok", None
        if opt.uploads and rng.random() < 0.05:
            cut_at = rng.choice([lambda: save(only=pc), "reload"]) if opt.midreload else (lambda: save(only=pc))
        elif rng.random() < 0.05:
            how = "fail"
        elif rng.random() < g.odds.vanish:
            how = "vanish"
        elif rng.random() < g.odds.lost_answer:
            how = "silent"
        ev = g.buy_com(name, item, q, tot, late_quote=rng.random() < 0.2, how=how, cut_at=cut_at,
                       before=rng.choice(list(BUYS)) if rng.random() < 0.05 else None)
        if ev is not None and rng.random() < opt.hand:
            g.go(rng.randint(5, 60))
            tot = g.truth[ev]["total"]
            tool.hand("buy", G.ITEMS[item].sku, q, tot if rng.random() < 0.7 else q * (tot // q), 0, house, evs=[ev])

    def sell(name, c):
        have = [i for i, n in c.bags.items() if n and i.vendor is not None and (i.name not in ("Thread", "Bread") or rng.random() < 0.1)]
        if not have:
            return
        k = min(len(have), rng.randint(2, 3)) if rng.random() < opt.quick else 1
        todo = []
        for i in rng.sample(have, k):
            n = min(c.bags[i], rng.randint(1, 200) if i.com else rng.randint(1, 5))
            lo, hi = SELLS[i.name]
            todo.append((i.name, n, max(1, rng.randint(lo, hi) // opt.grid * opt.grid), rng.choice([1, 2, 3, 3])))
        if k == 1:
            cut = rng.randint(1, todo[0][1] - 1) if not G.ITEMS[todo[0][0]].com and todo[0][1] > 1 and rng.random() < 0.1 else 0
            g.post(name, *todo[0], ask=rng.random() < 0.1, cut_short=cut, hook=rng.random() >= opt.nohook, blind=rng.random() < opt.blind)
        else:
            g.posts(name, todo, mixed=rng.random() < 0.5)

    for d in range(opt.days):
        for name in rng.sample(names, len(names)):
            if rng.random() < 0.85:
                i = rng.randrange(len(pcs))
                if opt.old and i in olds and rng.random() < opt.old:  # everything was uploaded, then an older file is put back
                    tool.upload(g.file(pcs[i]))
                    g.put_back(pcs[i], olds.pop(i))
                    stat["file put back"] += 1
                elif opt.old and rng.random() < 0.3:
                    olds[i] = g.copy_file(pcs[i])
                session(name, pcs[i])
                g.go(rng.randint(30, 900))
                if opt.uploads and rng.random() < 0.3:
                    save()
        if rng.random() < 0.6:
            save()
        g.go(G.DAY - (g.t - G.T0) % G.DAY)
    g.go(3 * G.DAY)
    for _ in range(1 + 5 * bool(g.odds.cap)):
        for name in names:
            g.login(name, pcs[0])
            g.go(5)
            for x in g.take(name):
                pass
            g.go(30)
            g.logout(name)
    save(True)
    for _ in range(3):  # what stayed open because of its order
        if any(p.kind != "merchant" for p in tool.interpret().proposals):
            save(True)
    out = {"seed": seed, "g": g, "tool": tool, "stat": stat}
    out["wrong"] = S.wrong_rows(tool)
    ref = S.reference(tool)
    out["ref"] = ref
    out["diff"] = S.compare(tool.st.trades.values(), ref)
    # stock and gold at the end: everything was looked at
    st = I.stock(tool.st, tool.kn, g.t, None, rules)
    true = g.units()
    out["stock"] = [f"stock {S.NAME[s]}: game side {v['game']}, true {true.get(s, 0)}" for s, v in st.items() if v["game"] != true.get(s, 0)]
    w = I.wallet(tool.st, tool.interpret(), rules)[0]
    if w != g.wealth():
        out["stock"].append(f"gold {w}, true {g.wealth()}")
    return out


def parser():
    ap = argparse.ArgumentParser()
    a = ap.add_argument
    a("--seeds", type=int, default=20)
    a("--first", type=int, default=1)
    a("--days", type=int, default=4)
    a("--pcs", type=int, default=1)
    a("--grid", type=int, default=10)
    for f in ("bw", "mix", "uploads", "apart", "horde", "nogive", "noshop", "nomaint", "use", "bids", "shuffle", "literal", "trace", "midreload", "cuts", "stock"):
        a("--" + f, action="store_true")
    for f in ("hand", "handcraft", "stay", "forme", "split", "undo", "old", "keep", "back", "buyback", "inshop", "quick", "nohook", "blind", "live", "sumhand"):
        a("--" + f, type=float, default=0.0)
    a("--rule", action="append", default=[])
    a("--odds", action="append", default=[])
    a("--show", type=int, default=3)
    return ap


def main():
    opt = parser().parse_args()
    bad = crash = 0
    kinds: Counter = Counter()
    asked: Counter = Counter()
    stat: Counter = Counter()
    trades = evs = 0
    for s in range(opt.first, opt.first + opt.seeds):
        try:
            r = play(s, opt)
        except Exception as e:
            crash += 1
            kinds[f"crash {type(e).__name__}"] += 1
            if crash <= opt.show:
                print(f"-- seed {s} crashed: {e!r}")
                if opt.trace:
                    traceback.print_exc()
            continue
        trades += len(r["tool"].st.trades)
        evs += len(r["g"].truth)
        asked.update(r["tool"].asked)
        stat.update(r["stat"])
        ms = r["tool"].problems + r["diff"] + r["wrong"] + r["stock"]
        if ms:
            bad += 1
            kinds.update({m.split(":")[0].split(" ")[0] for m in ms})
            if bad <= opt.show:
                print(f"-- seed {s}")
                for m in r["tool"].problems[:4] + r["wrong"][:6] + r["diff"][:8] + r["stock"][:3]:
                    print("   ", m)
    print(f"{opt.seeds} runs x {opt.days} evenings, {trades} trades, {evs} events: {opt.seeds - bad - crash} exact, {bad} with differences, {crash} crashed")
    print("  ", dict(kinds), dict(asked), dict(stat))


if __name__ == "__main__":
    main()
