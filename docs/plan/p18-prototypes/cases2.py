"""More minimal cases. cases2.py"""
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from kit import *  # noqa
from cases import show
from fah.ledger import core
D = -3 * DAY

# K a won bid on Blackwater, its letter comes while the character stands at the home auction house, sender unknown
def k(r):
    s = S(); s.open(0, npc=15677, maps=(1434, 1415)); s.add(10, "bid", id=77, amount=12_000, item=9809, link="item:9809::::::::29:1485::1:1:12728:1:28:4512:::::", name="Tunic of Agility", buyout=20_000)
    s.add(11, "bid_ok", id=77) if False else None
    s.close(30); s.open(4000); s.buy(4010, 1, 24); s.close(4600)
    s.won(9000, 4300, 1, 12_000, item=9809, back=1); s.rs[-1]["att"][0][1] = "item:9809::::::::29:1485::1:1:12728:1:28:4512:::::"
    return [(P(p), sorted(p.ask)) for p in props(store(s, rules=r), r) if p.rows[0].sku == 101]
show("K bid on Blackwater, letter during a visit at home", k)

# L a post_ok that names an item no waiting post has
def l(r):
    s = S(); s.open(0); s.add(10, "post", com=0, item=3, link=link(3), name="Bag", qty=3, unit=5000, dur=3, dep=100)
    s.ok(11, 7, 3, 5000); s.ok(12, 8, 1, 30); s.ok(13, 9, 3, 5000); s.ok(14, 10, 3, 5000); s.close(20)
    st = store(s, rules=r)
    return [(a.aid, a.item, a.units, a.unit, a.dep) for a in I.interpret(st, KN, NOW, r).auctions["P-1"]]
show("L post_ok of another item", l)

# M deposit still out of an auction sold in part
def m(r):
    s = S(); s.open(0); s.post(10, 20, 2000, ids=[7], dep=900); s.close(60)
    s.sold(9000, 8000, 8, 16_000, dep=360)
    s.st = {"gold": {"t": T0 + 9000, "v": 100_000}, "mail": {"t": T0 + 9000, "gold": 0, "rows": []}}
    st = store(s, rules=r)
    out = {}
    for d in ("whole", "untouched", "share"):
        r2 = I.replace(r, dep_open=d); out[d] = I.wallet(st, I.interpret(st, KN, T0 + 9100, r2), r2)[0] - 100_000
    return out
show("M deposit out", m)

# N a state of the second computer that is older but uploaded later
def n(r):
    a = S(db="AAAA0001", s=DAY); a.close(5); a.st = {"gold": {"t": T0 + DAY + 100, "v": 500_000}}
    b = S(db="BBBB0002", s=0); b.close(5); b.st = {"gold": {"t": T0 + 100, "v": 100_000}}
    st = store(a, rules=r); put(st, b, rules=r)
    return I.wallet(st, I.interpret(st, KN, NOW, r), r)
show("N older state uploaded later", n)

# O expired letter with units that sales have taken from its auction: two of one price
def o(r):
    s = S(); s.open(0); s.post(10, 10, 30, ids=[7], dep=100); s.post(20, 10, 30, ids=[8], dep=100); s.close(60)
    s.sold(9000, 8000, 6, 180)                      # in truth from auction 8
    s.letter(DAY + 9000, DAY + 10, None, "expired", item=1, back=10)      # 7 came back whole
    st = store(s, rules=r)
    res = I.interpret(st, KN, T0 + DAY + 9100, r)
    return [(a.aid, a.units, a.left, a.returned) for a in res.auctions["P-1"]], "in truth 4 units are still out"
show("O units left after a return", o)

# P a Horde row by hand answers the house of an Alliance letter
def p_(r):
    s = S(); s.won(9000, 8000, 5, 500)
    st = store(s, trades=[tr(1, 8100, "buy", 5, 500, h=114)], rules=r)
    return [(P(p), p.hand, sorted(p.ask)) for p in props(st, r)]
show("P Horde row for an Alliance letter", p_)
