"""A small game that knows the truth, watched by the recorder of spec 12 (final text).

Only what spec 12 says the addon writes goes into the records. The truth is kept apart: every
event with its true house, units and money, and which record belongs to which event."""

from __future__ import annotations

import copy
import heapq
import itertools
import random
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import imp13 as I  # noqa: E402

from fah.strategy import fees  # noqa: E402

DAY = 86_400
T0 = int(datetime(2027, 1, 4, 18, 0, tzinfo=UTC).timestamp())  # Monday, 19:00 in Paris


@dataclass(frozen=True)
class Item:
    id: int
    name: str
    sku: int
    stack: int  # 1: does not stack (no commodity)
    vendor: int  # what a merchant pays
    vendor_list: int | None = None
    bonus: int | None = None

    @property
    def link(self) -> str:
        if self.bonus:
            return f"item:{self.id}::::::::29:1485::1:1:{self.bonus}:1:28:4512:::::"
        return f"item:{self.id}::::::::29:1485:::::::"

    @property
    def com(self) -> bool:
        return self.stack > 1


ITEMS = {i.name: i for i in [
    Item(1, "Cloth", 1, 20, 13), Item(2, "Leather", 2, 20, 75), Item(3, "Bag", 3, 1, 500), Item(5, "Bolt", 5, 20, 40),
    Item(6, "Gloves", 6, 1, 861), Item(7, "Kit", 7, 10, 60), Item(50, "Thread", 50, 20, 2, vendor_list=10),
    Item(60, "Dust", 60, 20, 0), Item(70, "Herb", 70, 20, 25), Item(80, "Hide", 80, 20, 225),
    Item(90, "Bread", 90, 20, 6, vendor_list=25), Item(95, "Pearl", 95, 20, 100),
    Item(9809, "Tunic of Agility", 101, 1, 1200, bonus=12728), Item(9809, "Tunic of Healing", 102, 1, 1200, bonus=12735),
]}
BY_SKU = {i.sku: i for i in ITEMS.values()}


@dataclass(frozen=True)
class Recipe:
    spell: int
    out: str
    makes: int
    need: tuple[tuple[str, int], ...]


RECIPES = {
    "bolt": Recipe(901, "Bolt", 1, (("Cloth", 2),)),
    "bag": Recipe(902, "Bag", 1, (("Bolt", 3), ("Thread", 1))),
    "gloves": Recipe(903, "Gloves", 1, (("Leather", 5), ("Thread", 1))),
    "kit": Recipe(904, "Kit", 2, (("Leather", 3),)),
}


def known(bw=True) -> I.Known:
    return I.Known(
        sku={(i.id, str(i.bonus) if i.bonus else ""): i.sku for i in ITEMS.values()},
        commodity=frozenset(i.id for i in ITEMS.values() if i.com),
        names={i.name.lower(): {i.sku} for i in ITEMS.values()},
        vendor_list={i.id: i.vendor_list for i in ITEMS.values() if i.vendor_list},
        blackwater_on=bw,
    )


SENDER = {111: "Alliance Auction House", 114: "Horde Auction House", 117: "Blackwater Auction House"}


@dataclass
class Letter:
    arr: float
    kind: str  # seller, buyer, expired, cancelled, outbid, player
    item: Item | None
    count: int = 0
    bid: int = 0
    dep: int = 0
    cut: int = 0
    gold: int = 0
    att: list = field(default_factory=list)  # [(Item, qty)]
    house: int = 111
    ev: int | None = None  # the event it tells about
    wrong: Item | None = None  # the known bug: the text of another auction
    uid: int = 0
    gone: bool = False

    @property
    def end(self) -> float:
        return self.arr + 30 * DAY


@dataclass
class GA:
    aid: int
    char: str
    item: Item
    units: int
    left: int
    unit: int
    dep: int
    posted: int
    end: int
    house: int
    dep_back: int = 0
    sold_rows: list = field(default_factory=list)  # [units, total, due]
    nodep: bool = False  # nobody can know its deposit: posted past our hook


@dataclass
class Computer:
    db: str
    records: list[dict] = field(default_factory=list)
    headers: dict = field(default_factory=dict)
    states: dict = field(default_factory=dict)
    last_session: int = 0
    last_n: int = 0
    mem: dict = field(default_factory=dict)  # guid -> {uid: record "s-n"}
    own_mem: dict = field(default_factory=dict)  # guid -> [(key, t)]


