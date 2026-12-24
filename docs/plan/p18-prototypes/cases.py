"""Minimal cases for the findings, each with the text read literally and with the repair."""
import sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
from kit import *  # noqa
import kit as K
from fah.ledger import core
L, R = I.literal, I.Rules

def show(name, f):
    print("==", name)
    for n, r in (("text", L()), ("repair", R())):
        try:
            print("  ", n, "->", f(r))
        except Exception as e:
            print("  ", n, "-> !!", type(e).__name__, e)

# A a letter of a won bid with count 0
def a(r):
    s = S(); s.won(100, 50, 0, 12_000, item=9809, back=1)
    s.rs[-1]["att"][0][1] = "item:9809::::::::29:1485::1:1:12728:1:28:4512:::::"
    st = I.Store(); c = put(st, s, rules=r)
    return c, [P(p) for p in props(st, r)]
show("A count 0", a)

# B purchase booked live on day 0, its letter seen on day 5, both older than 90 / younger
def b(r):
    s = S(); s.open(0); s.buy(10, 10, 9_590); s.close(60)
    st = store(s, now=T0 + 100, rules=r); book(st, rules=r, now=T0 + 100)
    s2 = S(s=5 * DAY, prev=s.s, prev_n=s.n); s2.won(5 * DAY + 10, 12, 10, 9_590, frm="Alliance Auction House")
    put(st, s2, now=T0 + 6 * DAY, rules=r)
    p1 = [P(p) for p in props(st, r, now=T0 + 6 * DAY)]
    book(st, rules=r, now=T0 + 6 * DAY) if p1 else None
    if r.twin_marks: I.book(st, KN, T0 + 6 * DAY, I.interpret(st, KN, T0 + 6 * DAY, r).rev, {}, r)
    I.maintenance(st, T0 + 91 * DAY)
    res = I.interpret(st, KN, T0 + 91 * DAY, r)
    return {"day 6": p1, "day 91": [(P(p), "ticked" if p.ticked else "") for p in res.proposals]}
show("B letter alone after 90 days", b)

# C three swords sold, one bought back at the next visit, all uploaded and booked, then an empty upload
def c(r):
    s = S(); s.shop(100, [[91, -3, 5_000, 0, 0]]); s.shop(300, [[91, 1, 5_000, 0, 0]])
    st = store(s, trades=[tr(1, -3 * DAY, "buy", 3, 9_000, sku=91)], rules=r); book(st, rules=r)
    one = rows(st, "vendor_sell")
    again = [P(p) for p in props(st, r)]
    if again: book(st, rules=r)
    return one, again, rows(st, "vendor_sell")
show("C buyback before the booking", c)

# D sale booked, all of it bought back later
def d(r):
    s = S(); s.shop(100, [[91, -1, 5_000, 0, 0]])
    st = store(s, trades=[tr(1, -3 * DAY, "buy", 1, 9_000, sku=91)], rules=r); book(st, rules=r)
    s2 = S(s=1000, prev=s.s, prev_n=s.n); s2.shop(1100, [[91, 1, 5_000, 0, 0]])
    put(st, s2, rules=r)
    p = [P(x) for x in props(st, r)]
    book(st, rules=r)
    return p, rows(st, "vendor_sell"), "not booked list:", I.not_booked(st)
show("D whole sale bought back", d)

# E ten sold with six held, the purchase of four comes from the other computer afterwards, and in one go
def e(r):
    s = S(); s.shop(1000, [[1, -10, 25, 0, 0]])
    o = S(db="BBBB0002", s=0, guid="P-2"); o.open(5); o.buy(10, 4, 400); o.close(60)
    t = [tr(1, -3 * DAY, "buy", 6, 600)]
    st = store(s, trades=t, rules=r); book(st, rules=r); put(st, o, rules=r); book(st, rules=r)
    two = rows(st, "vendor_sell")
    st = store(s, o, trades=t, rules=r); book(st, rules=r)
    return "two uploads", two, "one upload", rows(st, "vendor_sell")
show("E sold at a merchant with fewer held", e)

