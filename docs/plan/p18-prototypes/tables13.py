"""Every table and worked example of spec 13 sections 1 to 5, run against the prototype."""
from __future__ import annotations

import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import kit as K  # noqa: E402
from kit import DAY, HOUR, KN, NOW, T0, I, P, S, book, held, link, part, profits, props, put, rows, store, tr  # noqa: E402

from fah.strategy import fees  # noqa: E402

FAILS: list[str] = []
N = 0


def eq(name, got, want):
    global N
    N += 1
    if got != want:
        FAILS.append(f"{name}: got {got!r}, want {want!r}")


def refuse(name, body, want):
    try:
        I.read_upload(body, NOW)
        eq(name, "accepted", want)
    except I.BadUpload as e:
        eq(name, str(e), want)


R = I.Rules()
# ------------------------------------------------------------------ section 1
s = S()
s.close(1)
good = part(s)
refuse("1 no part", b"hello", "no data of the addon found")
eq("1 one part", len(I.read_upload(good.encode(), NOW).records), 2)  # header and one record
eq("1 damaged", I.read_upload(("x" + good[:-8] + "AAAAAAA=" + '"\n"' + good).encode(), NOW).damaged, 1)
refuse("1 newer", I.encode_part({"f": 2, "db": "x", "r": []}).encode(), "this file comes from a newer version of the addon")
eq("1 older", I.read_upload(I.encode_part({"f": 0, "db": "x", "s": {}, "r": []}).encode(), NOW).damaged, 0)
refuse("1 bytes", b"x" * 5_000_001, "too large")
refuse("1 parts", ("\n".join([good] * 401)).encode(), "too many parts")


def limits(**f):
    x = S()
    f = {"t": 0, "k": "buy", **f}
    x.add(f.pop("t"), f.pop("k"), **f)
    return I.read_upload(part(x).encode(), NOW).skipped


eq("1 units 1", limits(item=1, qty=1), 0)
eq("1 units 0", limits(item=1, qty=0), 1)
eq("1 units 10M", limits(item=1, qty=10_000_000), 0)
eq("1 units 10M+1", limits(item=1, qty=10_000_001), 1)
eq("1 decimal", limits(item=1, qty=1.5), 1)
eq("1 text", limits(k="error", where="x", text="y" * 301), 1)
eq("1 NUL", limits(k="error", where="x", text="a\0b"), 1)
eq("1 kind", limits(k="dance"), 1)
eq("1 time before", limits(t=I.T_MIN - T0 - 1, k="close"), 1)
eq("1 time after", limits(t=NOW - T0 + 601, k="close"), 1)
eq("1 time ok", limits(t=NOW - T0 + 600, k="close"), 0)
x = S()
x.shop(100, [[1, 0, 33, 0, 0], [2, -5, 75, 0, 0]])
rd = I.read_upload(part(x).encode(), NOW)
eq("1 shop rows", [(r["rid"], r["k"], r.get("from")) for r in rd.records if r["k"] == "shop"],
   [(f"{x.db}-{x.s}-1-1", "shop", T0 + 40), (f"{x.db}-{x.s}-1-2", "shop", T0 + 40)])
half = I.PART.findall(good.encode())  # a half surrogate pair
import base64, zlib  # noqa: E401, E402

raw = b'{"f":1,"db":"A","s":{},"r":[{"s":1,"n":1,"t":%d,"k":"error","where":"\\ud800","text":"x"}]}' % T0
eq("1 surrogate", I.read_upload(b"FAHT1!" + base64.b64encode(zlib.compress(raw)), NOW).skipped, 1)
st = store(s)
s2 = S()
s2.add(1, "end")
eq("1 content differs", put(st, s2), {"new": 0, "known": 1, "changed": 1, "old": 0, "skipped": 0, "damaged": 0})
eq("1 first stays", st.records[f"{s.db}-{s.s}-1"]["k"], "close")
eq("1 too old", put(I.Store(), s, now=NOW + 80 * DAY)["old"], 2)

# ------------------------------------------------------------------ section 2
off, on, no = 0, 1, None
for i, (reg, fl, mode, want) in enumerate([
    ("EU", (off, off, off), 15, "accepted"), ("EU", (off, off, off), None, "accepted"), ("EU", (no, no, no), 15, "accepted"),
    ("EU", (on, off, off), 14, "refused"), ("EU", (off, off, on), 15, "refused"), ("US", (off, off, off), 15, "refused"),
    ("EU", (no, no, no), None, "off"),
], 1):
    f = [None if v is None else bool(v) for v in fl]
    eq(f"2 market {i}", I.market(reg, *f, mode), want)