@dataclass
class Char:
    name: str
    guid: str
    faction: str = "Alliance"
    bags: Counter = field(default_factory=Counter)
    bank: Counter = field(default_factory=Counter)
    gold: int = 5_000_000
    letters: list[Letter] = field(default_factory=list)
    comp: Computer | None = None
    s: int = 0
    n: int = 0
    ah: int | None = None
    seen_recipes: set = field(default_factory=set)
    list_uids: dict | None = None  # the list of letters the client shows
    back: list = field(default_factory=list)  # buyback list: [Item, qty, price, event ids]

    @property
    def home(self) -> int:
        return 111 if self.faction == "Alliance" else 114


@dataclass
class Odds:
    """How often the odd things of the evidence happen."""

    merge: float = 0.5  # sales of the same item and price in one letter
    slow: float = 0.13  # a sale letter comes later than an hour
    quote_off: float = 0.011  # the letter names another total than the quote
    info: float = 0.8  # GetAuctionInfoByID answers at post_ok
    count0: float = 0.0  # `count` of a won single item is 0
    wrong: float = 0.01  # wrong text on a returned auction
    sender: float = 0.5  # the sender's text is known (else empty)
    maps: float = 0.03  # maps come only with the second `open`
    vanish: float = 0.03  # PlaceBid or a purchase without an answer
    cap: int = 0  # letters the list shows at once (0: all)
    latency: float = 0.3  # seconds between the server's act and the client's event
    stretch: float = 1.0  # seconds a list can be older than its time
    lost_answer: float = 0.01  # bought, but no buy_ok seen
    late_letter: float = 0.017  # a purchase letter a minute later
    maint: float = 0.0  # 1 = the letters after the weekly maintenance say "cancelled"


