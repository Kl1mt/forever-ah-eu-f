"""An auction running before the addon was installed: 20 posted, 8 sold before the first look, their letter still on its way."""
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from kit import *  # noqa
from cases import show

def q(r):
    s = S(); s.open(0)
    s.add(5, "own", id=7, item=1, link=link(1), name="Cloth", qty=12, price=30, sold=0, left=80_000)
    s.add(5, "own", id=7, item=1, link=link(1), name="Cloth", qty=8, price=240, sold=1, left=1_800)
    s.close(60)
    s.sold(9000, 1805, 8, 240)
    st = store(s, rules=r)
    res = I.interpret(st, KN, T0 + 9100, r)
    return [(a.aid, "units", a.units, "left", a.left) for a in res.auctions["P-1"]], "really still up: 12"
show("Q auction from before the addon, partly sold", q)

def q2(r):
    s = S(); s.open(0)
    s.add(5, "own", id=7, item=1, link=link(1), name="Cloth", qty=8, price=240, sold=1, left=1_800)
    s.add(5, "own", id=7, item=1, link=link(1), name="Cloth", qty=12, price=30, sold=0, left=80_000)
    s.close(60)
    s.sold(9000, 1805, 8, 240)
    s.sold(20_000, 15_000, 12, 360)
    st = store(s, rules=r)
    res = I.interpret(st, KN, T0 + 20_100, r)
    return [(a.aid, "units", a.units, "left", a.left) for a in res.auctions["P-1"]], [(P(p), sorted(p.ask)) for p in res.proposals], res.notes
show("Q2 the same, then the other 12 are sold", q2)