for maps, npc, home, want in [((1453, 1415), 8670, 111, 111), ((1434, 1415), 15677, 111, 117), ((1434, 1415), 99999, 114, 117),
                              ((1454, 1414), 99999, 114, 114), ((1455, 1415), 99999, 111, 111), (None, 99999, 111, None)]:
    eq(f"2 visit {maps} {npc}", I.house_of_visit(maps, npc, home), want)


def hl(bid, cut, frm=None):
    return I.house_of_letter({"type": "seller", "bid": bid, "cut": cut, "from": frm}, 111)


eq("2 cuts", [hl(100_000, 5_000), hl(100_000, 15_000), hl(12, 1), hl(6, 0)], [111, 117, 117, None])
eq("2 sender", [hl(6, 0, n) for n in ("Alliance Auction House", "Somebody")], [111, None])
for ln, item, key in (("item:9809::::::::29:1485::1:1:12728:1:28:4512:::::", 9809, "12728"), ("item:2589::::::::29:1485:::::::", 2589, ""),
                      ("item:9809::::::::29:1485::1:2:12735:3524::::", 9809, "12735"), ("item:9809::::::::29:1485::1:2:12735:12001::::", 9809, "12001.12735")):
    eq(f"2 link {ln}", I.parse_link(ln), (item, key))

# ------------------------------------------------------------------ 3.1


def live(*recs):
    x = S()
    x.open(0)
    for i, (k, f) in enumerate(recs):
        x.add(10 + i, k, **f)
    return [(p.rows[0].qty, p.rows[0].total, p.rows[0].house) for p in props(store(x), R, KN, NOW, "purchase")]


