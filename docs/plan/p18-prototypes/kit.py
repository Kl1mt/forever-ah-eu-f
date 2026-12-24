"""Small helpers to write records of a session by hand and to book them."""
from __future__ import annotations

import sys
from datetime import UTC, datetime

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import imp13 as I  # noqa: E402

from fah.ledger import core  # noqa: E402

T0 = int(datetime(2026, 12, 28, 18, 0, tzinfo=UTC).timestamp())  # a Monday, 19:00 in Paris
HOUR = 3600
DAY = I.DAY
NOW = T0 + 12 * DAY

KN = I.Known(
    sku={(1, ""): 1, (2, ""): 2, (3, ""): 3, (50, ""): 50, (9809, "12728"): 101, (9809, "12735"): 102, (4, ""): 4,
         (60, ""): 60, (5, ""): 5, (90, ""): 90, (91, ""): 91},
    commodity=frozenset({1, 2, 50, 4, 60, 5, 90}),
    names={"cloth": {1}, "leather": {2}, "bag": {3}, "thread": {50}, "scale": {4}, "stew": {60}, "bolt": {5},
           "tunic of agility": {101}, "tunic of healing": {102}, "potion": {90}, "sword": {91}},
    vendor_list={50: 10},
)
NAME = {1: "Cloth", 2: "Leather", 3: "Bag", 4: "Scale", 5: "Bolt", 50: "Thread", 60: "Stew", 90: "Potion", 91: "Sword"}


def link(item):
    return f"item:{item}::::::::29:1485:::::::"


