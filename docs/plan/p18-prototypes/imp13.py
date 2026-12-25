"""Prototype of spec 13 sections 1 to 5, written from the text of 2026-12-24.

Every place where the text left a choice is marked `CHOICE` and has a switch in `Rules`, so
that the readings can be measured against the truth. The ledger is the repository's own
(`fah.ledger.core`), the key `fah.pipeline.normalize.bonus_key`. Throwaway code.
"""

from __future__ import annotations

import base64
import bisect
import hashlib
import itertools
import json
import re
import zlib
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

from fah.ledger import core
from fah.pipeline.normalize import bonus_key

DAY = 86_400
HOME = {"Alliance": 111, "Horde": 114}
BLACKWATER = 117
PROVISIONAL = 2**60


@dataclass
class Rules:
    """The defaults are the rules as agreed; `literal()` is the text before its last corrections."""

    count0: str = "allow"  # s1: a letter with `count` 0: "allow" | "skip" (units from 1 to 10,000,000)
    state: str = "newest"  # s1: a state of a character: "newest" part wins | "last" upload wins
    wrong_text: str = "both"  # 3.2: goods count as returned: by "both" rules | "expired" only
    rule3_marks: bool = False  # 3.2 rule 3, letters hold fewer: are these letters marked with the purchase?
    leftover: str = "chain"  # 3.2 rule 3: "within five minutes of each other": "chain" | "first"
    diff: str = "group"  # 3.2 later news
    post_no: str = "oldest"  # 3.3: `post_no` ends the "oldest" waiting post | "all"
    own_fix: str = "post"  # 3.3: an own row corrects item and price: take the "post" that fits | "row" only
    assign: str = "text"  # 3.3: "text" one after the other | "named" ids with a name (post_ok, else own) first, then the rest
    ok_item: str = "text"  # 3.3: a post_ok that names an item no waiting post has: "text" oldest | "none"
    cancel_after: int = 60  # 3.5: seconds a `gone` may lie after the letter's arrival (text: 0)
    merged_sale: str = "last"  # 3.9: time of one hand row for several letters: "last" | "first"
    hand_craft: str = "fit"  # 3.9: a hand craft stands for "one" entry, whatever its units | the entries that add up to it
    neighbours: str = "char"  # 3.9: neighbouring among those of the row's "price" first | "all"
    unfit: str = "all"  # 3.9 "they do not fit: the page names the nearest row": "near" | the same "price" of one first | "all": every proposal asks
    batch_link: bool = True  # 3.9 `mine` for a craft: all rows of the batch are linked | only the craft_out
    zero: str = "delete"  # 3.7: a booked sale bought back completely: "delete" | "refuse" (0 units)
    back_marks: bool = True  # 3.7: a buyback that lowered an open sale is marked with it
    won_house: str = "bid"  # 3.2 rule 4: first the newest "bid" with item and amount | first the "visit" (text)
    tie: str = "text"  # 3.5: "text" | "joint": the returned letters of one minute are matched together | "before": ended in the ten minutes before | "enough": those with the units left first
    over: bool = True  # 3.5: units a returned letter holds beyond those its auction has left come from others
    remake: bool = True  # 3.8 "guesses are made again": the units of a merchant sale and merchant purchases too
    vendor_rest: str = "open"  # 3.7: units sold that the ledger did not hold: "loot" (text) | "open"
    undo_fix: str = "old"  # 4: a trade of an earlier booking changed by a correction: "old" values | "delete"
    undo_open: bool = True  # 4: undo opens also the records later bookings linked to its trades
    twin_marks: bool = True  # 4: a twin of a decided letter, a later letter of a decided group gets the decision
    old_cut: int = 80  # 9: nothing is proposed for a time more than so many days ago (0: no such rule)
    shop_house: str = "same"  # 3.8 rule 2: goods of a merchant only for characters of the "same" home | "any"
    unknown_units: str = "own"  # 3.3: commodity known only from post_ok
    left_sold: bool = True  # 3.3: units of an auction without a post = running units plus the sold rows seen
    dep_open: str = "share"  # 5 gold: deposit still out of a partly sold auction
    run_back: str = "all"  # 3.5: "without such a one: an auction still running": "expired" only | "all" kinds
    nopost: str = "end24look"  # 3.3: an auction without a post counts as posted at the first "look" | "end24" | "end24look"
    any_size: bool = True  # 3.3: a commodity known only from its post_ok fits a letter of any size


_Rules = Rules


def literal(**kw) -> Rules:
    r = _Rules(
        count0="skip", state="last", wrong_text="expired", rule3_marks=True, post_no="oldest", own_fix="row",
        cancel_after=0, merged_sale="first", hand_craft="one", zero="refuse", back_marks=False,
        vendor_rest="loot", undo_fix="delete", assign="text", neighbours="all", unfit="near", remake=False, over=False, batch_link=False, won_house="visit", undo_open=False, twin_marks=False, old_cut=0, left_sold=False,
        run_back="expired", nopost="look", any_size=False,
    )
    return replace(r, **kw)


# -- section 1: reading the upload --------------------------------------------------------

PART = re.compile(rb"FAHT1!([A-Za-z0-9+/]+={0,2})")
FORMAT = 1
T_MIN = int(datetime(2026, 11, 4, tzinfo=UTC).timestamp())
KINDS = set(
    "open close buy quote quote_no buy_yes buy_ok buy_no bid bid_ok post post_ask post_yes post_ok"
    " post_no cancel gone notice own gold letter taken shop recipe cast made end error".split()
)
UNIT_FIELDS = {"qty", "count", "makes"}


class BadUpload(ValueError):
    """A 400 for the whole upload."""


class Bad(ValueError):
    """One record breaks a limit."""


def encode_part(obj: dict) -> str:
    raw = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode()
    return "FAHT1!" + base64.b64encode(zlib.compress(raw)).decode()


def _text(v: str) -> None:
    if len(v) > 300 or "\0" in v:
        raise Bad("text")
    try:
        v.encode("utf-8")
    except UnicodeEncodeError:
        raise Bad("surrogate") from None


def _whole(v: object, lo: int = 0, hi: int = 10**15) -> None:
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise Bad(f"number {v!r}")


def _units(v: object, lo: int = 1) -> None:
    _whole(v, lo, 10_000_000)


def _list(v: object) -> list:
    if not isinstance(v, list) or len(v) > 100:
        raise Bad("list")
    return v


def check_record(r: dict, now: int, rules: Rules) -> None:
    if r.get("k") not in KINDS:
        raise Bad("kind")
    for key, v in r.items():
        if key in ("att",):
            for a in _list(v):
                _whole(a[0])
                if a[1] is not None:
                    _text(a[1])
                _units(a[2])
                if len(a) > 3 and a[3] is not None:
                    _text(a[3])
        elif key in ("need", "back"):
            for a in _list(v):
                _whole(a[0])
                _units(a[1])
        elif key == "rows":
            for a in _list(v):
                _whole(a[0])
                _text(a[1])
                _units(a[2], -10_000_000)
                for x in a[3:6]:
                    _whole(x)
        elif isinstance(v, list):
            for x in _list(v):
                _whole(x)
        elif key == "left" and r["k"] == "letter":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 31:
                raise Bad("left")
        elif key == "count" and v == 0 and rules.count0 == "allow":
            pass
        elif key in UNIT_FIELDS:
            _units(v)
        elif isinstance(v, str):
            _text(v)
        else:
            _whole(v)
    if not T_MIN <= r["t"] <= now + 600:
        raise Bad("time")


@dataclass
class Read:
    records: list[dict] = field(default_factory=list)  # flat, with rid, db, s, n
    states: list[tuple[str, dict]] = field(default_factory=list)
    damaged: int = 0
    skipped: int = 0


# Fields the addon leaves out when they are missing and that this code asks for without looking.
_POST = {"com": 0, "unit": None}
LEFT_OUT = {"post": _POST, "post_yes": _POST, "own": {"price": None, "left": 86400}}


def read_upload(body: bytes, now: int, rules: Rules | None = None) -> Read:
    rules = rules or Rules()
    if len(body) > 5_000_000:
        raise BadUpload("too large")
    found = PART.findall(body)
    if not found:
        raise BadUpload("no data of the addon found")
    if len(found) > 400:
        raise BadUpload("too many parts")
    out = Read()
    total = n_rec = 0
    for b in found:
        try:
            raw = base64.b64decode(b, validate=True)
            d = zlib.decompressobj()
            text = d.decompress(raw, 2_000_000)
            if d.unconsumed_tail or not d.eof:
                raise ValueError("too long or cut")
            obj = json.loads(text)
        except Exception:
            out.damaged += 1
            continue
        total += len(text)
        if total > 60_000_000:
            raise BadUpload("too much after unpacking")
        if obj.get("f", 0) > FORMAT:
            raise BadUpload("this file comes from a newer version of the addon")
        db = obj["db"]
        for s, h in obj.get("s", {}).items():  # the header of a session is its record 0
            out.records.append({"rid": f"{db}-{s}-0", "db": db, "s": int(s), "n": 0, "t": int(s), "k": "session", **h})
        for g, st in (obj.get("st") or {}).items():
            out.states.append((g, st))
        for r in obj.get("r", []):
            n_rec += 1
            if n_rec > 200_000:
                raise BadUpload("too many records")
            try:
                check_record(r, now, rules)
            except (Bad, KeyError, IndexError, TypeError):
                out.skipped += 1
                continue
            base = {**LEFT_OUT.get(r["k"], {}), **r, "db": db}
            rid = f"{db}-{r['s']}-{r['n']}"
            if r["k"] == "shop":  # stored one by one, each with the visit's fields
                visit = {k: v for k, v in base.items() if k != "rows"}
                for i, row in enumerate(r.get("rows", []), 1):
                    out.records.append({**visit, "rid": f"{rid}-{i}", "i": i, "row": row})
            else:
                out.records.append({**base, "rid": rid})
    return out


# -- section 2: whose, where, what --------------------------------------------------------


def market(region, pvp, rp, hc, mode) -> str:
    """accepted | refused | off"""
    if region != "EU":
        return "refused"
    flags = (pvp, rp, hc)
    if any(f for f in flags if f is not None):
        return "refused"
    if all(f is not None for f in flags):
        return "accepted"
    if mode is None:
        return "off"
    return "accepted" if mode == 15 else "refused"


BW_MAPS = {1434, 1446, 1452}
BW_NPC = {15677, 9858, 15681, 8661}
KNOWN_NPC = BW_NPC | {8670, 8669}


def house_of_visit(maps, npc, home: int) -> int | None:
    if BW_MAPS & set(maps or ()) or npc in BW_NPC:
        return BLACKWATER
    if not maps and npc not in KNOWN_NPC:
        return None
    return home


def _house_names() -> dict[str, int]:
    d = json.loads((Path(__file__).parents[3] / "backend/tests/fixtures/house_index.json").read_bytes())
    return {n: a["id"] for a in d["auctions"] if a["id"] in (111, 114, 117) for n in a["name"].values()}


HOUSE_NAMES = _house_names()


