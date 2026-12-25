"""The same records booked as played (many uploads) and in one go: are the ledgers equal?
split13.py [evening options]"""
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from collections import Counter, defaultdict
from fah.ledger import core
import evenings13 as E, game13 as G, imp13 as I, sim13 as S

def rows(trades, crafts=True):
    out = Counter()
    for t in trades:
        if not crafts and t.side in ("craft_in", "craft_out"): continue
        out[(int(t.ts.timestamp()) - G.T0, t.house_id, t.side, S.NAME.get(t.sku_id), t.qty, t.total, t.cut)] += 1
    return out

def sums(trades):
    d = defaultdict(lambda: [0, 0, 0])
    for t in trades:
        x = d[(t.side, S.NAME.get(t.sku_id))]
        x[0] += t.qty; x[1] += t.total; x[2] += t.cut
    led = core.replay(trades)
    prof = Counter()
    for l in led.realized: prof[S.NAME.get(l.sku_id)] += l.profit
    held = {(h, S.NAME.get(s)): p.qty for (h, s), p in led.positions.items() if p.qty}
    return {k: tuple(v) for k, v in d.items() if any(v)}, dict(prof), held

opt = E.parser().parse_args(sys.argv[1:])
same = bad = 0
kinds = Counter()
for s in range(opt.first, opt.first + opt.seeds):
    r = E.play(s, opt)
    tool = r["tool"]
    one = S.Tool(r["g"], rules=tool.rules)
    one.st.records = dict(tool.st.records)
    one.st.chars = {k: dict(v) for k, v in tool.st.chars.items()}
    for _ in range(4):
        if not one.interpret().proposals: break
        one.book(None, True)
    a, b = sums(tool.st.trades.values()), sums(one.st.trades.values())
    msgs = []
    for i, n in enumerate(("sums", "profit", "held")):
        for k in sorted(set(a[i]) | set(b[i]), key=str):
            if a[i].get(k) != b[i].get(k): msgs.append(f"{n} {k}: many uploads {a[i].get(k)}, one upload {b[i].get(k)}")
    if msgs or one.problems:
        bad += 1
        kinds.update({(m.split(" ")[0], m.split("'")[1] if "'" in m else "") for m in msgs})
        if bad <= opt.show:
            print("-- seed", s, one.problems[:2])
            for m in msgs[:12]: print("   ", m)
    else:
        same += 1
print(f"{opt.seeds} runs: {same} the same, {bad} different", dict(kinds))
