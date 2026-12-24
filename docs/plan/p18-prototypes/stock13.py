"""Section 5 in the middle of play: after every booking with nobody online, items that are never
gathered must show no difference between ledger and game. stock13.py [evening options]"""
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from collections import Counter
import evenings13 as E, game13 as G, imp13 as I, sim13 as S
opt = E.parser().parse_args(sys.argv[1:])
SKUS = {G.ITEMS[n].sku for n in ("Cloth", "Leather", "Dust", "Bolt", "Kit", "Gloves", "Bag")}
seen = Counter()
ex = []
orig = S.Tool.book
cur = {}
def book(self, policy=None, final=False):
    ok = orig(self, policy, final)
    if self.g.online is None and ok:
        res = self.interpret()
        st = I.stock(self.st, self.kn, self.g.t, res, self.rules)
        for s, v in st.items():
            if s in SKUS:
                seen["items"] += 1
                if v["diff"] is None: seen["open"] += 1
                elif v["diff"]:
                    seen["different"] += 1
                    if len(ex) < opt.show: ex.append((cur["seed"], self.g.t - G.T0, S.NAME[s], v))
                else: seen["equal"] += 1
        w, t = I.wallet(self.st, res, self.rules)
        seen["wallets"] += 1
    return ok
S.Tool.book = book
for s in range(opt.first, opt.first + opt.seeds):
    cur["seed"] = s
    E.play(s, opt)
print(dict(seen))
for e in ex: print("  ", e)
