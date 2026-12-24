"""Two returns of one item in one second (20 and 12 units); the first computer saw only the 20."""
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from kit import *  # noqa

def run(goods):
    old = I.content
    if not goods:
        I.content = lambda r: old(r) if r.get("type") else (None, r.get("what"), r.get("name"))
    try:
        a = S(db="AAAA0001"); a.open(0)
        a.post(10, 20, 40, ids=[7], dep=900); a.post(20, 12, 40, ids=[8], dep=540); a.close(60)
        a.letter(DAY + 100, DAY + 21, None, "expired", item=1, back=20)
        b = S(db="BBBB0002", s=2 * DAY)
        b.letter(100, DAY + 21 - 2 * DAY + 0, None, "expired", item=1, back=12)
        b.rs[-1]["left"] = round(30 - (b.rs[-1]["seen"] - (T0 + DAY + 21)) / DAY, 5)
        b.letter(100, DAY + 21, None, "expired", item=1, back=20)
        b.rs[-1]["left"] = b.rs[-2]["left"]
        for r in b.rs: r["t"] = T0 + 2 * DAY + 100; r["seen"] = T0 + 2 * DAY + 100; r["left"] = round(30 - (2 * DAY + 100 - DAY - 21) / DAY, 5)
        st = store(a); put(st, b)
        return [P(p) for p in props(st)]
    finally:
        I.content = old
print("without the goods:", run(False))
print("with the goods:   ", run(True))