buy = lambda q: ("buy", {"item": 1, "qty": q})  # noqa: E731
yes = lambda q: ("buy_yes", {"item": 1, "qty": q})  # noqa: E731
quote = lambda t, q=1: ("quote", {"unit": t // q, "total": t})  # noqa: E731
OK, NO = ("buy_ok", {}), ("buy_no", {})
bag = {"item": 3, "link": link(3), "name": "Bag"}
eq("3.1 a", live(buy(10), quote(9590, 10), yes(10), OK), [(10, 9590, 111)])
eq("3.1 a unit", props(store(*[(lambda z: (z.open(0), z.buy(5, 10, 9590), z)[-1])(S())]))[0].rows[0].trade(1, {}).unit_price, 959)
eq("3.1 b", live(buy(10), yes(10), quote(9590, 10), OK), [(10, 9590, 111)])
eq("3.1 c", live(buy(10), quote(9590), buy(5), quote(4700), yes(5), OK), [(5, 4700, 111)])
eq("3.1 d", live(buy(10), quote(9590), yes(10), buy(5), ("quote_no", {}), OK), [(10, 9590, 111)])
eq("3.1 e", live(buy(20), quote(19200)), [])
eq("3.1 f", live(buy(10), quote(9590), yes(10), NO), [])
eq("3.1 g", live(("bid", {"id": 77, "amount": 12000, "buyout": 12000, **bag}), ("bid_ok", {"id": 77})), [(1, 12000, 111)])
eq("3.1 h", live(("bid", {"id": 77, "amount": 5000, "buyout": 12000, **bag})), [])
x = S(); x.open(0); x.add(5, "buy", item=1, qty=10); x.add(6, "quote", unit=959, total=9590); x.add(7, "buy_yes", item=1, qty=10); x.add(38, "buy_ok")  # noqa: E702
eq("3.1 no answer in 30 s", props(store(x)), [])

# ------------------------------------------------------------------ 3.2


def with_letters(lives, letters, at=100):
    x = S()
    x.open(0)
    for i, (q, t) in enumerate(lives):
        x.buy(at + 10 * i, q, t)
    for i, (q, t) in enumerate(letters):
        x.won(400, at + 5 + i, q, t)
    return [(p.rows[0].qty, p.rows[0].total) for p in props(store(x), R, KN, NOW, "purchase")]


eq("3.2 a", with_letters([(480, 48000)], [(320, 32000), (160, 16000)]), [(480, 48000)])
eq("3.2 b", with_letters([(480, 48000)], [(320, 32000)]), [(480, 48000)])
eq("3.2 c", with_letters([(10, 9590)], [(10, 9600)]), [(10, 9600)])
eq("3.2 d", with_letters([(10, 9590), (5, 4700)], [(10, 9590), (5, 4700)]), [(10, 9590), (5, 4700)])
eq("3.2 e", with_letters([(10, 9590), (5, 4700)], [(5, 4710)]), [(10, 9590), (5, 4710)])
x = S(); x.open(0); x.won(400, 100, 1, 5000, item=3)  # noqa: E702
eq("3.2 f", [P(p) for p in props(store(x))], [("purchase", 1, 5000, 111)])
# later news: booked live, the letter names another total
x = S(); x.open(0); x.buy(100, 10, 9590); st = store(x); book(st)  # noqa: E702
x.won(400, 103, 10, 9600); put(st, x)  # noqa: E702
eq("3.2 later news", [P(p) for p in props(st)], [("correction", [(1, 0, 10)])])
book(st)
eq("3.2 corrected", rows(st), [("buy", 111, 1, 10, 9600, 0)])
eq("3.2 then nothing", props(st), [])
# the user had edited the row to 8 units: the rest stays
x = S(); x.open(0); x.buy(100, 10, 9590); st = store(x); book(st)  # noqa: E702
from dataclasses import replace  # noqa: E402

st.trades[1] = replace(st.trades[1], qty=8, total=7000)
x.won(400, 103, 10, 9600); put(st, x); book(st)  # noqa: E702
eq("3.2 keeps an edit", rows(st), [("buy", 111, 1, 8, 7010, 0)])
# wrong text
x = S(); x.open(0); x.post(5, 20, 2000, dep=900, ids=[7]); x.close(9)  # noqa: E702
x.letter(DAY + 100, DAY + 6, "buyer", item=1, count=1, bid=50, name="Leather", back=20, attname="Cloth")
eq("3.2 wrong text", [P(p) for p in props(store(x))], [("lost", 20, 900, 111)])

# ------------------------------------------------------------------ 3.3
x = S(); x.open(0)  # noqa: E702
x.post(5, 5, 100_000, item=3, com=0, ids=[1, 2]); x.close(9); x.open(30); x.post(31, 3, 90_000, item=3, com=0, ids=[3, 4, 5])  # noqa: E702
aucs = lambda st: [(a.aid, a.units, a.unit, a.dep) for a in I.interpret(st, KN, NOW).auctions["P-1"]]  # noqa: E731
eq("3.3 a", aucs(store(x)), [(1, 1, 100_000, 0), (2, 1, 100_000, 0), (3, 1, 90_000, 0), (4, 1, 90_000, 0), (5, 1, 90_000, 0)])
x = S(); x.open(0); x.post(5, 20, 2000, ids=[7], dep=900); x.close(9); x.open(4000); x.own(4002, 7, 8, 16000, 1000, sold=1)  # noqa: E702
eq("3.3 b", aucs(store(x)), [(7, 20, 2000, 900)])
x = S(); x.open(0); x.own(2, 9, 12, 514, 3 * HOUR)  # noqa: E702
eq("3.3 c", aucs(store(x)), [(9, 12, 514, None)])
x = S(); x.open(0); x.post(5, 20, 2000, dep=900); x.add(6, "post_ask"); x.close(9)  # noqa: E702
x.open(20); x.post(21, 10, 500, dep=1); x.ok(22, 8)  # noqa: E702
eq("3.3 warning without yes", aucs(store(x)), [(8, 10, 500, 1)])
x = S(); x.open(0); x.add(4, "post_ask"); x.post(5, 20, 2000, dep=900); x.post(30, 20, 2000, dep=900, k="post_yes"); x.ok(31, 7)  # noqa: E702
eq("3.3 warning and yes", aucs(store(x)), [(7, 20, 2000, 900)])
x = S(); x.open(0); x.post(5, 20, 2000, dep=900); x.post(6, 10, 500, item=2, dep=7); x.ok(7, 8, 2, 500); x.ok(8, 7, 1, 2000)  # noqa: E702
eq("3.3 mixed up answers", [(a.aid, a.item, a.units, a.dep) for a in I.interpret(store(x), KN, NOW).auctions["P-1"]], [(8, 2, 10, 7), (7, 1, 20, 900)])
x = S(); x.open(0); x.post(5, 20, 2000, dep=900); x.post(6, 10, 500, item=2, dep=7); x.ok(7, 8); x.ok(8, 7)  # noqa: E702
x.own(9, 8, 10, 500, DAY, item=2); x.own(9, 7, 20, 2000, DAY, item=1)  # noqa: E702
eq("3.3 corrected by own", [(a.aid, a.item, a.units, a.dep) for a in I.interpret(store(x), KN, NOW).auctions["P-1"]], [(8, 2, 10, 7), (7, 1, 20, 900)])

# ------------------------------------------------------------------ 3.4
eq("3.4 deposit", fees.deposit(75, 20, 1440, 1), 900)
eq("3.4 deposit back", I.core.share(900, 8, 20), 360)
x = S(); x.open(0); x.post(5, 20, 2000, dep=900, ids=[7]); x.close(9)  # noqa: E702
x.sold(9000, 5000, 8, 16000, 800, dep=360, gold=15560)
st = store(x)
book(st)
eq("3.4 a", rows(st, "sell"), [("sell", 111, 1, 8, 16000, 800)])
eq("3.4 in the letter", 16000 + 360 - 800, 15560)
x = S(); x.open(0); x.post(5, 20, 2000, dep=900, ids=[7]); x.close(9)  # noqa: E702
d = 3 * DAY
x.open(d, npc=15677, maps=(1434, 1415)); x.post(d + 5, 20, 2000, dep=4500, ids=[8]); x.close(d + 9)  # noqa: E702
x.sold(d + 9000, d + 5000, 8, 16000, 0, frm="somebody")
eq("3.4 b", [(P(p), p.ask) for p in props(store(x), R, KN, NOW, "sale")], [(("sale", 8, 16000, 117), set())])
eq("3.4 cuts", [fees.cut(33, 500) * 3, fees.cut(99, 500)], [3, 4])

# ------------------------------------------------------------------ 3.5
eq("3.5 lost", [d - I.core.share(d, n - b, n) for d, n, b in ((900, 20, 12), (17, 7, 3), (2700, 20, 20))], [540, 7, 2700])


def back(units, dep, n, sold=0, com=1, item=1):
    x = S()
    x.open(0)
    x.post(5, units, 2000, dep=dep, ids=[7], item=item, com=com)
    x.close(9)
    if sold:
        x.sold(5000, 4000, sold, sold * 2000)
    x.letter(DAY + 100, DAY + 6, what="expired", item=item, back=n)
    return [P(p) for p in props(store(x), R, KN, NOW, "lost")]


eq("3.5 a", back(20, 900, 12, 8), [("lost", 12, 540, 111)])
eq("3.5 b", back(7, 17, 3, 4), [("lost", 3, 7, 111)])
eq("3.5 c", back(20, 2700, 20), [("lost", 20, 2700, 111)])
x = S(); x.open(0); x.letter(500, 400, what="expired", item=1, back=5)  # noqa: E702
res = I.interpret(store(x), KN, NOW)
eq("3.5 d", (res.proposals, [n[0] for n in res.notes]), ([], ["deposit not known"]))
x = S(); x.open(-2 * DAY - HOUR); x.post(-2 * DAY - HOUR + 5, 20, 2000, dep=300, ids=[6]); x.close(-2 * DAY)  # noqa: E702
x.open(DAY); x.post(DAY, 20, 2000, dep=900, ids=[7]); x.close(DAY + 9)  # noqa: E702
x.letter(2 * DAY, DAY + 10 * HOUR, what="expired", item=1, back=20)
eq("3.5 e", [P(p) for p in props(store(x), R, KN, NOW, "lost")], [("lost", 20, 900, 111)])
x = S(); x.open(0); x.post(5, 1, 2000, dep=50, ids=[1], item=3, com=0); x.post(30, 1, 2000, dep=60, ids=[2], item=3, com=0)  # noqa: E702
x.add(99, "cancel", id=1); x.add(100, "gone", id=1); x.letter(500, 100, what="cancelled", item=3, back=1)  # noqa: E702
x.add(200, "cancel", id=2); x.add(201, "gone", id=2); x.letter(500, 201, what="cancelled", item=3, back=1)  # noqa: E702
st = store(x, trades=[tr(1, -HOUR, "buy", 2, 100, sku=3, strategy="dip")])
book(st)
eq("3.5 one row", [(t.qty, t.total, t.strategy, int(t.ts.timestamp()) - T0) for t in st.ledger() if t.side == "deposit_lost"], [(2, 110, "dip", 201)])

# ------------------------------------------------------------------ 3.6


def craft(fn):
    x = S()
    fn(x)
    return [[(w.side, w.sku, w.qty) for w in p.rows] for p in props(store(x), R, KN, NOW, "craft")]


def kits(x):
    x.recipe(0, 904, 4, 2, [[2, 5]])
    for i in range(3):
        x.cast(3 + 3 * i, 904, 2, 4)


eq("3.6 a", craft(kits), [[("craft_in", 2, 15), ("craft_out", 4, 6)]])
eq("3.6 b", craft(lambda x: (x.recipe(0, 901, 5, 1, [[1, 2]]), [x.cast(3 + 3 * i, 901) for i in range(3)])), [[("craft_in", 1, 6), ("craft_out", 5, 3)]])


def bolts(x):
    x.recipe(0, 901, 5, 1, [[1, 2]])
    for i in range(3):
        x.cast(3 + i, 901, 1, 5)
    x.recipe(9, 902, 3, 1, [[5, 3], [50, 1]])
    x.cast(10, 902, 1, 3)
    x.cast(13, 901, 1, 5)


eq("3.6 c", craft(bolts), [[("craft_in", 1, 6), ("craft_out", 5, 3)], [("craft_in", 5, 3), ("craft_in", 50, 1), ("craft_out", 3, 1)], [("craft_in", 1, 2), ("craft_out", 5, 1)]])
x = S(); x.recipe(0, 901, 5, 1, [[1, 2]]); [x.cast(3 + i, 901, 1, 5) for i in range(3)]  # noqa: E702
st = store(x); book(st)  # noqa: E702
[x.cast(60 + i, 901, 1, 5) for i in range(2)]
put(st, x)
eq("3.6 d", [[(w.side, w.sku, w.qty) for w in p.rows] for p in props(st)], [[("craft_in", 1, 4), ("craft_out", 5, 2)]])
eq("3.6 no product", craft(lambda x: (x.recipe(0, 7421, None, 1, [[1, 2]]), x.cast(3, 7421))), [])
eq("3.6 another item", craft(lambda x: (x.recipe(0, 901, 5, 1, [[1, 2]]), x.cast(3, 901, 1, 4))), [])
eq("3.6 all given back", craft(lambda x: (x.recipe(0, 901, 5, 1, [[1, 2]]), x.cast(3, 901, 1, 5, back=[[1, 2]]))), [])

# ------------------------------------------------------------------ 3.7


def shop(*steps, trades=()):
    x = S()
    for f in steps:
        f(x)
    return store(x, trades=trades)


st = shop(lambda x: x.shop(100, [[1, -300, 33, 0, 0]]), trades=[tr(1, 0, "buy", 300, 3000)])
book(st)
eq("3.7 a", rows(st, "vendor_sell"), [("vendor_sell", 111, 1, 300, 9900, 0)])


def threads(x):
    x.recipe(30, 903, 91, 1, [[2, 2], [50, 5]])
    for i in range(3):
        x.cast(50 + 3 * i, 903, 1, 91)
    x.shop(100, [[50, 5, 0, 10, 1], [2, -6, 0, 0, 0], [91, 3, 0, 0, 0]])


st = shop(threads)
eq("3.7 b", [(b.sku, b.units, b.total, b.t - T0) for b in I.interpret(st, KN, NOW).shop_buys], [(50, 20, 200, 40)])
st = shop(lambda x: x.shop(100, [[90, -1, 0, 0, 0]]))
eq("3.7 c", (props(st), [n[0] for n in I.interpret(st, KN, NOW).notes]), ([], ["left the bags at a merchant without a price"]))
st = shop(lambda x: x.shop(-DAY, [[4, -2, 40, 0, 0]]), lambda x: x.shop(100, [[4, 3, 0, 0, 0]]), trades=[tr(1, -2 * DAY, "buy", 9, 90, sku=4)])
eq("3.7 d", [(P(p)[:3]) for p in props(st)], [("merchant", 2, 80)])
st = shop(lambda x: x.shop(100, [[91, -1, 5000, 0, 0]]), lambda x: x.shop(300, [[91, 1, 5000, 0, 0]]), trades=[tr(1, 0, "buy", 1, 400, sku=91)])
eq("3.7 e", props(st), [])
st = shop(lambda x: x.shop(100, [[4, -10, 25, 0, 0]]), trades=[tr(1, 0, "buy", 6, 60, sku=4)])
book(st)
eq("3.7 six held", rows(st, "vendor_sell"), [("vendor_sell", 111, 4, 6, 150, 0)])
st = shop(lambda x: x.shop(100, [[4, -10, 25, 0, 0]]))
book(st)
eq("3.7 none held", (rows(st), st.decision), ([], {}))

# ------------------------------------------------------------------ 3.8
x = S(); x.open(0); x.sold(HOUR, HOUR, 12, 2400, 120)  # noqa: E702
st = store(x, trades=[tr(1, 0, "buy", 5, 500), tr(2, 60, "buy", 4, 360, h=117)])
book(st)
eq("3.8 a rows", [(t.side, t.house_id, t.qty, t.total, t.source, int(t.ts.timestamp()) - T0) for t in st.ledger()[2:]],
   [("move", 117, 4, 0, "addon-fill", HOUR - 1), ("adjust", 111, 3, 0, "addon-fill", HOUR - 1), ("sell", 111, 12, 2400, "addon", HOUR)])
eq("3.8 a", profits(st), [450, 400, 570])
x = S(); x.recipe(0, 901, 5, 2, [[1, 20]]); x.cast(100, 901, 2, 5)  # noqa: E702
st = store(x, trades=[tr(1, 0, "buy", 12, 2400)])
book(st)
eq("3.8 b", (rows(st, "adjust"), held(st)), ([("adjust", 111, 1, 8, 0, 0)], {(111, 5): (2, 2400)}))
x = S(); x.open(0); x.buy(50, 10, 15000); x.sold(9000, 5000, 10, 20000, 1000)  # noqa: E702
st = store(x)
r1 = I.interpret(st, KN, NOW)
I.book(st, KN, NOW, r1.rev, {p.key: {"do": "book"} for p in r1.proposals if p.kind == "sale"})
eq("3.8 c first", rows(st), [("adjust", 111, 1, 10, 0, 0), ("sell", 111, 1, 10, 20000, 1000)])
book(st)
eq("3.8 c", (held(st), profits(st)), ({}, [4000]))
x = S(guid="P-2", faction="Horde"); x.open(0, npc=99999, maps=(1454, 1414)); x.sold(9000, 5000, 10, 15000, 750)  # noqa: E702
st = store(x, trades=[tr(1, 0, "buy", 10, 1000)])
book(st)
eq("3.8 d", (held(st), profits(st)), ({(111, 1): (10, 1000)}, [14250]))
g = 10_000
x = S(); x.open(0); x.sold(9000, 5000, 200, 50 * g, 25_000)  # noqa: E702
st = store(x)
book(st)
eq("3.8 e", profits(st), [475_000])
st = store(x)
book(st, costs={(111, 1): 2000})
eq("3.8 e cost", (profits(st), [t.source for t in st.ledger()]), ([75_000], ["form", "addon"]))
# a guess with a typed cost stays; a list price for a craft
x = S(); x.recipe(0, 901, 5, 1, [[50, 3]]); x.cast(100, 901, 1, 5)  # noqa: E702
st = store(x)
book(st)
eq("3.8 list price", [(t.side, t.qty, t.total, t.note, t.source) for t in st.ledger()][0], ("buy", 3, 30, "vendor reagent", "addon-fill"))
# goods of a merchant: whole, at their own time
x = S(); x.shop(0, [[50, 20, 0, 10, 1]]); x.recipe(90, 901, 5, 1, [[50, 3]]); x.cast(100, 901, 1, 5)  # noqa: E702
st = store(x)
book(st)
eq("3.8 merchant", ([(t.side, t.qty, t.total, t.source, int(t.ts.timestamp()) - T0) for t in st.ledger()][0], held(st)),
   (("buy", 20, 200, "addon", -60), {(111, 50): (17, 170), (111, 5): (1, 30)}))

# ------------------------------------------------------------------ 3.9
x = S(); x.open(0); x.buy(100, 7, 6650); x.buy(140, 3, 2940)  # noqa: E702
st = store(x, trades=[tr(1, 30, "buy", 10, 10_000, opp_id=77, strategy="dip", note="plan")])
eq("3.9 found", [(P(p), p.hand, p.hand_how, p.ticked) for p in props(st)], [(("purchase", 10, 9590, 111), [1], "several proposals", True)])
book(st)
t1 = st.trades[1]
eq("3.9 a", (t1.qty, t1.total, t1.unit_price, t1.opp_id, t1.note, len(st.trades)), (10, 9590, 959, 77, "plan", 1))
x = S(); x.open(0); x.post(5, 20, 100, ids=[5]); x.sold(2 * DAY, 9000, 20, 2000, 100)  # noqa: E702
st = store(x, trades=[tr(9, -HOUR, "buy", 20, 200), tr(1, 2 * DAY + 60, "sell", 8, 800, cut=40), tr(2, 2 * DAY + 90, "sell", 12, 1200, cut=60)])
book(st)
eq("3.9 rows for one letter", (rows(st, "sell"), sorted({int(t.ts.timestamp()) - T0 for t in st.ledger() if t.side == "sell"})),
   ([("sell", 111, 1, 8, 800, 40), ("sell", 111, 1, 12, 1200, 60)], [9000]))
x = S(); x.open(0); x.buy(100, 10, 9590)  # noqa: E702
st = store(x, trades=[tr(1, 120, "buy", 12, 12_000)])
p = props(st)[0]
eq("3.9 do not fit", (p.hand, p.ticked, p.ask), ([1], False, {"hand"}))
book(st, {p.key: {"do": "book", "hand": "take"}})
eq("3.9 take", rows(st), [("buy", 111, 1, 10, 9590, 0)])
st = store(x, trades=[tr(1, 120, "buy", 12, 12_000)])
book(st, {p.key: {"do": "book", "hand": "mine"}})
eq("3.9 mine", (rows(st), props(st)), ([("buy", 111, 1, 12, 12_000, 0)], []))
st = store(x, trades=[tr(1, 120, "buy", 12, 12_000)])
book(st, {p.key: {"do": "book", "hand": "both"}})
eq("3.9 both", rows(st), [("buy", 111, 1, 10, 9590, 0), ("buy", 111, 1, 12, 12_000, 0)])
st = store(x, trades=[tr(1, 120, "buy", 12, 12_000), tr(2, 120, "move", 12, 0, to_house=117)])
book(st, {p.key: {"do": "book", "hand": "take"}})
eq("3.9 move", rows(st), [("buy", 111, 1, 10, 9590, 0), ("move", 111, 1, 10, 0, 0)])
x = S(); kits(x)  # noqa: E702
st = store(x, trades=[tr(1, -9, "buy", 15, 150, sku=2), tr(2, 300, "craft_in", 15, 0, sku=2, batch=1), tr(3, 300, "craft_out", 6, 0, sku=4, batch=1)])
eq("3.9 craft", [(p.hand, p.hand_how, p.ticked) for p in props(st)], [([3], "craft", True)])
book(st)
eq("3.9 craft mine", (len(st.trades), props(st)), (3, []))

# ------------------------------------------------------------------ section 4, the table


def evening(db="AAAA0001", s=0):
    x = S(db=db, s=s)
    x.open(1)
    x.buy(100, 10, 9590)
    x.post(200, 10, 2000, dep=90, ids=[5])
    x.close(210)
    x.sold(9000, 5000, 4, 8000, 400)
    return x


x = evening()
st = store(x)
r1 = I.interpret(st, KN, NOW)
eq("4 same file twice", (put(st, x)["new"], I.interpret(st, KN, NOW).rev == r1.rev), (0, True))
book(st)
put(st, x)
eq("4 book, same file", props(st), [])
tid = next(t.trade_id for t in st.ledger() if t.side == "buy")
save = I.snapshot(st)
sale = next(t.trade_id for t in st.ledger() if t.side == "sell")
del st.trades[sale]
st.links.pop(sale)
put(st, x)
eq("4 deleted", (props(st), len(I.not_booked(st))), ([], 1))
I.put_back(st, I.not_booked(st))
eq("4 put back", [p.kind for p in props(st)], ["sale"])
I.restore(st, save)
st.trades[tid] = replace(st.trades[tid], total=9000, unit_price=900)
put(st, x)
eq("4 edited", (props(st), st.trades[tid].total), ([], 9000))
x.open(9099)
x.buy(9100, 5, 500)
put(st, x)
r1 = I.interpret(st, KN, NOW)
I.book(st, KN, NOW, r1.rev, {r1.proposals[0].key: {"do": "leave"}})
eq("4 left", (props(st), rows(st, "buy")), ([], [("buy", 111, 1, 10, 9000, 0)]))
I.delete_data(st)
put(st, x)
eq("4 deleted data", [P(p) for p in props(st)], [("purchase", 5, 500, 111)])


def eqs(*xs, n=None):
    return [(p.rows[0].qty, p.rows[0].total) for p in props(store(*xs), R, KN, NOW, "sale")]


a = S("AAAA0001", 0); b = S("BBBB0002", 40_000)  # noqa: E702
for x in (a, b):
    x.sold(9000 if x is a else 41_000, 5000, 4, 8000)
    x.sold(9000 if x is a else 41_000, 5003, 4, 8000)
eq("4 two computers", eqs(a, b), [(4, 8000)] * 2)
b.sold(41_000, 5006, 4, 8000)
eq("4 the second saw three", eqs(a, b), [(4, 8000)] * 3)
a = S("AAAA0001", 0); b = S("BBBB0002", 40_000)  # noqa: E702
a.sold(9000, 5000, 4, 8000); b.sold(41_000, 5040, 4, 8000)  # noqa: E702
eq("4 forty seconds apart", eqs(a, b), [(4, 8000)] * 2)
a0 = S("AAAA0001", 0)
a0.sold(9000, 4000, 1, 7)
a1 = S("AAAA0001", 40_000, prev=T0, prev_n=1)
for i in range(3):
    a1.sold(41_000, 5000 + 3 * i, 4, 8000)
a2 = S("AAAA0001", 80_000, prev=T0, prev_n=1)  # the older file does not know the session at 40,000
for i in range(3):
    a2.sold(81_000, 5000 + 3 * i, 4, 8000)
eq("4 older file", eqs(a0, a1, a2), [(1, 7)] + [(4, 8000)] * 3)
a = S("AAAA0001", 0); b = S("BBBB0002", 40_000)  # noqa: E702
rid = a.sold(9000, 5000, 4, 8000)
a.add(9010, "taken", of="-".join(rid.split("-")[1:]))
b.sold(41_000, 5004, 4, 8000)
eq("4 taken before", eqs(a, b), [(4, 8000)] * 2)
# undo
x = evening()
st = store(x, trades=[tr(1, 150, "buy", 10, 9_000, note="mine")])
book(st)
eq("4 before undo", (rows(st), st.trades[1].note), ([("buy", 111, 1, 10, 9590, 0), ("sell", 111, 1, 4, 8000, 400)], "mine"))
I.undo(st, KN, NOW, 1)
eq("4 undo", (rows(st), st.links, st.decision, st.trades[1].ts.timestamp()), ([("buy", 111, 1, 10, 9000, 0)], {}, {}, T0 + 150))
book(st)
eq("4 booked again", rows(st), [("buy", 111, 1, 10, 9590, 0), ("sell", 111, 1, 4, 8000, 400)])
try:
    I.book(st, KN, NOW, "other", {})
    eq("4 rev", "accepted", "409")
except I.Conflict:
    eq("4 rev", "409", "409")

# ------------------------------------------------------------------ section 5


def look(x, t, bags=(), bank=(), mail=(), gold=0, purse=None):
    f = lambda rs: [[i, link(i), q] for i, q in rs]  # noqa: E731
    x.st["bags"] = {"t": T0 + t, "rows": f(bags)}
    if bank is not None:
        x.st["bank"] = {"t": T0 + t, "rows": f(bank)}
    x.st["mail"] = {"t": T0 + t, "rows": f(mail), "gold": gold, "more": 0}
    if purse is not None:
        x.st["gold"] = {"t": T0 + t, "v": purse}


x = S(); x.open(0); x.close(5); look(x, 10, bags=[(1, 12)], bank=[(1, 5)], mail=[(1, 10)])  # noqa: E702
st = store(x, trades=[tr(1, 0, "buy", 30, 300), tr(2, 0, "buy", 10, 100, h=117)])
eq("5 a", I.stock(st, KN, NOW)[1], {"ledger": 40, "game": 27, "diff": 13})
x = S(); look(x, 10, bags=[(1, 20)]); x.open(20); x.post(30, 20, 100, ids=[5]); look(x, 40); x.add(41, "end")  # noqa: E702
st = store(x, trades=[tr(1, 0, "buy", 20, 200)])
eq("5 b", I.stock(st, KN, NOW)[1]["diff"], 0)
x = S(); x.open(0); x.buy(5, 10, 100); look(x, 20)  # noqa: E702
st = store(x); book(st)  # noqa: E702
eq("5 c", I.stock(st, KN, NOW)[1]["diff"], 0)
x = S(); look(x, 1); x.open(0); x.post(5, 20, 100, ids=[5]); x.close(9); x.open(3000); x.own(3002, 5, 12, 100, 80_000); x.own(3002, 5, 8, 800, 3000, sold=1); x.st["bags"]["t"] = T0 + 3003  # noqa: E702
st = store(x, trades=[tr(1, 0, "buy", 20, 200)])
eq("5 d", I.stock(st, KN, NOW)[1]["diff"], 0)
x = S(); x.open(0); look(x, 10)  # noqa: E702
st = store(x, trades=[tr(1, 0, "buy", 40, 400)])
eq("5 e", I.stock(st, KN, NOW)[1]["diff"], 40)
s_ = 100
a = S(); a.open(0); a.post(5, 20, 100, dep=30 * s_, ids=[5]); look(a, 10, purse=120 * g, gold=5 * g)  # noqa: E702
b = S(s=500, guid="P-3", prev=T0, prev_n=9); b.add(501, "end"); look(b, 502, purse=35 * g, gold=3 * g)  # noqa: E702
st = I.Store()
for q in (a, b):
    put(st, q)
eq("5 gold", I.wallet(st, I.interpret(st, KN, NOW)), (163 * g + 30 * s_, T0 + 502))

print(N, "assertions,", len(FAILS), "failures")
for f in FAILS:
    print(" -", f)