class Game:
    def __init__(self, seed: int, odds: Odds | None = None, maintenance: bool = True):
        self.rng = random.Random(seed)
        self.t = T0
        self.odds = odds or Odds()
        self.chars: dict[str, Char] = {}
        self.auctions: dict[int, GA] = {}
        self.queue: list = []
        self.seq = itertools.count()
        self.aid = itertools.count(628_000_000)
        self.uid = itertools.count(1)
        self.truth: list[dict] = []
        self.tag: dict[str, set[int]] = {}  # record id -> events
        self.pay: list[dict] = []
        self.online: str | None = None
        self.maint = maintenance
        self.on_sale = None  # called with (auction, units, payment) when a part sells while its owner is online
        t = T0 - (T0 % DAY) + 4 * 3600  # 05:00 in Paris
        while datetime.fromtimestamp(t, UTC).weekday() != 2 or t < T0:
            t += DAY
        for w in range(6):
            self.at(t + w * 7 * DAY, self.weekly)

    # -- time ---------------------------------------------------------------------------
    def at(self, t, fn, *a):
        heapq.heappush(self.queue, (t, next(self.seq), fn, a))

    def go(self, secs: float):
        stop = self.t + secs
        while self.queue and self.queue[0][0] <= stop:
            t, _, fn, a = heapq.heappop(self.queue)
            self.t = max(self.t, int(t))
            fn(*a)
        self.t = int(stop)

    def event(self, kind, **f) -> int:
        self.truth.append({"id": len(self.truth), "t": self.t, "kind": kind, **f})
        return len(self.truth) - 1

    def weekly(self):
        if self.maint:
            for a in list(self.auctions.values()):
                if a.left and a.end > self.t:
                    self.ret(a, "cancelled" if self.odds.maint else "expired")

    # -- the recorder -------------------------------------------------------------------
    def rec(self, c: Char, k: str, ev=None, **f):
        if c.comp is None:
            return None
        c.n += 1
        r = {"n": c.n, "s": c.s, "t": self.t, "k": k, **{a: b for a, b in f.items() if b is not None}}
        c.comp.records.append(r)
        rid = f"{c.comp.db}-{c.s}-{c.n}"
        if ev is not None:
            self.tag.setdefault(rid, set()).update(ev if isinstance(ev, (set, list)) else [ev])
        return rid

    def login(self, name: str, comp: Computer | None):
        c = self.chars[name]
        c.comp, c.n = comp, 0
        self.online = name
        c.seen_recipes = set()
        c.list_uids = None
        if comp:
            c.s = max(self.t, comp.last_session + 1)
            h = {"guid": c.guid, "name": c.name, "faction": c.faction, "region": "EU", "mode": 15, "pvp": 0, "rp": 0,
                 "hc": 0, "locale": "enUS", "build": 71619, "addon": "1.0"}
            if comp.last_session:
                h |= {"prev": comp.last_session, "prev_n": comp.last_n}
            comp.last_session, comp.last_n = c.s, 0
            comp.headers[str(c.s)] = h
            self.go(2)
            self.state(c, "gold", v=c.gold)
            self.bags(c)

    def logout(self, name: str):
        c = self.chars[name]
        if c.ah:
            self.close_ah(c)
        self.rec(c, "end")
        if c.comp:
            c.comp.last_n = c.n
        c.comp = None
        c.back = []  # assumption: the buyback list does not survive a logout
        self.online = None

    def reload(self, name: str):
        c = self.chars[name]
        comp, back = c.comp, c.back
        if c.ah:
            self.close_ah(c)
        self.logout(name)
        self.go(8)
        self.login(name, comp)
        c.back = back

    def state(self, c: Char, part: str, **v):
        if c.comp:
            c.comp.states.setdefault(c.guid, {})[part] = {**v, "t": self.t}

    def bags(self, c: Char):
        self.state(c, "bags", rows=[[i.id, i.link, q] for i, q in c.bags.items() if q])
        self.state(c, "gold", v=c.gold)

    # -- auction house ------------------------------------------------------------------
    def open_ah(self, name: str, house: int | None = None, own_list: bool = True):
        c, r = self.chars[name], self.rng
        c.ah = house = house or c.home
        if house == 117:
            maps, npc = r.choice([[1434, 1415], [1446, 1414]]), r.choice([15677, 9858, 77777])
        elif house == 111:
            maps, npc = r.choice([[1453, 1415], [1455, 1415]]), r.choice([8670, 8669, 99999])
        else:
            maps, npc = [1454, 1414], 99999
        f = {"npc": npc, "gold": c.gold}
        if r.random() < self.odds.maps:
            self.rec(c, "open", **f)
            self.go(1)
        self.rec(c, "open", maps=maps, **f)
        if own_list:
            self.go(3)
            self.own(c)
        return c

    def close_ah(self, c: Char):
        self.rec(c, "close")
        c.ah = None

    def own(self, c: Char):
        rows = []
        for a in self.auctions.values():
            if a.char != c.name or a.house != c.ah:
                continue
            if a.left and a.end > self.t:
                rows.append((a.aid, 0, a.item, a.left, a.unit, a.end - self.t))
            for n, tot, due in a.sold_rows:
                if due > self.t:
                    rows.append((a.aid, 1, a.item, n, tot, due - self.t))
        if c.comp is None:
            return
        mem = [m for m in c.comp.own_mem.get(c.guid, []) if m[1] + 2 * DAY > self.t]
        free = [m[0] for m in mem]
        for aid, sold, it, q, price, left in rows:
            key = (aid, sold, q, price, (self.t + int(left)) // 60 if sold else 0)
            hit = next((k for k in free if k[:4] == key[:4] and abs(k[4] - key[4]) <= 1), None)
            if hit is not None:
                free.remove(hit)
                continue
            mem.append((key, self.t))
            self.rec(c, "own", id=aid, sold=sold, item=it.id, link=it.link, name=it.name, qty=q, price=price, left=int(left))
        c.comp.own_mem[c.guid] = mem

    def pay_for(self, c, total):
        c.gold -= total
        self.state(c, "gold", v=c.gold)

    def buy_com(self, name: str, item: str, qty: int, total: int, *, late_quote=False, how="ok", cut_at=None, before=None):
        """how: ok, fail, vanish (nothing bought), silent (bought, no answer seen).
        `cut_at`: called between buy_yes and buy_ok; `before`: another purchase started and dropped."""
        c, it, r = self.chars[name], ITEMS[item], self.rng
        if before:
            self.rec(c, "buy", item=ITEMS[before].id, qty=qty + 1)
            self.rec(c, "quote", unit=7, total=7 * (qty + 1))
            self.go(1)
        self.rec(c, "buy", item=it.id, qty=qty)
        if not late_quote:
            self.go(1)
            self.rec(c, "quote", unit=total // qty, total=total)
        self.go(r.randint(0, 3))
        self.rec(c, "buy_yes", item=it.id, qty=qty)
        if late_quote:
            self.rec(c, "quote", unit=total // qty, total=total)
        if cut_at == "reload":
            how = "silent"
        elif cut_at:
            cut_at()
        self.go(r.randint(1, 3))
        if how == "vanish":
            return None
        if how == "fail":
            self.rec(c, "buy_no")
            return None
        if r.random() < self.odds.quote_off:
            total += r.randint(1, max(1, qty))
        ev = self.event("buy", char=name, sku=it.sku, house=c.ah, qty=qty, total=total)
        if how != "silent":
            self.rec(c, "buy_ok", ev=ev)
        self.pay_for(c, total)
        n, done = qty, 0
        while n > 0:  # at most 16 stacks in one letter
            k = min(n, 16 * it.stack)
            part = total * (qty - n + k) // qty - done
            done += part
            late = 60 if r.random() < self.odds.late_letter else 0
            self.mail(c, Letter(self.t + r.random() + late, "buyer", it, k, bid=part, att=self.slots(it, k), house=c.ah, ev=ev))
            n -= k
        if cut_at == "reload":
            self.reload(name)
        return ev

    def slots(self, it: Item, n: int) -> list:
        out = []
        while n > 0:
            out.append((it, min(n, it.stack)))
            n -= it.stack
        return out

    def buy_item(self, name: str, item: str, price: int, how="ok"):
        c, it = self.chars[name], ITEMS[item]
        aid = next(self.aid)
        self.rec(c, "bid", id=aid, amount=price, item=it.id, link=it.link, name=it.name, buyout=price)
        self.go(1)
        if how == "vanish":
            return None
        ev = self.event("buy", char=name, sku=it.sku, house=c.ah, qty=1, total=price)
        if how != "silent":
            self.rec(c, "bid_ok", ev=ev, id=aid)
        self.pay_for(c, price)
        self.mail(c, Letter(self.t + self.rng.random(), "buyer", it, 1, bid=price, att=[(it, 1)], house=c.ah, ev=ev))
        return ev

    def bid_low(self, name: str, item: str, amount: int, buyout: int, won: bool, hours: float):
        c, it = self.chars[name], ITEMS[item]
        aid, house = next(self.aid), c.ah
        self.rec(c, "bid", id=aid, amount=amount, item=it.id, link=it.link, name=it.name, buyout=buyout)
        self.pay_for(c, amount)

        def end():
            if won:
                ev = self.event("buy", char=name, sku=it.sku, house=house, qty=1, total=amount)
                self.mail(c, Letter(self.t + self.rng.random(), "buyer", it, 1, bid=amount, att=[(it, 1)], house=house, ev=ev))
            else:
                self.mail(c, Letter(self.t, "outbid", it, 0, gold=amount, house=house))

        self.at(self.t + int(hours * 3600), end)

    def dep(self, c: Char, it: Item, qty: int, dur: int) -> int:
        return fees.deposit(it.vendor, qty if it.com else 1, {1: 120, 2: 480, 3: 1440}[dur], 5 if c.ah == 117 else 1)

    def post(self, name: str, item: str, qty: int, unit: int, dur: int = 3, sell=None, ask=False, cut_short=0, hook=True, blind=False):
        """One post. `cut_short`: so many auctions are not created. `hook`: False = posted past our hook.
        `blind`: the item could not be read when the hook ran."""
        return self.posts(name, [(item, qty, unit, dur)], sell=sell, ask=ask, cut_short=cut_short, hook=hook, blind=blind)[0]

    def posts(self, name: str, todo: list, sell=None, ask=False, cut_short=0, hook=True, blind=False, mixed=False):
        """Several posts right after each other: their answers come after the last post."""
        c, r = self.chars[name], self.rng
        made: list[tuple] = []
        for item, qty, unit, dur in todo:
            it = ITEMS[item]
            assert c.bags[it] >= qty, (item, c.bags[it], qty)
            c.bags[it] -= qty  # reserved
            dep = self.dep(c, it, qty, dur)
            f = {"com": int(it.com) or None, "item": it.id, "link": it.link, "name": it.name, "qty": qty, "unit": unit, "dur": dur, "dep": dep}
            if blind:
                f = {"com": int(it.com) or None, "qty": qty, "unit": unit, "dur": dur, "dep": dep if it.com else None}
            if hook:
                self.rec(c, "post", **f)
                if ask:
                    self.rec(c, "post_ask")
                    self.go(r.randint(2, 20))
                    self.rec(c, "post_yes", **f)
            n = 1 if it.com else qty
            made.append((it, qty if it.com else 1, unit, dur, dep, n - (cut_short if not it.com else 0), n))
        out: list[list[int]] = [[] for _ in todo]
        answers = [(j, m) for j, m in enumerate(made) for _ in range(m[5])]
        if mixed and len(answers) > 1:
            r.shuffle(answers)
        for j, (it, units, unit, dur, dep, _, _) in answers:
            self.go(1 if r.random() < 0.7 else 0)
            a = GA(next(self.aid), name, it, units, units, unit, dep, self.t, self.t + I.DUR[dur], c.ah)
            a.nodep = not hook or (blind and not it.com)
            self.auctions[a.aid] = a
            c.gold -= dep
            out[j].append(a.aid)
            info = {"item": it.id, "link": it.link, "name": it.name, "unit": unit} if r.random() < self.odds.info else {}
            a.nodep = a.nodep or (blind and not info)  # only an `own` row can still name it
            self.rec(c, "post_ok", id=a.aid, **info)
            self.at(a.end, self.expire, a)
            for dt, k in sell if sell is not None else self.chance(a):
                self.at(self.t + dt, self.sale, a, k)
        for it, units, _, _, _, n, want in made:  # what was not created stays in the bags
            if n < want:
                self.go(1)
                self.rec(c, "post_no")
                c.bags[it] += (want - n) * units
        self.bags(c)
        return out

    def chance(self, a: GA):
        r = self.rng
        out, left = [], a.left
        for _ in range(r.randint(0, 3) if a.item.com else r.randint(0, 1)):
            n = left if r.random() < 0.4 else r.randint(1, max(1, left))
            if n:
                out.append((r.randint(120, a.end - a.posted + 7200), n))
                left -= n
        return out

    def sale(self, a: GA, n: int):
        n = min(n, a.left)
        if n <= 0 or self.t >= a.end:
            return
        a.left -= n
        dep = a.dep * n // a.units
        a.dep_back += dep
        r = self.rng
        due = self.t + 3600 + (r.randint(1440, 5760) if r.random() < self.odds.slow else r.randint(-5, 5))
        a.sold_rows.append((n, n * a.unit, due))
        c = self.chars[a.char]
        if self.online == a.char:
            self.rec(c, "gone", id=a.aid)
            self.rec(c, "notice", what=4, id=a.aid)
        for q in self.pay:  # one letter can hold several auctions of the same item and price
            if (q["char"], q["item"], q["unit"], q["house"]) == (a.char, a.item, a.unit, a.house) and r.random() < self.odds.merge:
                q["n"] += n
                q["dep"] += dep
                if self.on_sale and self.online == a.char:
                    self.on_sale(a, n, q)
                return
        p = {"char": a.char, "item": a.item, "unit": a.unit, "n": n, "dep": dep, "house": a.house}
        self.pay.append(p)
        self.at(due, self.payout, p)
        if self.on_sale and self.online == a.char:
            self.on_sale(a, n, p)

    def payout(self, p):
        self.pay = [q for q in self.pay if q is not p]  # another one may be equal
        bid = p["n"] * p["unit"]
        cut = fees.cut(bid, 1500 if p["house"] == 117 else 500)
        c = self.chars[p["char"]]
        ev = self.event("sell", char=c.name, sku=p["item"].sku, house=p["house"], qty=p["n"], total=bid, cut=cut)
        for f in p.get("then", ()):
            f(ev)
        self.mail(c, Letter(self.t + self.rng.random(), "seller", p["item"], p["n"], bid=bid, dep=p["dep"], cut=cut,
                            gold=bid + p["dep"] - cut, house=p["house"], ev=ev))

    def ret(self, a: GA, what: str):
        n, a.left = a.left, 0
        if n <= 0:
            return
        c, r = self.chars[a.char], self.rng
        lost = a.dep - a.dep_back
        ev = self.event("lost", char=a.char, sku=a.item.sku, house=a.house, qty=n, total=lost, nodep=a.nodep)
        wrong = r.choice([i for i in ITEMS.values() if i.name != a.item.name]) if r.random() < self.odds.wrong else None
        self.mail(c, Letter(self.t + r.random(), what, a.item, n, att=self.slots(a.item, n), house=a.house, ev=ev, wrong=wrong))

    def expire(self, a: GA):
        if a.left and self.online == a.char:
            self.rec(self.chars[a.char], "gone", id=a.aid)
            self.rec(self.chars[a.char], "notice", what=5, id=a.aid)
        self.ret(a, "expired")

    def cancel(self, name: str, aid: int) -> int:
        c, a = self.chars[name], self.auctions[aid]
        if a.left <= 0 or a.end <= self.t + 2:
            return 0
        self.rec(c, "cancel", id=aid)
        self.go(1)
        n = a.left
        if n <= 0:
            return 0
        self.ret(a, "cancelled")  # the letter is made with the fraction of this second
        arr = c.letters[-1].arr
        if arr + self.odds.latency >= self.t + 1:  # the event reaches the client in the next second
            self.go(1)
        self.rec(c, "gone", id=aid)
        return n

    # -- mail ---------------------------------------------------------------------------
    def mail(self, c: Char, letter: Letter):
        letter.uid = next(self.uid)
        c.letters.append(letter)

    def look(self, c: Char, fresh=True):
        """What spec 12 section 6 records at a look, with an addon that makes no mistake."""
        shown = [x for x in c.letters if not x.gone and x.arr <= self.t and x.end > self.t]
        if fresh or c.list_uids is None:
            if self.odds.cap:  # newer ones hide older ones
                shown = sorted(shown, key=lambda x: -x.arr)[: self.odds.cap]
            c.list_uids = {x.uid: 0 for x in shown}
            c.__dict__["list_t"] = self.t
        shown = [x for x in shown if x.uid in c.list_uids]
        comp = c.comp
        if comp is None:
            return shown
        t_list = c.__dict__["list_t"]
        real = t_list + self.rng.random() * self.odds.stretch  # the server made the list a fraction later
        mem = comp.mem.setdefault(c.guid, {})
        for uid, of in list(mem.items()):
            if uid in c.__dict__.get("shown_before", ()) and all(x.uid != uid for x in shown):
                self.rec(c, "taken", of=of)  # this same list showed it, now it is gone
                del mem[uid]
        for x in shown:
            if x.kind == "player" or x.uid in mem:
                continue
            left = round((x.end - real) / DAY, 5)
            inv = x.kind in ("seller", "buyer")
            text = x.wrong or x.item
            f = {"what": {"seller": "sold", "buyer": "won"}.get(x.kind, x.kind), "name": text.name if text else None,
                 "from": SENDER[x.house] if self.rng.random() < self.odds.sender else None}
            if x.wrong:  # "Auction won: other item"
                f |= {"type": "buyer", "what": "won", "count": 1 + x.uid % 20, "bid": 10 + x.uid * 37 % 9999, "dep": 0, "cut": 0}
            elif inv:
                n = x.count
                if x.kind == "buyer" and not x.item.com and x.uid % 100 < 100 * self.odds.count0:
                    n = 0
                f |= {"type": x.kind, "count": n, "bid": x.bid, "buyout": x.count, "dep": x.dep, "cut": x.cut}
            rid = self.rec(c, "letter", ev=x.ev, gold=x.gold, seen=t_list, left=left,
                           att=[[i.id, i.link, q, i.name] for i, q in x.att] or None, **f)
            mem[x.uid] = rid.split("-", 1)[1]
        c.__dict__["shown_before"] = {x.uid for x in shown}
        self.mailstate(c)
        return shown

    def mailstate(self, c: Char):
        shown = [x for x in c.letters if not x.gone and c.list_uids is not None and x.uid in c.list_uids]
        rows: Counter = Counter()
        for x in shown:
            for it, q in x.att:
                rows[it] += q
        self.state(c, "mail", rows=[[i.id, i.link, q] for i, q in rows.items()], gold=sum(x.gold for x in shown), more=0)

    def take(self, name: str, keep=lambda x: False):
        c = self.chars[name]
        c.__dict__["shown_before"] = set()
        got = []
        for x in self.look(c):
            if keep(x):
                continue
            if self.rng.random() < 0.6:
                self.go(1)
            for it, q in x.att:
                c.bags[it] += q
            c.gold += x.gold
            x.gone = True
            got.append(x)
            self.look(c, fresh=False)
        self.bags(c)
        self.mailstate(c)
        return got

    # -- the rest -----------------------------------------------------------------------
    def gather(self, name: str, item: str, n: int):
        c, it = self.chars[name], ITEMS[item]
        c.bags[it] += n
        self.event("gather", char=name, sku=it.sku, qty=n)
        self.bags(c)

    def use(self, name: str, item: str, n: int):
        c, it = self.chars[name], ITEMS[item]
        n = min(n, c.bags[it])
        c.bags[it] -= n
        self.event("use", char=name, sku=it.sku, qty=n)
        self.bags(c)

    def give(self, a: str, b: str, item: str, n: int):
        """By mail to another own character: a letter of a player, not recorded; its goods show in `mail`."""
        ca, cb, it = self.chars[a], self.chars[b], ITEMS[item]
        n = min(n, ca.bags[it])
        if n <= 0:
            return
        ca.bags[it] -= n
        self.mail(cb, Letter(self.t + self.rng.random(), "player", it, n, att=self.slots(it, n)))
        self.bags(ca)

    def craft(self, name: str, recipe: str, k: int, gap: int = 4, made=0.97, back=0.0):
        c, rc, r = self.chars[name], RECIPES[recipe], self.rng
        done = 0
        for _ in range(k):
            if any(c.bags[ITEMS[i]] < q for i, q in rc.need):
                break
            if rc.spell not in c.seen_recipes:
                c.seen_recipes.add(rc.spell)
                self.rec(c, "recipe", spell=rc.spell, ability=rc.spell + 1000, item=ITEMS[rc.out].id, makes=rc.makes,
                         need=[[ITEMS[i].id, q] for i, q in rc.need])
            self.go(gap)
            need = {ITEMS[i]: q for i, q in rc.need}
            ret = None
            if back and r.random() < back:
                it = ITEMS[rc.need[0][0]]
                need[it] -= 1
                ret = [[it.id, 1]]
            for it, q in need.items():
                c.bags[it] -= q
            c.bags[ITEMS[rc.out]] += rc.makes
            ev = self.event("craft", char=name, recipe=recipe, need={i.sku: q for i, q in need.items()}, out=(ITEMS[rc.out].sku, rc.makes), house=c.home)
            self.rec(c, "cast", ev=ev, spell=rc.spell)
            if r.random() < made or ret:
                self.rec(c, "made", item=ITEMS[rc.out].id, link=ITEMS[rc.out].link, qty=rc.makes, op=next(self.uid), back=ret)
            done += 1
        self.bags(c)
        return done

    def merchant(self, name: str, steps: list):
        """steps: ("buy", item, n), ("sell", item, n), ("back", index), ("craft", recipe, k), ("use", item, n),
        ("find", item, n), ("bulk", [(item, n), ...]) = many things at one moment."""
        c = self.chars[name]
        before = Counter(c.bags)
        start = self.t
        seen: dict[Item, int] = {}
        price: dict[Item, tuple[int, int]] = {i: (i.vendor_list, 1) for i in ITEMS.values() if i.vendor_list}
        touched: set[Item] = set()
        evs: dict[Item, list[int]] = {}

        def watch():
            for it, q, p, _ in c.back:
                if p:
                    seen[it] = p // q

        def sell(it, n):
            n = min(n, c.bags[it])
            if n <= 0 or not it.vendor:
                return
            c.bags[it] -= n
            c.gold += n * it.vendor
            ev = self.event("vendor_sell", char=name, sku=it.sku, qty=n, total=n * it.vendor, home=c.home, at=None)
            for _, q in self.slots(it, n):
                c.back.append([it, q, q * it.vendor, ev])
            c.back[:] = c.back[-12:]
            touched.add(it)
            evs.setdefault(it, []).append(ev)

        watch()
        first_ev = len(self.truth)
        for s in steps:
            self.go(self.rng.randint(1, 4))
            if s[0] == "buy":
                it, n = ITEMS[s[1]], s[2]
                c.bags[it] += n
                c.gold -= n * it.vendor_list
                ev = self.event("vendor_buy", char=name, sku=it.sku, qty=n, total=n * it.vendor_list, home=c.home, start=start)
                touched.add(it)
                evs.setdefault(it, []).append(ev)
            elif s[0] == "sell":
                sell(ITEMS[s[1]], s[2])
            elif s[0] == "bulk":
                for i, n in s[1]:
                    sell(ITEMS[i], n)
            elif s[0] == "back" and c.back:
                it, q, p, ev0 = c.back.pop(s[1] % len(c.back))
                c.bags[it] += q
                c.gold -= p
                ev = self.event("vendor_back", char=name, sku=it.sku, qty=q, total=p, of=ev0)
                touched.add(it)
                evs.setdefault(it, []).append(ev)
            elif s[0] == "craft":
                self.craft(name, s[1], s[2], gap=3)
            elif s[0] == "use":
                it = ITEMS[s[1]]
                n = min(s[2], c.bags[it])
                c.bags[it] -= n
                self.event("use", char=name, sku=it.sku, qty=n)
                touched.add(it)
            elif s[0] == "find":
                it = ITEMS[s[1]]
                c.bags[it] += s[2]
                self.event("gather", char=name, sku=it.sku, qty=s[2])
                touched.add(it)
            watch()
        self.go(1)
        end = self.t
        for e in self.truth[first_ev:]:
            if e["kind"] in ("vendor_sell", "vendor_back"):
                e["t"] = end
        touched |= {i for i in ITEMS.values() if c.bags[i] != before[i]}
        rows, tags = [], []
        for it in sorted(touched, key=lambda i: i.sku):
            p = price.get(it, (0, 0))
            rows.append([it.id, it.link, c.bags[it] - before[it], seen.get(it, 0), *p])
            tags.append(evs.get(it, []))
        self.bags(c)
        if rows:
            rid = self.rec(c, "shop", **{"from": start}, npc=5, rows=rows, rise=0, fall=0)
            if rid:
                for i, ev in enumerate(tags, 1):
                    self.tag[f"{rid}-{i}"] = set(ev)

    # -- the file -----------------------------------------------------------------------
    def file(self, comp: Computer) -> bytes:
        parts = []
        rs = comp.records
        for i in range(0, max(1, len(rs)), 500):
            chunk = rs[i : i + 500]
            ss = {str(r["s"]) for r in chunk}
            parts.append(I.encode_part({"f": 1, "a": "1.0", "db": comp.db, "s": {s: comp.headers[s] for s in ss}, "r": chunk,
                                        **({"st": comp.states} if i + 500 >= len(rs) else {})}))
        return "\n".join(parts).encode()

    def copy_file(self, comp: Computer) -> Computer:
        return copy.deepcopy(comp)

    def put_back(self, comp: Computer, old: Computer):
        for f in ("records", "headers", "states", "last_session", "last_n", "mem", "own_mem"):
            setattr(comp, f, copy.deepcopy(getattr(old, f)))

    # -- what is true -------------------------------------------------------------------
    def units(self) -> Counter:
        """Units of every sku the user owns now: bags, bank, letters, auctions, sold and not yet paid out."""
        out: Counter = Counter()
        for c in self.chars.values():
            for src in (c.bags, c.bank):
                for it, q in src.items():
                    out[it.sku] += q
            for x in c.letters:
                if not x.gone:
                    for it, q in x.att:
                        out[it.sku] += q
        for a in self.auctions.values():
            out[a.item.sku] += a.left
        return +out

    def wealth(self) -> int:
        """Purses, money in letters, deposits that are still out."""
        n = sum(c.gold for c in self.chars.values()) + sum(x.gold for c in self.chars.values() for x in c.letters if not x.gone and x.arr <= self.t)
        for a in self.auctions.values():
            if a.left:
                n += a.dep - a.dep_back
        n += sum(p["dep"] for p in self.pay)
        return n