def house_of_letter(r: dict, home: int) -> int | None:
    h = HOUSE_NAMES.get(r.get("from") or "")
    if h is not None:
        return h
    if r.get("type") == "seller" and r.get("cut"):
        return home if r["cut"] <= r["bid"] * 5 // 100 else BLACKWATER
    return None


def parse_link(link: str) -> tuple[int, str]:
    f = link.split(":")  # f[0] is "item", so field k is f[k]
    n = int(f[13]) if len(f) > 13 and f[13] else 0
    ids = [int(x) for x in f[14 : 14 + n]]
    return int(f[1]), bonus_key([i for i in ids if i != 3524])


@dataclass
class Known:
    """What the database knows."""

    sku: dict  # (item_id, bonus_key) -> sku_id
    commodity: frozenset
    names: dict  # name in lower case -> set of sku_id
    vendor_list: dict  # item_id -> list price
    blackwater_on: bool = True

    def sku_of(self, link, item=None) -> int | None:
        if link:
            it, key = parse_link(link)
        elif item is not None:
            it, key = item, ""
        else:
            return None
        if it in self.commodity:
            key = ""
        return self.sku.get((it, key))

    def item_of_sku(self, sku: int) -> int | None:
        return next((i for (i, _), s in self.sku.items() if s == sku), None)


# -- store (the three tables, the trades) ---------------------------------------------------


@dataclass
class Link:
    booking: int
    before: core.Trade | None = None  # old values of a row this booking changed


@dataclass
class Store:
    records: dict[str, dict] = field(default_factory=dict)
    decision: dict[str, str] = field(default_factory=dict)
    links: dict[int, dict[str, Link]] = field(default_factory=dict)  # trade id -> record id -> link
    trades: dict[int, core.Trade] = field(default_factory=dict)
    chars: dict[str, dict] = field(default_factory=dict)
    booking: int = 0
    next_id: int = 1
    next_batch: int = 1

    def linked_records(self) -> dict[str, set[int]]:
        out: dict[str, set[int]] = defaultdict(set)
        for tid, rs in self.links.items():
            for rid in rs:
                out[rid].add(tid)
        return out

    def ledger(self) -> list[core.Trade]:
        return core.order(self.trades.values())


def upload(st: Store, body: bytes, now: int, rules: Rules | None = None) -> dict:
    rules = rules or Rules()
    rd = read_upload(body, now, rules)
    cnt = {"new": 0, "known": 0, "changed": 0, "old": 0, "skipped": rd.skipped, "damaged": rd.damaged}
    linked = st.linked_records()
    for r in rd.records:
        if r["t"] < now - 80 * DAY:
            cnt["old"] += 1
            continue
        cur = st.records.get(r["rid"])
        if cur is None:
            st.records[r["rid"]] = r
            cnt["new"] += 1
            if r["rid"] in linked:  # it already has a row in addon_trade
                st.decision[r["rid"]] = "booked"
            if r["k"] == "session" and r["guid"] not in st.chars:
                res = market(r.get("region"), r.get("pvp"), r.get("rp"), r.get("hc"), r.get("mode"))
                st.chars[r["guid"]] = {
                    "name": r["name"], "faction": r["faction"], "house": HOME[r["faction"]],
                    "include": res == "accepted", "market": res, "state": {},
                }
        elif cur != r:
            cnt["changed"] += 1
        else:
            cnt["known"] += 1
    for g, s in rd.states:
        c = st.chars.get(g)
        if c is None:
            continue
        for part, v in s.items():
            old = c["state"].get(part)
            if rules.state == "last" or old is None or v["t"] >= old["t"]:  # CHOICE: the text is silent
                c["state"][part] = v
    return cnt


def maintenance(st: Store, now: int) -> int:
    """Section 9: records are kept 90 days."""
    old = [k for k, r in st.records.items() if r["t"] < now - 90 * DAY]
    for k in old:
        del st.records[k]
        st.decision.pop(k, None)
    return len(old)


def delete_data(st: Store) -> None:
    st.records, st.decision, st.chars = {}, {}, {}


# -- proposals ----------------------------------------------------------------------------


@dataclass
class Row:
    ts: int
    house: int | None
    sku: int | None
    side: str
    qty: int
    total: int
    cut: int = 0
    to_house: int | None = None
    batch: str | None = None
    note: str = ""
    strategy: str | None = None
    source: str = "addon"

    def trade(self, tid: int, batches: dict[str, int]) -> core.Trade:
        n = abs(self.qty)
        return core.Trade(
            trade_id=tid, ts=datetime.fromtimestamp(self.ts, UTC), house_id=self.house, sku_id=self.sku,
            side=self.side, qty=self.qty, unit_price=(2 * self.total + n) // (2 * n), total=self.total,
            cut=self.cut, strategy=self.strategy, batch=None if self.batch is None else batches[self.batch],
            to_house=self.to_house, note=self.note, source=self.source,
        )


@dataclass
class Proposal:
    kind: str  # purchase, sale, craft, merchant, lost, correction
    key: str
    rows: list[Row]
    records: list[str]  # the records that are marked when it is booked
    guid: str = ""
    home: int = 111
    order: tuple = ()
    ask: set[str] = field(default_factory=set)  # open questions: house, sku, hand
    hand: list[int] = field(default_factory=list)
    hand_how: str = ""  # one, several proposals, several rows, units, craft
    change: list[tuple[int, int, int]] = field(default_factory=list)  # (trade id, units, money)
    letter_t: int = 0  # when the letter was first seen (for the 24 hours of 3.9)
    ticked: bool = True
    why: str = ""

    def sig(self):
        return (self.key, [(w.ts, w.house, w.sku, w.side, w.qty, w.total, w.cut) for w in self.rows],
                sorted(self.ask), self.hand, self.change)


@dataclass
class Auction:
    aid: int
    item: int | None
    link: str | None
    name: str | None
    units: int | None  # posted; None: not known
    unit: int | None
    t: int
    end: int
    dep: int | None
    house: int | None
    rid: str
    left: int = 0
    returned: bool = False
    cancel_t: int | None = None
    gone_t: list[int] = field(default_factory=list)
    com: bool | None = None
    known_post: bool = True
    looked: int = 0  # a letter that came before this look takes no units


DUR = {1: 2 * 3600, 2: 8 * 3600, 3: 24 * 3600}


@dataclass
class Letter:
    r: dict
    rids: list[str]
    end: float
    sessions: list[tuple[str, int]]
    seen: int  # `t` of the first record

    @property
    def at(self) -> int:
        return int(self.end - 30 * DAY + 0.5)

    @property
    def units(self) -> int:
        """`count`; if it is 0 or missing, the units inside the letter."""
        return self.r.get("count") or sum(a[2] for a in self.r.get("att") or [])


def natural(rid: str) -> tuple:
    db, *rest = rid.split("-")
    return (int(rest[0]), int(rest[1]), int(rest[2]) if len(rest) > 2 else 0, db)


def content(r: dict) -> tuple:
    if r.get("type"):
        return tuple(r.get(k) for k in ("type", "what", "name", "count", "bid", "buyout", "dep", "cut"))
    # CHOICE: spec 12 says "`what` and the subject"; the record has no subject, so name and goods stand for it
    return (None, r.get("what"), r.get("name"), json.dumps(r.get("att")))


def session_knows(st_heads: dict, a: tuple[str, int], b: tuple[str, int]) -> bool:
    """Does the later session know the earlier one (section 4, last paragraph)?"""
    if a == b:
        return True
    if a[0] != b[0]:
        return False
    db, lo, hi = a[0], min(a[1], b[1]), max(a[1], b[1])
    cur: int | None = hi
    while cur is not None and cur > lo:
        h = st_heads.get((db, cur))
        cur = None if h is None else h.get("prev")
    return cur == lo


def letters_of(recs: list[dict], heads: dict) -> list[Letter]:
    """The letters of one character, equal ones of sessions that did not know each other once."""
    taken: dict[str, int] = {}
    for r in recs:
        if r["k"] == "taken":
            taken.setdefault(f"{r['db']}-{r['of']}", r["t"])
    by_s: dict[tuple[str, int], list[dict]] = defaultdict(list)
    for r in recs:
        if r["k"] == "letter":
            by_s[(r["db"], r["s"])].append(r)
    kept: list[Letter] = []
    for s in sorted(by_s, key=lambda s: (s[1], s[0])):
        pairs = []
        new = by_s[s]
        for i, r in enumerate(new):
            end = r["seen"] + r["left"] * DAY
            for j, k in enumerate(kept):
                if abs(k.end - end) > 10 or content(k.r) != content(r):
                    continue
                if any(session_knows(heads, s, x) for x in k.sessions):
                    continue
                tk = min((taken[x] for x in k.rids if x in taken), default=None)
                if tk is not None and tk < r["t"]:
                    continue
                if r["rid"] in taken and taken[r["rid"]] < k.seen:
                    continue
                pairs.append((abs(k.end - end), i, j))
        used_i: set[int] = set()
        used_j: set[int] = set()
        for _, i, j in sorted(pairs):
            if i in used_i or j in used_j:
                continue
            used_i.add(i)
            used_j.add(j)
            kept[j].rids.append(new[i]["rid"])
            kept[j].sessions.append(s)
            kept[j].seen = min(kept[j].seen, new[i]["t"])
        for i, r in enumerate(new):
            if i not in used_i:
                kept.append(Letter(r, [r["rid"]], r["seen"] + r["left"] * DAY, [s], r["t"]))
    return kept


# -- 3.1 -----------------------------------------------------------------------------------


@dataclass
class Order:
    t: int
    item: int
    qty: int
    house: int | None
    rid: str
    total: int | None = None
    yes_t: int | None = None
    ended: bool = False


@dataclass
class Live:
    t: int
    sku: int | None
    item: int
    qty: int
    total: int
    house: int | None
    rid: str  # buy_ok or bid_ok


@dataclass
class Visit:
    t0: int
    t1: int
    house: int | None


def visits_of(recs: list[dict], home: int) -> tuple[list[Visit], dict[str, int | None]]:
    """The visits, and the house for every record made during one. A second `open` (spec 12
    section 4: "again half a second later if something was missing") belongs to the same visit."""
    out: list[Visit] = []
    of: dict[str, int | None] = {}
    maps, npc = None, None
    cur: Visit | None = None
    rids: list[str] = []

    def end(t):
        nonlocal cur, rids
        if cur is not None:
            cur.t1 = max(cur.t0, t)
            for x in rids:
                of[x] = cur.house
        cur, rids = None, []

    last_s = None
    for r in recs:
        s = (r["db"], r["s"])
        if last_s is not None and s != last_s:
            end(prev_t)
        last_s, prev_t = s, r["t"]
        if r["k"] == "open":
            if cur is not None and r["t"] - cur.t0 <= 2:
                maps, npc = r.get("maps") or maps, r.get("npc") or npc
            else:
                end(r["t"])
                maps, npc = r.get("maps"), r.get("npc")
                cur = Visit(r["t"], r["t"], None)
                out.append(cur)
            cur.house = house_of_visit(maps, npc, home)
        if cur is not None:
            rids.append(r["rid"])
            cur.t1 = r["t"]
        if r["k"] in ("close", "end"):
            end(r["t"])
    if cur is not None:
        end(prev_t)
    return out, of