class S:
    """One session of one character on one computer."""

    def __init__(self, db="AAAA0001", s=0, guid="P-1", faction="Alliance", prev=None, prev_n=None, **h):
        self.db, self.s, self.n = db, T0 + s, 0
        self.head = {"guid": guid, "name": guid, "faction": faction, "region": "EU", "mode": 15, "pvp": 0, "rp": 0,
                     "hc": 0, "locale": "enUS", "build": 1, "addon": "1.0", **h}
        if prev is not None:
            self.head |= {"prev": prev, "prev_n": prev_n or 0}
        self.rs: list[dict] = []
        self.st: dict = {}

    def add(self, t, k, **f):
        self.n += 1
        self.rs.append({"n": self.n, "s": self.s, "t": T0 + t, "k": k, **{a: b for a, b in f.items() if b is not None}})
        return f"{self.db}-{self.s}-{self.n}"

    def open(self, t=0, npc=8670, maps=(1453, 1415), **f):
        return self.add(t, "open", npc=npc, maps=None if maps is None else list(maps), gold=0, **f)

    def close(self, t):
        return self.add(t, "close")

    def buy(self, t, qty, total, item=1, ok=2):
        self.add(t, "buy", item=item, qty=qty)
        self.add(t, "quote", unit=total // qty, total=total)
        self.add(t + 1, "buy_yes", item=item, qty=qty)
        return self.add(t + ok, "buy_ok")

    def letter(self, seen, arr, type=None, what=None, item=None, count=None, bid=None, cut=None, dep=None, name=None,
               back=None, frm=None, attname=None, gold=None, slots=None):
        what = what or {"seller": "sold", "buyer": "won"}.get(type)
        name = name if name is not None else NAME.get(item)
        n = back if back is not None else (count if type == "buyer" else None)
        att = None
        if slots:
            att = [[item, link(item), q, attname or NAME.get(item)] for q in slots]
        elif n:
            att = [[item, link(item), n, attname or NAME.get(item)]]
        f = {"type": type, "what": what, "from": frm, "name": name, "count": count, "bid": bid, "cut": cut, "dep": dep,
             "gold": gold or 0, "seen": T0 + seen, "left": round(30 - (seen - arr) / DAY, 5), "att": att}
        return self.add(seen, "letter", **f)

    def won(self, seen, arr, count, bid, item=1, **f):
        return self.letter(seen, arr, "buyer", item=item, count=count, bid=bid, **f)

    def sold(self, seen, arr, count, bid, cut=None, item=1, **f):
        return self.letter(seen, arr, "seller", item=item, count=count, bid=bid, cut=bid * 5 // 100 if cut is None else cut, **f)

    def post(self, t, qty, unit, item=1, com=1, dur=3, dep=0, ids=(), named=True, name=None, k="post"):
        self.add(t, k, com=com or None, item=item, link=link(item), name=name or NAME[item], qty=qty, unit=unit, dur=dur, dep=dep)
        for i in ids:
            self.ok(t + 1, i, item if named else None, unit)

    def ok(self, t, aid, item=None, unit=None):
        f = {} if item is None else {"item": item, "link": link(item), "name": NAME[item], "unit": unit}
        return self.add(t, "post_ok", id=aid, **f)

    def own(self, t, aid, qty, price, left, item=1, sold=0):
        return self.add(t, "own", id=aid, sold=sold, item=item, link=link(item), name=NAME[item], qty=qty, price=price, left=left)

    def shop(self, t, rows, dur=60):
        """rows: [item, units, sell, price, pack]"""
        return self.add(t, "shop", **{"from": T0 + t - dur, "npc": 1, "rise": 0, "fall": 0,
                                      "rows": [[i, link(i), u, s, p, k] for i, u, s, p, k in rows]})

    def recipe(self, t, spell, item, makes, need):
        return self.add(t, "recipe", spell=spell, ability=spell + 1000, item=item, makes=makes, need=[list(x) for x in need])

    def cast(self, t, spell, made=None, item=None, back=None):
        r = self.add(t, "cast", spell=spell)
        if made:
            self.add(t, "made", item=item, link=link(item), qty=made, op=self.n, back=back)
        return r


def part(*ss: S, st=None) -> str:
    by: dict = {}
    for s in ss:
        by.setdefault(s.db, []).append(s)
    out = []
    for db, xs in by.items():
        states: dict = {}
        for x in xs:
            for p, v in x.st.items():
                states.setdefault(x.head["guid"], {})[p] = v
        out.append(I.encode_part({"f": 1, "a": "1.0", "db": db, "s": {str(x.s): x.head for x in xs},
                                  "r": [r for x in xs for r in x.rs], "st": states}))
    return "\n".join(out)


def put(st: I.Store, *ss: S, now=NOW, rules=None):
    return I.upload(st, part(*ss).encode(), now, rules)


def store(*ss: S, trades=(), now=NOW, rules=None) -> I.Store:
    st = I.Store()
    for t in trades:
        st.trades[t.trade_id] = t
    st.next_id = 1 + max([t.trade_id for t in trades], default=0)
    st.next_batch = 1 + max([t.batch or 0 for t in trades], default=0)
    if ss:
        put(st, *ss, now=now, rules=rules)
    return st


def tr(i, t, side, qty, total, *, h=111, sku=1, cut=0, **k):
    n = abs(qty)
    return core.Trade(i, datetime.fromtimestamp(T0 + t, UTC), h, sku, side, qty, (2 * total + n) // (2 * n), total, cut, **k)


def book(st, answers=None, rules=None, kn=KN, now=NOW, costs=None, only=None):
    """Books everything that is ticked, plus the answers."""
    rules = rules or I.Rules()
    res = I.interpret(st, kn, now, rules)
    a = {p.key: {"do": "book"} for p in res.proposals if p.ticked and (only is None or p.kind in only)}
    a.update(answers or {})
    return I.book(st, kn, now, res.rev, a, rules, costs)


def rows(st, *sides):
    return [(t.side, t.house_id, t.sku_id, t.qty, t.total, t.cut) for t in st.ledger() if not sides or t.side in sides]


def props(st, rules=None, kn=KN, now=NOW, *kinds):
    return [p for p in I.interpret(st, kn, now, rules or I.Rules()).proposals if not kinds or p.kind in kinds]


def P(p):
    w = p.rows[0] if p.rows else None
    return (p.kind, w and w.qty, w and w.total, w and w.house) if w else (p.kind, p.change)


def profits(st):
    return [r.profit for r in core.replay(st.trades.values()).realized]


def held(st):
    return {(p.house_id, p.sku_id): (p.qty, p.cost_basis) for p in core.replay(st.trades.values()).open_positions()}