# F more than was held in the end: 20 held, a merchant takes 20, the letter of an auction sold before comes later
def f(r):
    s = S(); s.open(5); s.post(10, 8, 100, ids=[7], dep=0); s.close(60); s.shop(9000, [[1, -12, 25, 0, 0]])
    o = S(s=20000, prev=s.s, prev_n=s.n); o.sold(20010, 8000, 8, 800)
    t = [tr(1, -3 * DAY, "buy", 15, 1500)]
    st = store(s, trades=t, rules=r); book(st, rules=r); put(st, o, rules=r); book(st, rules=r)
    two = rows(st, "vendor_sell", "adjust")
    st = store(s, o, trades=t, rules=r); book(st, rules=r)
    return "two uploads", two, "one upload", rows(st, "vendor_sell", "adjust")
show("F merchant first, sale letter later", f)

# G undo of a booking whose trade a later booking corrected
def g(r):
    s = S(); s.open(0); s.buy(10, 10, 9_590); s.close(60)
    st = store(s, rules=r); book(st, rules=r); n1 = st.booking
    s2 = S(s=1000, prev=s.s, prev_n=s.n); s2.won(1010, 12, 10, 9_600)
    put(st, s2, rules=r); book(st, rules=r); n2 = st.booking
    before = rows(st)
    snap = I.snapshot(st); 
    I.undo(st, KN, NOW, n2, r); undo2 = rows(st), [P(p) for p in props(st, r)]
    I.restore(st, snap)
    I.undo(st, KN, NOW, n1, r); undo1 = rows(st), [P(p) for p in props(st, r)], I.not_booked(st)
    return {"booked": before, "undo of the correction": undo2, "undo of the first booking": undo1}
show("G undo and corrections", g)

# H hand craft of 5, addon: 2 and a minute later 5
def h(r):
    s = S(); s.recipe(0, 77, 5, 1, [[1, 2]])
    for i in range(2): s.cast(10 + 5 * i, 77, 1, 5)
    for i in range(5): s.cast(80 + 5 * i, 77, 1, 5)
    t = [tr(1, -3 * DAY, "buy", 100, 1_000), tr(2, 130, "craft_in", 10, 0, batch=1, strategy="craft"),
         tr(3, 130, "craft_out", 5, 0, sku=5, batch=1, strategy="craft")]
    st = store(s, trades=t, rules=r)
    p = [(P(x), "hand", x.hand, "ticked", x.ticked, x.ask) for x in props(st, r)]
    book(st, rules=r)
    return p, rows(st, "craft_out")
show("H craft logged by hand", h)

# I the same craft with 7 in one hand row, but two entries
def i(r):
    s = S(); s.recipe(0, 77, 5, 1, [[1, 2]])
    for k in range(2): s.cast(10 + 5 * k, 77, 1, 5)
    s.open(50); s.close(60)
    for k in range(5): s.cast(80 + 5 * k, 77, 1, 5)
    t = [tr(1, -3 * DAY, "buy", 100, 1_000), tr(2, 130, "craft_in", 14, 0, batch=1, strategy="craft"),
         tr(3, 130, "craft_out", 7, 0, sku=5, batch=1, strategy="craft")]
    st = store(s, trades=t, rules=r)
    p = [(P(x)[:2], "hand", x.hand, "ticked", x.ticked) for x in props(st, r)]
    book(st, rules=r)
    return p, rows(st, "craft_out")
show("I one craft by hand, two entries", i)

# J hand sale that does not fit: 158 logged at the notice, letters of 2 and of 173
def j(r):
    s = S(); s.open(5); s.post(10, 200, 30, ids=[7], dep=0); s.post(20, 2, 30, ids=[8], dep=0); s.close(60)
    s.sold(9000, 7500, 2, 60); s.sold(9000, 7600, 173, 5190)
    st = store(s, trades=[tr(1, -3 * DAY, "buy", 500, 5_000), tr(2, 4000, "sell", 158, 4740, cut=237)], rules=r)
    p = [(P(x)[:3], "hand", x.hand, "ticked", x.ticked) for x in props(st, r)]
    return p
show("J hand row of 158", j)