def live_purchases(recs, house_at, kn: Known, notes: list) -> list[Live]:
    orders: list[Order] = []
    bids: dict[int, dict] = {}
    out: list[Live] = []
    last_t = recs[-1]["t"] if recs else 0
    for r in recs:
        k, t = r["k"], r["t"]
        for o in orders:
            if o.yes_t is not None and not o.ended and t - o.yes_t > 30:
                o.ended = True
                notes.append(("purchase without an answer", o.rid))
        if k == "buy":
            orders = [o for o in orders if o.yes_t is not None]  # drops the newest unconfirmed one
            orders.append(Order(t, r["item"], r["qty"], house_at.get(r["rid"]), r["rid"]))
        elif k == "quote":
            if orders and not orders[-1].ended:
                orders[-1].total = r["total"]
        elif k == "quote_no":
            for o in reversed(orders):
                if o.yes_t is None:
                    orders.remove(o)
                    break
        elif k == "buy_yes":
            for o in reversed(orders):
                if (o.item, o.qty) == (r["item"], r["qty"]) and not o.ended:
                    o.yes_t = t
                    break
        elif k in ("buy_ok", "buy_no"):
            o = next((o for o in reversed(orders) if o.yes_t is not None and not o.ended), None)
            if o is None:
                continue
            o.ended = True
            if k == "buy_no":
                continue
            if o.total is None:
                notes.append(("purchase without a quote", o.rid))
                continue
            out.append(Live(t, kn.sku_of(None, o.item), o.item, o.qty, o.total, o.house, r["rid"]))
        elif k == "bid":
            bids[r["id"]] = r
        elif k == "bid_ok":
            b = bids.pop(r["id"], None)
            if b is not None and b.get("buyout") is not None and b.get("item") is not None and b["amount"] >= b["buyout"]:
                out.append(Live(t, kn.sku_of(b.get("link"), b["item"]), b["item"], 1, b["amount"],
                                house_at.get(b["rid"]), r["rid"]))
    for o in orders:
        if o.yes_t is not None and not o.ended:
            notes.append(("purchase without an answer", o.rid))
    return out


# -- 3.2 -----------------------------------------------------------------------------------


@dataclass
class Group:
    """A purchase (or several) with its letters."""

    lives: list[Live]
    letters: list[Letter]
    t: int
    qty: int
    total: int
    house: int | None
    waits: int = 0  # units of live purchases no letter was seen for
    evidence: list[Letter] = field(default_factory=list)  # rule 3, fewer units

    def rids(self) -> list[str]:
        return [p.rid for p in self.lives] + [x for m in self.letters for x in m.rids]


def _fits(a: int | None, b: int | None) -> bool:
    return a is None or b is None or a == b


def match_letters(lives: list[Live], letters: list[Letter], lh, rules: Rules) -> list[Group]:
    """One character, one item. `lh(letter)`: the house the letter decides."""
    lives = sorted(lives, key=lambda p: (p.t, natural(p.rid)))
    free = sorted(letters, key=lambda m: (m.at, natural(m.rids[0])))
    out: list[Group] = []

    def near(p):
        return [m for m in free if p.t - 60 <= m.at <= p.t + 120 and _fits(p.house, lh(m))]

    def subsets(ms):
        for n in range(1, min(len(ms), 6) + 1):
            yield from itertools.combinations(ms, n)

    rest = []
    for p in lives:  # rule 1
        hit = next((c for c in subsets(near(p))
                    if sum(m.units for m in c) == p.qty and sum(m.r["bid"] for m in c) == p.total), None)
        if hit:
            free = [m for m in free if m not in hit]
            out.append(Group([p], list(hit), p.t, p.qty, p.total, p.house or next((lh(m) for m in hit if lh(m)), None)))
        else:
            rest.append(p)
    left = []
    for p in rest:  # rule 2: only the units add up
        c = [c for c in subsets(near(p)) if sum(m.units for m in c) == p.qty]
        if c:
            hit = min(c, key=lambda c: (abs(sum(m.r["bid"] for m in c) - p.total), len(c)))
            free = [m for m in free if m not in hit]
            out.append(Group([p], list(hit), p.t, p.qty, sum(m.r["bid"] for m in hit),
                             p.house or next((lh(m) for m in hit if lh(m)), None)))
        else:
            left.append(p)
    while left:  # rule 3
        grp, let = [left.pop(0)], []
        grown = True
        while grown:  # CHOICE: "of each other" is read as a chain
            grown = False
            for p in list(left):
                if _fits(p.house, grp[0].house) and any(abs(p.t - q.t) <= 300 for q in grp):
                    grp.append(p)
                    left.remove(p)
                    grown = True
            for m in list(free):
                if _fits(grp[0].house, lh(m)) and (
                    any(abs(m.at - q.t) <= 300 for q in grp)
                    or (rules.leftover == "chain" and any(abs(m.at - q.at) <= 300 for q in let))
                ):
                    let.append(m)
                    free.remove(m)
                    grown = True
        grp.sort(key=lambda p: p.t)
        units, need = sum(m.units for m in let), sum(p.qty for p in grp)
        if let and units >= need:
            out.append(Group(grp, let, grp[0].t, units, sum(m.r["bid"] for m in let),
                             grp[0].house or next((lh(m) for m in let if lh(m)), None)))
            continue
        for i, p in enumerate(grp):  # rule 5, or rule 3 with a letter still missing
            g = Group([p], [], p.t, p.qty, p.total, p.house, waits=p.qty)
            if i == 0 and let:
                g.evidence = let
                g.waits = max(0, p.qty - units)
                if rules.rule3_marks:
                    g.letters = let
            out.append(g)
    for m in free:  # rule 4
        out.append(Group([], [m], m.at, m.units, m.r["bid"], lh(m)))
    return out


# -- 3.3 -----------------------------------------------------------------------------------


@dataclass
class Post:
    r: dict
    house: int | None
    last: int
    asked: bool = False
    yes: bool = False
    dead: bool = False
    ids: list[int] = field(default_factory=list)
    idx: int = -1
    yes_idx: int = -1

    @property
    def missing(self) -> int:
        return (1 if self.r["com"] else self.r["qty"]) - len(self.ids)

    def waiting(self, t: int) -> bool:
        return self.missing > 0 and not self.dead and not (self.asked and not self.yes) and t - self.last <= 60


def name_ids(recs, kn: Known) -> dict[int, int]:
    """Which post each id belongs to: (index of the post record) by id. Two passes: first the ids
    whose item is known (from `post_ok`, else from the first running `own` row), then the others."""
    row: dict[int, dict] = {}
    for r in recs:
        if r["k"] == "own" and not r.get("sold"):
            row.setdefault(r["id"], r)
    posts: list[dict] = []
    oks: list[dict] = []
    visit = 0
    last_s = None
    for i, r in enumerate(recs):
        s = (r["db"], r["s"])
        if s != last_s or r["k"] in ("close", "end"):
            visit, last_s = visit + 1, s
        if r["k"] in ("post", "post_yes"):
            old = next((p for p in reversed(posts) if p["visit"] == visit and r["k"] == "post_yes" and not p["yes"]
                        and all(p["r"].get(x) == r.get(x) for x in ("com", "qty", "unit", "dur"))), None)
            if old:
                old["yes"], old["last"] = True, r["t"]
            else:
                posts.append({"i": i, "r": r, "visit": visit, "last": r["t"], "yes": r["k"] == "post_yes", "n": 1 if r["com"] else r["qty"]})
        elif r["k"] == "post_ok":
            o = row.get(r["id"], {})
            oks.append({"id": r["id"], "t": r["t"], "visit": visit, "i": i, "item": r.get("item", o.get("item")),
                        "link": r.get("link", o.get("link")), "unit": r.get("unit", o.get("price")), "qty": o.get("qty", 0)})
    out: dict[int, int] = {}

    def give(ok, fits):
        c = [p for p in posts if p["visit"] == ok["visit"] and p["i"] < ok["i"] and p["n"] > 0 and ok["t"] - p["last"] <= 60 and fits(p)]
        if c:
            c[0]["n"] -= 1
            c[0]["last"] = max(c[0]["last"], ok["t"])
            out[ok["id"]] = c[0]["i"]
        return bool(c)

    def same(p, ok):
        q = p["r"]
        return q.get("item") == ok["item"] and (not q.get("link") or not ok["link"] or kn.sku_of(q["link"], q["item"]) == kn.sku_of(ok["link"], ok["item"]))

    for ok in oks:
        if ok["item"] is not None:
            units = lambda p: (p["r"]["qty"] if p["r"]["com"] else 1) >= ok["qty"]  # noqa: B023, E731
            give(ok, lambda p: same(p, ok) and p["r"]["unit"] == ok["unit"] and units(p))  # noqa: B023
    for ok in oks:
        if ok["item"] is not None and ok["id"] not in out:
            give(ok, lambda p: p["r"].get("item") is None and p["r"]["unit"] == ok["unit"])  # noqa: B023
    for ok in oks:
        if ok["item"] is None:
            give(ok, lambda p: True)
    return out


