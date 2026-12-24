"""Two auctions of 10 at 30, one for 2 hours, one for 24. The sale of 6 was from the second; the first comes back whole."""
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from kit import *  # noqa
from cases import show

def o(r):
    s = S(); s.open(0); s.post(10, 10, 30, dur=1, ids=[7], dep=20); s.post(20, 10, 30, dur=3, ids=[8], dep=100); s.close(60)
    s.sold(6900, 6800, 6, 180)
    s.letter(7300, 7211, None, "expired", item=1, back=10)
    st = store(s, rules=r)
    res = I.interpret(st, KN, T0 + 7400, r)
    return [("auction", a.aid, "posted", a.units, "counted as still up", a.left) for a in res.auctions["P-1"]], "really: 0 and 4", [P(p) for p in res.proposals]
show("O2 a returned auction whose units a sale had taken", o)