def auctions_of(recs, house_at, kn: Known, rules: Rules) -> list[Auction]:
    named = name_ids(recs, kn) if rules.assign == "named" else None
    posts: list[Post] = []
    asks: list[int] = []  # post_ask that found no post yet
    out: dict[int, Auction] = {}
    byid: dict[int, Post] = {}
    sold_seen: dict[int, set] = defaultdict(set)
    beside_rows: dict = defaultdict(list)  # (session, id) -> [(t, units)] of sold rows
    for r in recs:
        if r["k"] == "own" and r.get("sold"):
            beside_rows[(r["db"], r["s"], r["id"])].append((r["t"], r["qty"]))

    def beside(r):  # units of the sold rows of this id in the same look
        return sum(q for t, q in beside_rows[(r["db"], r["s"], r["id"])] if abs(t - r["t"]) <= 2)

    last_s = None
    for i, r in enumerate(recs):
        k, t = r["k"], r["t"]
        s = (r["db"], r["s"])
        if s != last_s:  # a new session: whatever waited is over
            for p in posts:
                p.dead = p.dead or p.missing > 0
            asks, last_s = [], s
        if k == "post":
            p = Post(r, house_at.get(r["rid"]), t, idx=i)
            if asks and t - asks[-1] <= 2:
                asks.pop()
                p.asked = True
            posts.append(p)
        elif k == "post_ask":
            c = [p for p in posts if not p.asked and not p.dead and t - p.r["t"] <= 2 and not p.ids]
            if c:
                c[-1].asked = True
            else:
                asks.append(t)
        elif k == "post_yes":
            p = next((p for p in reversed(posts) if p.asked and not p.yes and not p.dead
                      and all(p.r.get(x) == r.get(x) for x in ("com", "qty", "unit", "dur"))), None)
            if p is None:  # CHOICE: a confirmation without a post is a post
                p = Post(r, house_at.get(r["rid"]), t, asked=True)
                posts.append(p)
            p.yes, p.last, p.yes_idx = True, t, i
            for f in ("item", "link", "name", "dep"):
                if p.r.get(f) is None and r.get(f) is not None:
                    p.r = {**p.r, f: r[f]}
        elif k == "post_no":
            w = [p for p in posts if p.waiting(t)]
            for p in w if rules.post_no == "all" else w[:1]:
                p.dead = True
        elif k in ("close", "end"):
            for p in posts:
                p.dead = p.dead or p.missing > 0
        elif k == "post_ok":
            w = [p for p in posts if p.waiting(t)]
            sku = kn.sku_of(r.get("link"), r.get("item")) if r.get("item") is not None else None
            c = w
            if r.get("item") is not None:
                same = [p for p in w if p.r.get("item") == r["item"]
                        and (not p.r.get("link") or not r.get("link") or kn.sku_of(p.r["link"], p.r["item"]) == sku)]
                both = [p for p in same if p.r["unit"] == r.get("unit")]
                c = both or same or (w if rules.ok_item == "text" else [p for p in w if p.r.get("item") is None])
            if named is not None:
                x = named.get(r["id"])
                c = [p for p in posts if p.idx == x or p.yes_idx == x] if x is not None else []
            if c:
                p = c[0]
                p.ids.append(r["id"])
                p.last = t
                byid[r["id"]] = p
                q = p.r
                units = q["qty"] if q["com"] else 1
                out[r["id"]] = Auction(
                    r["id"], q.get("item") if q.get("item") is not None else r.get("item"), q.get("link") or r.get("link"),
                    q.get("name") or r.get("name"), units, q["unit"], t, t + DUR[q["dur"]], q.get("dep"), p.house,
                    r["rid"], left=units, com=bool(q["com"]),
                )
            elif r.get("item") is not None:  # an auction without a post
                com = r["item"] in kn.commodity
                out[r["id"]] = Auction(r["id"], r["item"], r.get("link"), r.get("name"), None if com else 1, r.get("unit"),
                                       t, t + DAY, None, house_at.get(r["rid"]), r["rid"], left=0 if com else 1,
                                       com=com, known_post=False)
        elif k == "own":
            a = out.get(r["id"])
            if r.get("sold"):
                sold_seen[r["id"]].add((r["qty"], r["price"], (r["t"] + r["left"]) // 60))
                continue
            if a is None:
                sold = beside(r) if rules.nopost != "look" else sum(q for q, _, _ in sold_seen[r["id"]]) if rules.left_sold else 0
                n = r["qty"] + sold
                out[r["id"]] = Auction(r["id"], r["item"], r.get("link"), r.get("name"), n, r["price"],
                                       t if rules.nopost == "look" else t + r["left"] - DAY, t + r["left"],
                                       None, house_at.get(r["rid"]), r["rid"], left=n, com=r["item"] in kn.commodity,
                                       known_post=False, looked=t if rules.nopost == "end24look" else 0)
            elif a.units is None:
                a.units = a.left = r["qty"] + (beside(r) if rules.nopost != "look" else 0)
                a.looked = t if rules.nopost == "end24look" else 0
                a.end = t + r["left"]
                a.name, a.link, a.unit = a.name or r.get("name"), a.link or r.get("link"), a.unit or r["price"]
            elif a.item != r["item"] or a.unit != r["price"] or (
                a.link and r.get("link") and kn.sku_of(a.link, a.item) != kn.sku_of(r["link"], r["item"])
            ):
                a.item, a.link, a.name, a.unit = r["item"], r.get("link"), r.get("name"), r["price"]
                if rules.own_fix == "post":  # the ids of two quick posts were mixed up
                    q = next((p for p in posts if p.r.get("item") == r["item"] and p.r["unit"] == r["price"]
                              and abs(p.last - a.t) <= 60), None)
                    if q is not None:
                        a.units = a.left = q.r["qty"] if q.r["com"] else 1
                        a.dep, a.com, a.house = q.r.get("dep"), bool(q.r["com"]), q.house
                        a.end = a.t + DUR[q.r["dur"]]
                    else:
                        a.units = a.left = r["qty"]
                        a.dep, a.end = None, t + r["left"]
        elif k == "cancel" and r["id"] in out:
            out[r["id"]].cancel_t = t
        elif k == "gone" and r["id"] in out:
            out[r["id"]].gone_t.append(t)
    return sorted(out.values(), key=lambda a: (a.t, natural(a.rid)))


# -- 3.6 -----------------------------------------------------------------------------------


@dataclass
class Cast:
    r: dict
    recipe: dict
    made: list[dict] = field(default_factory=list)
    idx: int = 0


QUIET = {"recipe", "made", "gold", "gone", "notice"}


def casts_of(recs) -> list[Cast]:
    out: list[Cast] = []
    recipes: dict[int, dict] = {}
    for i, r in enumerate(recs):
        if r["k"] == "recipe":
            recipes[r["spell"]] = r
        elif r["k"] == "cast":
            rc = recipes.get(r["spell"])
            if rc is not None:
                out.append(Cast(r, rc, idx=i))
        elif r["k"] == "made" and out and (out[-1].r["db"], out[-1].r["s"]) == (r["db"], r["s"]):
            if r["t"] - out[-1].r["t"] <= 3:
                out[-1].made.append(r)
    return out


def runs_of(recs, casts: list[Cast], decided) -> list[list[Cast]]:
    open_ = [c for c in casts if c.r["rid"] not in decided]
    skip = {c.r["rid"] for c in casts if c.r["rid"] in decided}  # "left out first"
    out: list[list[Cast]] = []
    for c in open_:
        if out:
            a = out[-1][-1]
            if (
                a.r["spell"] == c.r["spell"]
                and (a.r["db"], a.r["s"]) == (c.r["db"], c.r["s"])
                and all(x["k"] in QUIET or x["rid"] in skip for x in recs[a.idx + 1 : c.idx])
            ):
                out[-1].append(c)
                continue
        out.append([c])
    return out


def used_and_made(casts: list[Cast], kn: Known) -> tuple[dict, dict]:
    used: dict = defaultdict(int)
    made: dict = defaultdict(int)
    for c in casts:
        for it, q in c.recipe["need"]:
            used[kn.sku_of(None, it)] += q
        if c.made:
            for m in c.made:
                made[kn.sku_of(m.get("link"), m["item"])] += m["qty"]
                for it, q in m.get("back") or []:
                    used[kn.sku_of(None, it)] -= q
        elif c.recipe.get("item") is not None:
            made[kn.sku_of(None, c.recipe["item"])] += c.recipe["makes"]
    return used, made


# -- 3.7 -----------------------------------------------------------------------------------


@dataclass
class ShopSale:
    rid: str
    t: int
    sku: int
    units: int
    sell: int
    order: tuple
    cancelled: list[tuple[str, int]] = field(default_factory=list)  # (record of the buyback, units)

    def net(self, only=None) -> int:
        return self.units - sum(n for r, n in self.cancelled if only is None or r in only)


@dataclass
class ShopBuy:
    rid: str
    t: int
    sku: int
    units: int
    total: int
    home: int
    order: tuple


def merchant(recs, casts, kn: Known, home: int, gi: int):
    """Sales (with what was bought back) and purchases of one character."""
    sales: list[ShopSale] = []
    buys: list[ShopBuy] = []
    gone: list[tuple] = []
    stack: dict[int, list[list]] = defaultdict(list)  # sku -> [sale, units left]
    for i, r in enumerate(recs):
        if r["k"] != "shop":
            continue
        item, link, units, sell, price, pack = r["row"]
        sku = kn.sku_of(link, item)
        if sku is None:
            continue
        inside = [c for c in casts if (c.r["db"], c.r["s"]) == (r["db"], r["s"]) and r["from"] <= c.r["t"] <= r["t"]]
        used, made = used_and_made(inside, kn)
        net = units + used.get(sku, 0) - made.get(sku, 0)
        if net < 0 and sell:
            s = ShopSale(r["rid"], r["t"], sku, -net, sell, (gi, i))
            sales.append(s)
            stack[sku].append([s, -net])
        elif net < 0:
            gone.append((r["rid"], sku, -net, r["t"]))
        elif net > 0 and price:
            buys.append(ShopBuy(r["rid"], r["from"], sku, net, (2 * net * price + pack) // (2 * pack), home, (gi, i)))
        elif net > 0 and sell:
            n = net
            while n and stack[sku]:
                top = stack[sku][-1]
                k = min(n, top[1])
                top[0].cancelled.append((r["rid"], k))
                top[1] -= k
                n -= k
                if not top[1]:
                    stack[sku].pop()
    return sales, buys, gone


# -- interpret ----------------------------------------------------------------------------


@dataclass
class Result:
    proposals: list[Proposal]
    notes: list
    auctions: dict[str, list[Auction]]
    waiting: list[tuple[str, int, int, int]]  # (guid, sku, units, t) purchases without a letter
    shop_buys: list[ShopBuy]
    twins: dict[str, str]  # record -> decision it should share
    rev: str = ""
    shop_sales: dict[str, tuple] = field(default_factory=dict)  # record -> (ShopSale, home)


def by_character(st: Store):
    heads = {(r["db"], r["s"]): r for r in st.records.values() if r["k"] == "session"}
    out: dict[str, list[dict]] = defaultdict(list)
    for r in st.records.values():
        h = heads.get((r["db"], r["s"]))
        if h is None or r["k"] == "session" or not st.chars.get(h["guid"], {}).get("include"):
            continue
        out[h["guid"]].append(r)
    for rs in out.values():
        rs.sort(key=lambda r: (r["s"], r["n"], r.get("i", 0), r["db"]))
    return dict(sorted(out.items())), heads


def interpret(st: Store, kn: Known, now: int, rules: Rules | None = None) -> Result:
    rules = rules or Rules()
    dec = st.decision
    linked = st.linked_records()
    props: list[Proposal] = []
    notes: list = []
    aucs: dict[str, list[Auction]] = {}
    waiting: list = []
    shop_buys: list[ShopBuy] = []
    shop_sales: dict[str, tuple] = {}
    share_dec: dict[str, str] = {}
    chars, heads = by_character(st)

    def oldtime(t):
        return rules.old_cut and t < now - rules.old_cut * DAY

    for gi, (guid, recs) in enumerate(chars.items()):
        home = st.chars[guid]["house"]
        pos = {r["rid"]: i for i, r in enumerate(recs)}
        visits, house_at = visits_of(recs, home)
        starts = [v.t0 for v in visits]
        letters = letters_of(recs, heads)
        for m in letters:  # a twin of a decided letter is decided too
            d = next((dec[x] for x in m.rids if x in dec), None)
            if d:
                for x in m.rids:
                    if x not in dec:
                        share_dec[x] = m.rids[0]

        def lh(m, home=home):
            return house_of_letter(m.r, home)

        def decided(rids):
            return next((dec[x] for x in rids if x in dec), None)

        def wrong_text(r):
            a = (r.get("att") or [None])[0]
            return bool(a and len(a) > 3 and a[3] and r.get("name") and a[3] != r["name"])

        def visit_house(t):
            i = bisect.bisect_right(starts, t) - 1
            if i >= 0 and t // 60 <= visits[i].t1 // 60:  # "the visit open at that minute"
                return visits[i].house
            return None

        # purchases ------------------------------------------------------------------------
        lives: dict = defaultdict(list)
        for p in live_purchases(recs, house_at, kn, notes):
            lives[p.sku if p.sku is not None else ("item", p.item)].append(p)
        won: dict = defaultdict(list)
        back: list[Letter] = []
        for m in letters:
            r = m.r
            if r.get("type") != "buyer":
                continue
            if wrong_text(r):
                back.append(m)
                continue
            a = (r.get("att") or [None])[0]
            if a is None or not m.units or r.get("bid") is None:
                notes.append(("letter taken before it had loaded", m.rids[0]))
                continue
            sku = kn.sku_of(a[1], a[0])
            won[sku if sku is not None else ("item", a[0])].append(m)
        for key in sorted(set(lives) | set(won), key=str):
            for g in match_letters(lives[key], won[key], lh, rules):
                rids = g.rids()
                sku = key if isinstance(key, int) else None
                if g.waits and sku is not None:
                    waiting.append((guid, sku, g.waits, g.t))
                if not g.lives and g.house is None:  # rule 4: the visit, else the newest bid
                    if rules.won_house == "visit":
                        g.house = visit_house(g.t)
                    if g.house is None:
                        b = [r for r in recs if r["k"] == "bid" and r["amount"] == g.total and r["t"] <= g.t
                             and kn.sku_of(r.get("link"), r.get("item")) == sku]
                        if b:
                            g.house = house_at.get(b[-1]["rid"])
                        elif rules.won_house == "bid":
                            g.house = visit_house(g.t)
                d = decided(rids)
                if d is not None:
                    open_ = [x for x in rids if x not in dec]
                    if d == "booked" and open_:
                        old_l = [p for p in g.lives if p.rid in dec]
                        old_m = [m for m in g.letters if any(x in dec for x in m.rids)]
                        old = match_letters(old_l, old_m, lh, replace(rules, rule3_marks=False))
                        dq = g.qty - sum(x.qty for x in old)
                        dt = g.total - sum(x.total for x in old)
                        tids = sorted(t for x in rids for t in linked.get(x, ()) if t in st.trades and st.trades[t].side == "buy")
                        if (dq or dt) and tids:
                            props.append(Proposal("correction", f"correction:{open_[0]}", [], open_, guid, home,
                                                  (g.t, gi, pos[open_[0]]), change=[(tids[0], dq, dt)]))
                            continue
                    for x in open_:
                        share_dec[x] = next(y for y in rids if y in dec)
                    continue
                if sku is None:
                    notes.append(("item not known yet", rids[0]))
                    continue
                if oldtime(g.t):
                    continue
                house, ask = g.house, set()
                if house is None:
                    if kn.blackwater_on:
                        ask.add("house")
                    else:
                        house = home
                props.append(Proposal(
                    "purchase", f"purchase:{rids[0]}", [Row(g.t, house, sku, "buy", g.qty, g.total)], rids, guid, home,
                    (g.t, gi, pos[rids[0]]), ask, letter_t=0 if g.lives else g.letters[0].seen))

        # own auctions, sales, returned goods -------------------------------------------------
        own = auctions_of(recs, house_at, kn, rules)
        aucs[guid] = own
        todo = [m for m in letters if m.r.get("type") != "buyer"] + back
        joint: dict[str, Auction | None] = {}
        todo_sorted = sorted(todo, key=lambda m: (m.at, pos[m.rids[0]]))
        for m in todo_sorted:
            r, at = m.r, m.at
            if r.get("type") == "seller_temp_invoice":
                notes.append(("not paid out yet", m.rids[0]))
                continue
            if r.get("type") == "seller":
                if not r.get("name") or not m.r.get("count") or r.get("bid") is None:
                    notes.append(("letter taken before it had loaded", m.rids[0]))
                    continue
                n = r["count"]
                h = lh(m)

                def fit(lo, own=own, r=r, at=at, h=h, n=n):
                    return [a for a in own if a.name == r["name"] and a.unit is not None and a.unit * n == r["bid"]
                            and ((a.left or 0) > 0 or rules.any_size and a.units is None) and at - lo <= a.t <= at and _fits(a.house, h)]

                c = fit(27 * 3600) or fit(31 * DAY)
                ask = set()
                sku = None
                if c:
                    skus = {kn.sku_of(a.link, a.item) for a in c}
                    houses = {a.house for a in c if a.house is not None}
                    sku = kn.sku_of(c[0].link, c[0].item)
                    if len(skus) > 1:
                        ask.add("sku")
                    if h is None:
                        h = c[0].house
                        if len(houses) > 1:
                            ask.add("house")
                    left = n
                    for a in c:
                        if a.units is None or at < a.looked:
                            continue
                        k = min(left, a.left)
                        a.left -= k
                        left -= k
                        if not left:
                            break
                else:
                    ids = kn.names.get(r["name"].lower(), set())
                    if len(ids) == 1:
                        sku = next(iter(ids))
                    else:
                        ask.add("sku")
                if h is None:
                    if kn.blackwater_on:
                        ask.add("house")
                    else:
                        h = home
                if decided(m.rids) or oldtime(at):
                    continue
                if sku is None and "sku" not in ask:
                    notes.append(("item not known yet", m.rids[0]))
                    continue
                props.append(Proposal("sale", f"sale:{m.rids[0]}", [Row(at, h, sku, "sell", n, r["bid"], r.get("cut") or 0)],
                                      list(m.rids), guid, home, (at, gi, pos[m.rids[0]]), ask, letter_t=m.seen))
                continue
            if r.get("what") not in ("expired", "cancelled") and m not in back:
                continue  # outbid
            a0 = (r.get("att") or [None])[0]
            if a0 is None:
                notes.append(("letter taken before it had loaded", m.rids[0]))
                continue
            sku = kn.sku_of(a0[1], a0[0])
            n = sum(a[2] for a in r["att"])
            h = lh(m)
            same = [a for a in own if not a.returned and a.units is not None and a.units >= n and a.t <= at + 60
                    and kn.sku_of(a.link, a.item) == sku and _fits(a.house, h)]
            how = {"expired": ["expired"], "cancelled": ["cancelled"]}.get(r.get("what") if m not in back else "", None)
            if how is None:
                how = ["cancelled", "expired"] if rules.wrong_text == "both" else ["expired"]
            hit = None
            if rules.tie == "joint" and m.rids[0] not in joint:
                grp = [m]
                for x in todo_sorted[todo_sorted.index(m) + 1:]:
                    if x.at > at + 60:
                        break
                    y = x.r
                    if y.get("type") in ("seller", "seller_temp_invoice") or not y.get("att") or (y.get("what") not in ("expired", "cancelled") and x not in back):
                        continue
                    if kn.sku_of(y["att"][0][1], y["att"][0][0]) == sku and (y.get("what"), x in back) == (r.get("what"), m in back):
                        grp.append(x)
                pairs = []
                for x in grp:
                    k = sum(a[2] for a in x.r["att"])
                    for a in own:
                        if a.returned or a.units is None or a.units < k or a.t > x.at + 60 or kn.sku_of(a.link, a.item) != sku or not _fits(a.house, lh(x)):
                            continue
                        exact = a.left == k
                        if "cancelled" in how and a.cancel_t is not None and any(x.at - 120 <= g <= x.at + rules.cancel_after for g in a.gone_t):
                            d = min(abs(g - x.at) for g in a.gone_t)
                            pairs.append(((0 if exact else 2), a.left < k, a.left if len(grp) > 1 else 0, d, x.rids[0], a.aid, a))
                        elif "expired" in how and abs(a.end - x.at) <= 600:
                            pairs.append(((0 if exact else 2), a.left < k, 0, abs(a.end - x.at), x.rids[0], a.aid, a))
                        elif "expired" in how and a.t <= x.at < a.end:
                            pairs.append(((1 if len(grp) > 1 else 3) if exact else 4, a.left < k, a.left, abs(a.end - x.at), x.rids[0], a.aid, a))
                used: set[int] = set()
                for *_, rid, aid, a in sorted(pairs, key=lambda z: z[:-1]):
                    if rid in joint or aid in used:
                        continue
                    joint[rid] = a
                    used.add(aid)
                for x in grp:
                    joint.setdefault(x.rids[0], None)
            if rules.tie == "joint":
                hit = joint[m.rids[0]]
                how = []
            if rules.tie == "enough":  # auctions that still have the units first, then the others
                for enough in (True, False):
                    for w in how:
                        s1 = [a for a in same if (a.left >= n) == enough]
                        if w == "cancelled":
                            cs = [[(min(abs(g - at) for g in a.gone_t), a) for a in s1 if a.cancel_t is not None
                                   and any(at - 120 <= g <= at + rules.cancel_after for g in a.gone_t)]]
                        else:
                            cs = [[(abs(a.end - at), a) for a in s1 if abs(a.end - at) <= 600],
                                  [(abs(a.end - at), a) for a in s1 if a.t <= at < a.end]]
                        for c in cs:
                            if c and hit is None:
                                hit = min(c, key=lambda x: (x[1].left != n, x[0]))[1]
                how = []
            for w in how:
                if w == "cancelled":
                    c = [(min(abs(g - at) for g in a.gone_t), a) for a in same if a.cancel_t is not None
                         and any(at - 120 <= g <= at + rules.cancel_after for g in a.gone_t)]
                    if not c and rules.run_back == "all" and len(how) == 1:
                        c = [(abs(a.end - at), a) for a in same if a.t <= at < a.end]
                else:
                    c = [(abs(a.end - at), a) for a in same if (abs(a.end - at) <= 600 if rules.tie != "before" else -60 <= at - a.end <= 600)]
                    if not c:
                        c = [(abs(a.end - at), a) for a in same if a.t <= at < a.end]
                if c:
                    hit = min(c, key=lambda x: (x[1].left != n, x[0]))[1]
                    break
            if hit is not None:
                hit.returned = True
                over = max(0, n - hit.left)
                hit.left = max(0, hit.left - n)
                if over and rules.over:  # sales had taken its units: they came from the others of this price
                    for a in own:
                        if over and a.left and a.unit == hit.unit and a.t <= at and a.house == hit.house and kn.sku_of(a.link, a.item) == sku:
                            k = min(over, a.left)
                            a.left -= k
                            over -= k
            if decided(m.rids) or oldtime(at):
                continue
            if sku is None:
                notes.append(("item not known yet", m.rids[0]))
                continue
            if hit is None or hit.dep is None:
                notes.append(("deposit not known", m.rids[0]))
                continue
            lost = hit.dep - core.share(hit.dep, hit.units - n, hit.units)
            if lost > 0:
                props.append(Proposal("lost", f"lost:{m.rids[0]}", [Row(at, h or hit.house or home, sku, "deposit_lost", n, lost)],
                                      list(m.rids), guid, home, (at, gi, pos[m.rids[0]]), letter_t=m.seen))

        # crafts ---------------------------------------------------------------------------
        casts = casts_of(recs)
        for run in runs_of(recs, casts, dec):
            rids = [c.r["rid"] for c in run]
            if oldtime(run[-1].r["t"]):
                continue
            rc = run[0].recipe
            need: dict[int, int] = defaultdict(int)
            products: set = set()
            out_n = 0
            for c in run:
                for it, q in rc["need"]:
                    need[it] += q
                if c.made:
                    for m in c.made:
                        out_n += m["qty"]
                        products.add((m["item"], m.get("link")))
                        for it, q in m.get("back") or []:
                            need[it] -= q
                elif rc.get("item") is not None:
                    out_n += rc["makes"]
                    products.add((rc["item"], None))
            items = {i for i, _ in products}
            if not out_n or len(items) != 1 or (rc.get("item") is not None and items != {rc["item"]}):
                notes.append(("craft without a product", rids[0]))
                continue
            t = run[-1].r["t"]
            link = next((l for _, l in sorted(products, key=str) if l), None)
            psku = kn.sku_of(link, next(iter(items)))
            ins = {it: q for it, q in need.items() if q > 0}
            skus = {it: kn.sku_of(None, it) for it in ins}
            if not ins:
                notes.append(("craft without a reagent", rids[0]))
                continue
            if psku is None or None in skus.values():
                notes.append(("item not known yet", rids[0]))
                continue
            key = f"craft:{rids[0]}"
            rows = [Row(t, home, skus[it], "craft_in", q, 0, batch=key, strategy="craft") for it, q in sorted(ins.items())]
            rows.append(Row(t, home, psku, "craft_out", out_n, 0, batch=key, strategy="craft"))
            props.append(Proposal("craft", key, rows, rids, guid, home, (t, gi, pos[rids[-1]])))

        # merchant -------------------------------------------------------------------------
        sales, buys, gone = merchant(recs, casts, kn, home, gi)
        shop_buys += [b for b in buys if not oldtime(b.t)]
        notes += [("left the bags at a merchant without a price", rid, sku, n, t) for rid, sku, n, t in gone]
        for s in sales:
            shop_sales[s.rid] = (s, home)
            backs = [r for r, _ in s.cancelled]
            if s.rid not in dec:
                n = s.net()
                if n > 0 and not oldtime(s.t):
                    recs_ = [s.rid] + (sorted(set(backs)) if rules.back_marks else [])
                    props.append(Proposal("merchant", f"merchant:{s.rid}", [Row(s.t, None, s.sku, "vendor_sell", n, n * s.sell)],
                                          recs_, guid, home, (s.t, gi, pos[s.rid])))
            elif dec[s.rid] == "booked":
                new = [(r, n) for r, n in s.cancelled if r not in dec]
                tids = sorted((t for t in linked.get(s.rid, ()) if t in st.trades and st.trades[t].side == "vendor_sell"),
                              key=lambda t: (st.trades[t].house_id != BLACKWATER, t))
                n = sum(k for _, k in new)
                if n and tids:
                    ch, left = [], n
                    for t in tids:
                        k = min(left, st.trades[t].qty)
                        if k:
                            ch.append((t, -k, -k * s.sell))
                            left -= k
                    props.append(Proposal("correction", f"correction:{new[0][0]}", [], [r for r, _ in new], guid, home,
                                          (s.t, gi, pos[new[0][0]]), change=ch))
                elif rules.vendor_rest == "open" and not new and not rules.remake:
                    have = sum(st.trades[t].qty for t in tids)
                    if tids and s.net() > have and not oldtime(s.t):
                        k = s.net() - have
                        props.append(Proposal("merchant", f"merchant:{s.rid}", [Row(s.t, None, s.sku, "vendor_sell", k, k * s.sell)],
                                              [s.rid], guid, home, (s.t, gi, pos[s.rid]), why="rest"))
    props.sort(key=lambda p: (p.order, p.key))
    hand_rows(st, props, kn, rules)
    preselect(props)
    rev = hashlib.sha256(repr([p.sig() for p in props]).encode()).hexdigest()[:16]
    return Result(props, notes, aucs, waiting, shop_buys, share_dec, rev, shop_sales)


# -- 3.9 -----------------------------------------------------------------------------------


def hand_rows(st: Store, props: list[Proposal], kn: Known, rules: Rules) -> None:
    free = {t.trade_id: t for t in st.trades.values() if not st.links.get(t.trade_id) and t.source != "addon-fill"}

    def tm(t):
        return int(t.ts.timestamp())

    def ok(p: Proposal, t: core.Trade) -> bool:
        w = p.rows[0]
        if t.side != w.side or t.sku_id != w.sku:
            return False
        if w.house is not None and t.house_id != w.house and "house" not in p.ask:
            return False
        if "house" in p.ask and t.house_id not in (p.home, BLACKWATER):
            return False
        if w.house is None and w.side == "vendor_sell" and t.house_id not in (p.home, BLACKWATER):
            return False
        lo = w.ts - DAY
        hi = max(w.ts, p.letter_t) + DAY
        return lo <= tm(t) <= hi

    def ref(p):  # the moment the user would have logged it
        return max(p.rows[0].ts, p.letter_t)

    cand = [p for p in props if p.kind in ("purchase", "sale", "merchant", "lost") and p.rows[0].sku is not None
            and not p.why]
    # one row and one proposal
    pairs = []
    for p in cand:
        w = p.rows[0]
        for t in free.values():
            if t.qty == w.qty and ok(p, t):
                pairs.append(((t.total, t.cut) != (w.total, w.cut), abs(tm(t) - ref(p)), p.key, t.trade_id, p))
    pairs.sort(key=lambda x: x[:4])
    for _, _, _, tid, p in pairs:
        if p.hand or tid not in free:
            continue
        p.hand, p.hand_how = [tid], "one"
        del free[tid]
    # one row and neighbouring purchases or sale letters
    gone: set[str] = set()
    for t in sorted(free.values(), key=lambda t: (t.ts, t.trade_id)):
        c = sorted((p for p in cand if p.kind in ("purchase", "sale") and not p.hand and p.key not in gone and ok(p, t)
                    and not (p.ask - {"house"})), key=lambda p: p.order)
        best = None
        same = [p for p in c if p.rows[0].total * t.qty == t.total * p.rows[0].qty]  # of the row's price
        sets = {"price": [same, c], "all": [c]}.get(rules.neighbours)
        if sets is None:  # "char": of one character and price, of one character, of the price, all
            gs = sorted({p.guid for p in c})
            sets = [[p for p in same if p.guid == g] for g in gs] + [same] + [[p for p in c if p.guid == g] for g in gs] + [c]
        for c in sets:  # noqa: B020, PLW2901
            for i in range(len(c)):
                n = 0
                for j in range(i, len(c)):
                    n += c[j].rows[0].qty
                    if n >= t.qty:
                        if n == t.qty and j > i:
                            money = sum(p.rows[0].total for p in c[i : j + 1]) != t.total
                            d = min(abs(ref(p) - tm(t)) for p in c[i : j + 1])
                            if best is None or (money, d) < best[0]:
                                best = ((money, d), i, j)
                        break
            if best:
                break
        if best:
            run = c[best[1] : best[2] + 1]
            f = run[0]
            last = run[-1].rows[0].ts if f.kind == "sale" and rules.merged_sale == "last" else f.rows[0].ts
            f.rows = [replace(f.rows[0], ts=last, house=t.house_id, total=sum(p.rows[0].total for p in run),
                              cut=sum(p.rows[0].cut for p in run), qty=t.qty)]
            f.records = [x for p in run for x in p.records]
            f.letter_t = max(p.letter_t for p in run)
            f.hand, f.hand_how = [t.trade_id], "several proposals"
            f.ask = set()
            gone |= {p.key for p in run[1:]}
            del free[t.trade_id]
    props[:] = [p for p in props if p.key not in gone]
    cand = [p for p in cand if p.key not in gone]
    # neighbouring rows that add up to one letter
    for p in cand:
        if p.hand or not p.letter_t or p.kind not in ("sale", "purchase"):
            continue
        w = p.rows[0]
        c = sorted((t for t in free.values() if ok(p, t)), key=lambda t: (t.ts, t.trade_id))
        for i in range(len(c)):
            n = 0
            for j in range(i, len(c)):
                n += c[j].qty
                if n >= w.qty:
                    break
            if n == w.qty and j > i and len({t.house_id for t in c[i : j + 1]}) == 1:
                p.hand, p.hand_how = [t.trade_id for t in c[i : j + 1]], "several rows"
                for t in c[i : j + 1]:
                    del free[t.trade_id]
                break
    # they do not fit: the nearest row, and a question
    pairs = sorted((rules.unfit != "near" and p.rows[0].total * t.qty != t.total * p.rows[0].qty, abs(tm(t) - ref(p)), p.key, t.trade_id)
                   for p in cand if not p.hand for t in free.values() if ok(p, t))
    bykey = {p.key: p for p in cand}
    if rules.unfit in ("all", "each"):  # every proposal it may belong to asks and names the rows ("each": only the best one)
        for _, _, key, tid in pairs:
            p = bykey[key]
            if p.hand and (p.hand_how != "units" or rules.unfit == "each"):
                continue
            p.hand, p.hand_how = [*p.hand, tid], "units"
            p.ask.add("hand")
        pairs = []
    for _, _, key, tid in pairs:
        p = bykey[key]
        if p.hand or tid not in free:
            continue
        p.hand, p.hand_how = [tid], "units"
        p.ask.add("hand")
        del free[tid]
    # the house: the hand row answers it
    for p in cand:
        if p.hand and p.hand_how in ("one", "several rows") and "house" in p.ask:
            p.ask.discard("house")
            p.rows[0].house = st.trades[p.hand[0]].house_id
    # crafts
    crafts = [p for p in props if p.kind == "craft"]
    if rules.hand_craft == "fit":  # one hand craft and one entry, or neighbouring entries that add up to it
        fits = []  # every hand craft with one entry or neighbouring entries that add up to it, the nearest first
        for t in (t for t in free.values() if t.side == "craft_out"):
            c = sorted((p for p in crafts if not p.hand and (p.rows[-1].sku, p.rows[-1].house) == (t.sku_id, t.house_id)
                        and abs(tm(t) - p.rows[-1].ts) <= DAY), key=lambda p: p.order)
            for i in range(len(c)):
                n = 0
                for j in range(i, len(c)):
                    n += c[j].rows[-1].qty
                    if n >= t.qty:
                        if n == t.qty:
                            fits.append((min(abs(p.rows[-1].ts - tm(t)) for p in c[i : j + 1]), j - i, t.trade_id, c[i : j + 1]))
                        break
        for _, _, tid, run in sorted(fits, key=lambda x: x[:3]):
            if tid in free and not any(p.hand for p in run):
                for p in run:
                    p.hand, p.hand_how = [tid], "craft"
                del free[tid]
        pairs = sorted((abs(tm(t) - p.rows[-1].ts), p.key, t.trade_id) for p in crafts if not p.hand for t in free.values()
                       if t.side == "craft_out" and (t.sku_id, t.house_id) == (p.rows[-1].sku, p.rows[-1].house) and abs(tm(t) - p.rows[-1].ts) <= DAY)
        byk = {p.key: p for p in crafts}
        for _, key, tid in pairs:
            p = byk[key]
            if rules.unfit in ("all", "each"):
                if p.hand and rules.unfit == "each":
                    continue
                p.hand, p.hand_how = [*p.hand, tid], "craft"
                p.ask.add("hand")
                continue
            if p.hand or tid not in free:
                continue
            p.hand, p.hand_how = [tid], "craft"
            p.ask.add("hand")
            del free[tid]
        return
    pairs = []
    for p in crafts:
        w = p.rows[-1]
        for t in free.values():
            if t.side == "craft_out" and (t.sku_id, t.house_id) == (w.sku, w.house) and abs(tm(t) - w.ts) <= DAY:
                pairs.append((abs(tm(t) - w.ts), p.key, t.trade_id))
    byk = {p.key: p for p in crafts}
    for _, key, tid in sorted(pairs):
        p = byk[key]
        if p.hand or tid not in free:
            continue
        p.hand, p.hand_how = [tid], "craft"
        del free[tid]


def preselect(props: list[Proposal]) -> None:
    """Section 6: ticked from the start, but for an open question or an open purchase before it (3.8)."""
    waiting: dict[int, int] = {}  # sku -> earliest time of a purchase or craft that is not ticked
    for p in props:
        p.ticked = not p.ask
        if p.kind in ("sale", "craft", "merchant") and p.ticked:
            needs = [w.sku for w in p.rows if w.side in ("sell", "craft_in", "vendor_sell")]
            if any(s in waiting and waiting[s] <= p.rows[0].ts for s in needs):
                p.ticked = False
                p.why = p.why or "open purchase"
        if not p.ticked and p.kind in ("purchase", "craft"):
            s = p.rows[-1].sku
            waiting[s] = min(waiting.get(s, 10**12), p.rows[-1].ts)


# -- 3.8 -----------------------------------------------------------------------------------


@dataclass
class New:
    row: Row
    key: str  # the proposal, or "" for rows of `fill` for an existing trade
    records: list[str]
    kind: str = ""  # move, shop, list, none: rows of `fill`
    no: int = 0  # booking number of a row that is made again


def fill(existing: list[core.Trade], new: list[New], homes: dict, linked_now: set[int], kn: Known,
         shop: list[ShopBuy], costs: dict, rules: Rules, limit: dict[int, int] | None, recs_of: dict[int, list[str]]):
    """Walks through the trades and the accepted rows in time order and adds what is missing.
    `existing`: without the old guesses. `homes`: trade id or proposal key -> home house.
    `limit`: hand trade -> units earlier guesses had given it (None: find out).
    Returns (rows, missing units of hand trades, used shop records, ledger)."""
    rows = [n for n in new if n.row.house is not None]
    vendor = [n for n in new if n.row.house is None]
    shop = sorted(shop, key=lambda b: (b.t, b.order))
    used: dict[str, New] = {}
    for _ in range(len(shop) + 2):
        batches: dict[str, int] = {}
        items: list = [(int(t.ts.timestamp()), 0, t.trade_id, t) for t in existing]
        items += [(b.row.ts, 1, -1, b) for b in used.values()]
        items += [(n.row.ts, 1, i, n) for i, n in enumerate(rows)]
        items += [(n.row.ts, 1, len(rows) + i, n) for i, n in enumerate(vendor)]
        items.sort(key=lambda x: x[:3])
        led = core.Ledger()
        b_cost: dict[int, int] = {}
        b_out: set[int] = set()
        out: list[New] = []
        lack: dict[int, int] = {}
        again = False
        tid = itertools.count(PROVISIONAL)

        def held(h, s, led=led):
            p = led.positions.get((h, s))
            return p.qty if p else 0

        def put(n: New, led=led, b_cost=b_cost, b_out=b_out, out=out, batches=batches, tid=tid):
            w = n.row
            if w.batch is not None:
                batches.setdefault(w.batch, 10**12 + len(batches))
            core.apply(led, w.trade(next(tid), batches), b_cost, b_out)
            out.append(n)

        for ts, _, _, x in items:
            is_new = isinstance(x, New)
            w = x.row if is_new else x
            house = w.house if is_new else w.house_id
            sku = w.sku if is_new else w.sku_id
            home = homes.get(x.key if is_new else x.trade_id) or (house if house in (111, 114) else 111)
            if is_new and w.side == "vendor_sell" and house is None:  # only units the ledger holds
                n = w.qty
                done = 0
                for h in (home, BLACKWATER):
                    k = min(n - done, held(h, sku))
                    if k > 0:
                        tot = core.share(w.total, done + k, w.qty) - core.share(w.total, done, w.qty)
                        put(New(replace(w, house=h, qty=k, total=tot), x.key, x.records, no=x.no))
                        done += k
                continue
            take = w.qty if w.side in ("sell", "vendor_sell", "craft_in", "move") else (-w.qty if w.side == "adjust" and w.qty < 0 else 0)
            miss = take - held(house, sku)
            if take and miss > 0:
                hand = not is_new and x.trade_id not in linked_now
                if hand:
                    lack[x.trade_id] = miss
                    if limit is not None and miss > limit.get(x.trade_id, 0):
                        raise core.LedgerError(x.trade_id, f"hand trade {x.trade_id} ({w.side} {take} of {sku}) would lack {miss} units")
                rec = x.records if is_new else recs_of.get(x.trade_id, [])
                key = x.key if is_new else ""
                other = BLACKWATER if house in (111, 114) else home
                k = min(miss, held(other, sku))  # 1. move between the home house and Blackwater
                if k > 0:
                    put(New(Row(ts - 1, other, sku, "move", k, 0, to_house=house, source="addon-fill"), key, rec, "move"))
                    miss -= k
                if miss > 0:  # 2. goods bought at a merchant
                    b = next((b for b in shop if b.sku == sku and b.rid not in used and b.t < ts
                              and (rules.shop_house == "any" or b.home == home)), None)
                    if b is not None:
                        used[b.rid] = New(Row(b.t, house, sku, "buy", b.units, b.total), key, [b.rid, *rec], "shop")
                        again = True
                        break
                it = kn.item_of_sku(sku)
                if miss > 0 and w.side == "craft_in" and it in kn.vendor_list:  # 3. list price
                    put(New(Row(ts - 1, house, sku, "buy", miss, miss * kn.vendor_list[it], note="vendor reagent",
                                source="addon-fill"), key, rec, "list"))
                    miss = 0
                if miss > 0:  # 4. nothing known
                    c = costs.get((house, sku), 0)
                    put(New(Row(ts - 1, house, sku, "adjust", miss, miss * c, note="no purchase known",
                                source="form" if c else "addon-fill"), key, rec, "none"))
            if is_new:
                put(x)
            else:
                core.apply(led, x, b_cost, b_out)
        if not again:
            return out, lack, used, led
    raise RuntimeError("fill does not end")


# -- section 4: booking --------------------------------------------------------------------


class Conflict(Exception):
    pass


class NoAnswer(Exception):
    """400: a proposal booked without the answer to its question."""


def snapshot(st: Store):
    return (dict(st.trades), {k: dict(v) for k, v in st.links.items()}, dict(st.decision), st.booking, st.next_id, st.next_batch)


def restore(st: Store, s) -> None:
    st.trades, st.links, st.decision, st.booking, st.next_id, st.next_batch = s


def book(st: Store, kn: Known, now: int, rev: str, answers: dict[str, dict], rules: Rules | None = None, costs=None) -> dict:
    s = snapshot(st)
    try:
        return _book(st, kn, now, rev, answers, rules or Rules(), costs or {})
    except Exception:
        restore(st, s)
        raise


def _money(t: core.Trade, qty: int, total: int, **kw) -> core.Trade:
    return replace(t, qty=qty, total=total, unit_price=(2 * total + qty) // (2 * qty) if qty > 0 else 0, **kw)


def _book(st: Store, kn: Known, now: int, rev: str, answers: dict[str, dict], rules: Rules, costs: dict) -> dict:
    res = interpret(st, kn, now, rules)
    if res.rev != rev:
        raise Conflict
    st.booking += 1
    no = st.booking
    new: list[New] = []
    marks: dict[str, str] = {}
    link: list[tuple[int, list[str]]] = []
    changed: dict[int, core.Trade] = {}
    delete: set[int] = set()
    homes: dict = {}
    lost: dict = defaultdict(list)
    taken_rows: set[int] = set()

    def cur(tid):
        return changed.get(tid, st.trades[tid])

    for p in res.proposals:
        a = answers.get(p.key)
        if a is None:
            continue
        if a["do"] == "leave":
            marks.update({r: "left" for r in p.records})
            continue
        homes[p.key] = p.home
        open_q = set(p.ask)
        rows = [replace(w) for w in p.rows]
        if a.get("house_id") is not None:
            open_q.discard("house")
            for w in rows:
                w.house = a["house_id"]
        if a.get("sku_id") is not None:
            open_q.discard("sku")
            rows[0].sku = a["sku_id"]
        hand = a.get("hand")
        if hand is not None:
            open_q.discard("hand")
        elif p.hand:
            hand = "mine" if p.hand_how == "craft" else "take"
        if open_q:
            raise NoAnswer(f"{p.key}: {sorted(open_q)}")
        marks.update({r: "booked" for r in p.records})
        if p.kind == "correction":
            for tid, dq, dt in p.change:
                t = cur(tid)
                q, tot = t.qty + dq, max(0, t.total + dt)
                if q <= 0 and rules.zero == "delete":
                    delete.add(tid)
                    continue
                changed[tid] = _money(t, q, tot)
                link.append((tid, p.records))
            continue
        if p.hand and p.hand_how == "units" and hand in ("take", "mine"):
            tid = a.get("row", p.hand[0])
            if tid in taken_rows:
                raise NoAnswer(f"{p.key}: row {tid} was taken by another proposal")
            taken_rows.add(tid)
            p.hand = [tid]
        if p.hand and hand in ("take", "mine"):
            if hand == "take":
                w = rows[0]
                if p.hand_how == "units" or len(p.hand) == 1:
                    tid = p.hand[0]
                    t = cur(tid)
                    n = w.qty
                    move = [x for x in st.trades.values() if x.side == "move" and t.side == "buy" and x.ts == st.trades[tid].ts
                            and x.sku_id == t.sku_id and x.qty == st.trades[tid].qty and x.house_id == t.house_id
                            and not st.links.get(x.trade_id)]
                    changed[tid] = _money(t, n, w.total, cut=w.cut, ts=datetime.fromtimestamp(w.ts, UTC))
                    if move:
                        m = move[0]
                        changed[m.trade_id] = replace(m, qty=n, ts=datetime.fromtimestamp(w.ts, UTC))
                        link.append((m.trade_id, p.records))
                else:
                    done = 0
                    for tid in p.hand:
                        t = cur(tid)
                        tot = core.share(w.total, done + t.qty, w.qty) - core.share(w.total, done, w.qty)
                        cut = core.share(w.cut, done + t.qty, w.qty) - core.share(w.cut, done, w.qty)
                        changed[tid] = _money(t, t.qty, tot, cut=cut, ts=datetime.fromtimestamp(w.ts, UTC))
                        done += t.qty
            for tid in p.hand:
                link.append((tid, p.records))
                if p.kind == "craft" and rules.batch_link:  # CHOICE: the whole craft is no hand row any more
                    link += [(x.trade_id, p.records) for x in st.trades.values() if x.batch == st.trades[tid].batch and x.trade_id != tid]
            continue
        if p.kind == "lost":
            w = rows[0]
            lost[(w.sku, w.house, core.realm_day(datetime.fromtimestamp(w.ts, UTC)))].append((p, w))
            continue
        for w in rows:
            new.append(New(w, p.key, p.records))
    for (sku, house, _), ps in lost.items():  # one row per item, house and realm day
        last = max(ps, key=lambda x: x[1].ts)
        w = Row(last[1].ts, house, sku, "deposit_lost", sum(x.qty for _, x in ps), sum(x.total for _, x in ps))
        new.append(New(w, last[0].key, [r for p, _ in ps for r in p.records]))
    vendor_recs = {n.key: n.records for n in new if n.row.house is None}
    out = write(st, kn, res, new, marks, link, changed, delete, homes, costs, rules, no)
    # a merchant's sale of units the ledger does not hold stays open
    got = {k for k in vendor_recs if any(st.trades.get(t) and st.trades[t].side == "vendor_sell" for r in vendor_recs[k]
                                         for t in st.linked_records().get(r, ()))}
    for k, rs in vendor_recs.items():
        if k not in got:
            for r in rs:
                st.decision.pop(r, None)
    return out


def write(st, kn, res: Result, new, marks, link, changed, delete, homes, costs, rules, no) -> dict:
    """The one `store.change`: old guesses go, missing units are found again, all is written."""
    guesses = {t.trade_id for t in st.trades.values() if t.source == "addon-fill"}
    before = {tid: st.trades[tid] for tid in changed}
    free_again: set[str] = set()
    done: set[str] = set()
    if rules.remake:
        new = list(new)
        yes = {r for r, d in {**st.decision, **marks}.items() if d == "booked"}
        buy_recs = {b.rid for b in res.shop_buys}
        for tid, rs in list(st.links.items()):
            t = st.trades.get(tid)
            if t is None or t.source != "addon":
                continue
            if t.side == "vendor_sell":
                rid = next((r for r in rs if r in res.shop_sales), None)
                if rid is None:
                    continue
                guesses.add(tid)
                changed.pop(tid, None)
                delete.discard(tid)
                link = [x for x in link if x[0] != tid]
                if rid not in done:
                    done.add(rid)
                    x, home = res.shop_sales[rid]
                    n = x.net(only=yes)
                    if n > 0:
                        homes[f"again:{rid}"] = home
                        new.append(New(Row(x.t, None, x.sku, "vendor_sell", n, n * x.sell), f"again:{rid}",
                                       [rid] + sorted({r for r, _ in x.cancelled if r in yes}), no=min(k.booking for k in rs.values())))
            elif t.side == "buy" and set(rs) & buy_recs:
                guesses.add(tid)
                free_again |= set(rs) & buy_recs
    old = [t for t in st.trades.values() if t.trade_id not in guesses]
    linked_old = {tid for tid, rs in st.links.items() if rs}
    guid_home = {}
    chars, heads = by_character(st)
    recs_of: dict[int, list[str]] = {}
    for tid, rs in st.links.items():
        if tid not in st.trades:
            continue
        recs_of[tid] = sorted(rs)
        for rid in rs:
            r = st.records.get(rid)
            h = heads.get((r["db"], r["s"])) if r else None
            if h:
                guid_home[tid] = st.chars[h["guid"]]["house"]
    # what earlier guesses had given the rows logged by hand
    open_shop = [b for b in res.shop_buys if b.rid not in st.decision or b.rid in free_again]
    for r in free_again:
        st.decision.pop(r, None)
    limit = fill(old, [], guid_home, linked_old, kn, open_shop, {}, rules, None, recs_of)[1]
    cand = [changed.get(t.trade_id, t) for t in old if t.trade_id not in delete]
    linked_now = linked_old | {tid for tid, _ in link}
    for tid, rs in link:
        recs_of[tid] = sorted(set(recs_of.get(tid, [])) | set(rs))
    rows, _, used, _ = fill(cand, new, {**guid_home, **homes}, linked_now, kn, open_shop, costs, rules, limit, recs_of)
    rows = sorted(enumerate(rows), key=lambda x: (x[1].row.ts, x[1].kind != "", x[0]))
    # write
    for tid in guesses | delete:
        st.trades.pop(tid, None)
        st.links.pop(tid, None)
    st.trades.update({k: v for k, v in changed.items() if k not in delete})
    batches: dict[str, int] = {}
    for _, n in rows:
        w = n.row
        if w.batch is not None and w.batch not in batches:
            batches[w.batch] = st.next_batch
            st.next_batch += 1
        t = w.trade(st.next_id, batches)
        if w.side == "deposit_lost":
            t = replace(t, strategy=_oldest_strategy(st, w))
        st.trades[t.trade_id] = t
        for rid in n.records:
            st.links.setdefault(t.trade_id, {})[rid] = Link(n.no or no)
        st.next_id += 1
    if rules.remake:
        linked = st.linked_records()
        for rid in done:
            if not linked.get(rid):
                for r in [rid] + [x for x, _ in res.shop_sales[rid][0].cancelled]:
                    st.decision.pop(r, None)
    for b in used:
        marks[b] = "booked"
    for tid, rs in link:
        for rid in rs:
            st.links.setdefault(tid, {}).setdefault(rid, Link(no, before.get(tid)))
    st.decision.update(marks)
    if rules.remake:  # a sale of which nothing is left: all its records are open again
        linked = st.linked_records()
        for rid in done:
            if not linked.get(rid):
                for r in [rid] + [x for x, _ in res.shop_sales[rid][0].cancelled]:
                    if not linked.get(r):
                        st.decision.pop(r, None)
    if rules.twin_marks:
        for rid, like in res.twins.items():
            if like in st.decision and rid not in st.decision:
                st.decision[rid] = st.decision[like]
                for rs in st.links.values():
                    if like in rs:
                        rs.setdefault(rid, Link(rs[like].booking))
    core.validate(st.trades.values())
    return {"rows": len(rows), "changed": len(changed), "deleted": len(delete), "booking": no}


def _oldest_strategy(st: Store, w: Row) -> str | None:
    led = core.replay(st.trades.values(), datetime.fromtimestamp(w.ts, UTC))
    p = led.positions.get((w.house, w.sku))
    return p.lots[0].strategy if p and p.lots else None


def undo(st: Store, kn: Known, now: int, booking: int, rules: Rules | None = None) -> dict:
    rules = rules or Rules()
    s = snapshot(st)
    try:
        return _undo(st, kn, now, booking, rules)
    except Exception:
        restore(st, s)
        raise


def _undo(st: Store, kn: Known, now: int, booking: int, rules: Rules) -> dict:
    guesses = {t.trade_id for t in st.trades.values() if t.source == "addon-fill"}
    if rules.remake:
        shop = {r["rid"] for r in st.records.values() if r["k"] == "shop"}
        guesses |= {tid for tid, rs in st.links.items() if tid in st.trades and st.trades[tid].side == "buy"
                    and st.trades[tid].source == "addon" and set(rs) & shop}
    delete: set[int] = set()
    changed: dict[int, core.Trade] = {}
    reopen: set[str] = set()
    for tid, rs in list(st.links.items()):
        if tid not in st.trades or tid in guesses:
            continue
        mine = {rid: k for rid, k in rs.items() if k.booking == booking}
        if not mine:
            continue
        old = next((k.before for k in mine.values() if k.before is not None), None)
        written_by = min(k.booking for k in rs.values())
        if old is not None and (written_by < booking or old.source != "addon"):
            if rules.undo_fix == "old" or not any(k.before is None for k in rs.values()):
                changed[tid] = old
                reopen |= {rid for rid, k in rs.items() if k.booking > booking} | set(mine) if rules.undo_open else set(mine)
                continue
        delete.add(tid)
        reopen |= set(rs) if rules.undo_open else set(mine)
    for tid in delete:
        st.trades.pop(tid)
        st.links.pop(tid, None)
    for tid, t in changed.items():
        st.trades[tid] = t
        st.links[tid] = {r: k for r, k in st.links[tid].items() if (k.booking < booking if rules.undo_open else k.booking != booking)}
        if not st.links[tid]:
            del st.links[tid]
    still = {rid for tid, rs in st.links.items() if tid not in guesses for rid in rs}
    for rid in reopen:
        if rid not in still:
            st.decision.pop(rid, None)
    for rid, d in list(st.decision.items()):  # records marked by this booking without a row left
        pass
    res = interpret(st, kn, now, rules)
    homes: dict = {}
    write(st, kn, res, [], {}, [], {}, set(), homes, {}, rules, st.booking)
    return {"deleted": len(delete), "changed": len(changed)}


def not_booked(st: Store) -> list[str]:
    """ "Records that were left, and booked ones whose trades were deleted by hand"."""
    linked = st.linked_records()
    return [r for r, d in st.decision.items() if d == "left" or r not in linked]


def put_back(st: Store, rids: list[str]) -> None:
    for r in rids:
        st.decision.pop(r, None)


# -- section 5 -----------------------------------------------------------------------------


def last_mail(st: Store, guid: str) -> int:
    return (st.chars[guid]["state"].get("mail") or {}).get("t", 0)


def stock(st: Store, kn: Known, now: int, res: Result | None = None, rules: Rules | None = None) -> dict[int, dict]:
    rules = rules or Rules()
    res = res or interpret(st, kn, now, rules)
    game: dict[int, int] = defaultdict(int)
    for g, c in st.chars.items():
        if not c["include"]:
            continue
        for part in ("bags", "bank", "mail"):
            for item, link, q in (c["state"].get(part) or {}).get("rows", []):
                s = kn.sku_of(link, item)
                if s is not None:
                    game[s] += q
    for g, own in res.auctions.items():
        for a in own:
            s = kn.sku_of(a.link, a.item)
            if s is None or not a.left or last_mail(st, g) > a.end + DAY:
                continue
            game[s] += a.left
    for g, s, n, t in res.waiting:
        if last_mail(st, g) <= t + DAY:
            game[s] += n
    led = core.replay(st.trades.values())
    have: dict[int, int] = defaultdict(int)
    for p in led.open_positions():
        have[p.sku_id] += p.qty
    open_ = {w.sku for p in res.proposals for w in p.rows}
    return {s: {"ledger": have.get(s, 0), "game": game.get(s, 0),
                "diff": None if s in open_ else have.get(s, 0) - game.get(s, 0)}
            for s in sorted(set(have) | set(game)) if have.get(s) or game.get(s)}


def wallet(st: Store, res: Result, rules: Rules | None = None) -> tuple[int, int]:
    """(copper, time) of the proposed wallet entry."""
    rules = rules or Rules()
    n, t = 0, 0
    for g, c in st.chars.items():
        if not c["include"]:
            continue
        s = c["state"]
        n += (s.get("gold") or {}).get("v", 0) + (s.get("mail") or {}).get("gold", 0)
        t = max(t, (s.get("gold") or {}).get("t", 0), (s.get("mail") or {}).get("t", 0))
        for a in res.auctions.get(g, []):
            if a.dep is None or not a.left or last_mail(st, g) > a.end + DAY:
                continue
            if rules.dep_open == "whole":
                n += a.dep
            elif rules.dep_open == "untouched":
                n += a.dep if a.left == a.units else 0
            else:
                n += core.share(a.dep, a.left, a.units)
    return n, t
