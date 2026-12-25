"""Heavy and hostile files of the addon, and what they cost the server (spec 13 section 1).

The heavy ones are the evenings of a trader who does nothing else. Nobody plays the hostile ones:
they are made by hand to keep the server busy or to fill its memory, and each of them is within
the limits of the reader or just above. `test_import_load` sends a small one of each through the
import. This sends them in full size, with the ledger of years beside them, and prints what each
step takes:

    DATABASE_URL=... uv run python -m tests.addon.heavy [NAME or NAME:SIZE, of SHAPES] ...

It empties the database, and it needs Linux.
"""

from __future__ import annotations

import base64
import json
import multiprocessing
import os
import random
import socket
import sys
import tempfile
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from itertools import batched
from multiprocessing.context import SpawnProcess
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
import uvicorn
from fastapi.testclient import TestClient

from fah.addon.chunks import MAX_NUMBER, MAX_TEXT
from fah.addon.model import DAY, Catalogue
from fah.addon.store import MAX_RECORDS
from fah.config import Settings
from fah.db.migrate import migrate
from tests.addon.records import ALDA, HOUR, NOW, T0, Play, link
from tests.test_api import CSRF, PASSWORD, _settings

SWORD = 41
NAMES = {i: f"Item {i:03}" for i in range(1, 41)} | {SWORD: "Sword"}
SKUS = {(i, ""): i for i in range(1, 41)} | {(SWORD, str(100 + i)): 100 + i for i in range(100)}
CATALOGUE = Catalogue(
    skus=SKUS,
    items={sku: item for (item, _), sku in SKUS.items()},
    commodities=frozenset(range(1, 11)),  # the reagents
    names={
        name.lower(): {sku for (i, _), sku in SKUS.items() if i == item}
        for item, name in NAMES.items()
    },
    begins={},
    vendor_prices={},
    vendor_sell={},
)


# --- files -------------------------------------------------------------------------------


def packed(body: dict[str, Any]) -> bytes:
    """One part of the saved file."""
    text = json.dumps({"f": 1, "a": "1.0", "db": "AAAA0001"} | body, separators=(",", ":"))
    return b'"FAHT1!' + base64.b64encode(zlib.compress(text.encode())) + b'",\n'


def written(*plays: Play, at_once: int = 500) -> bytes:
    """The saved file with these sessions as the addon writes it: parts of 500 records, each with
    the headers of its sessions, and in the last one what the characters hold."""
    out = []
    for db in dict.fromkeys(p.db for p in plays):
        mine = {p.number: p for p in plays if p.db == db}
        states: dict[str, dict[str, Any]] = {}
        for p in mine.values():
            if p.state:
                states.setdefault(p.header["guid"], {}).update(p.state)
        records = [r for p in mine.values() for r in p.records]
        idle = {str(s): p.header for s, p in mine.items() if not p.records}
        for first in range(0, max(len(records), 1), at_once):
            some = records[first : first + at_once]
            heads = {str(s): mine[s].header for s in sorted({r["s"] for r in some})}
            last = first + at_once >= len(records)
            more = {"s": heads | idle, "st": states} if last else {"s": heads}
            out.append(packed({"db": db, "r": some} | more))
    return b"".join(out)


def goods(item: int) -> dict[str, Any]:
    return {"item": item, "link": link(item), "name": NAMES[item]}


def posted(p: Play, t: int, auction: int, item: int, unit: int) -> None:
    """One unit posted, and its answer."""
    p.add(t, "post", qty=1, unit=unit, dur=3, dep=60, **goods(item))
    p.add(t, "post_ok", id=auction, unit=unit, **goods(item))


# The fields of letters for `Play.letter`.


def won(item: int, qty: int, total: int) -> dict[str, Any]:
    named = {"what": "won", "type": "buyer", "name": NAMES[item], "inside": NAMES[item]}
    return named | {"goods": [(item, qty)], "count": qty, "bid": total}


def sold(name: str, total: int) -> dict[str, Any]:
    cut = total // 20
    return {"what": "sold", "type": "seller", "name": name, "count": 1, "bid": total, "cut": cut}


def back(item: int, qty: int) -> dict[str, Any]:
    name = NAMES[item]
    return {"what": "expired", "name": name, "inside": name, "goods": [(item, qty)]}


def days() -> list[Play]:
    """A session on each of the last 60 days."""
    plays: list[Play] = []
    for day in range(60):
        begin = NOW - T0 - (60 - day) * DAY + 100
        plays.append(Play(begin, prev=plays[-1] if plays else None))
    return plays


# --- heavy ones --------------------------------------------------------------------------

Letters = list[tuple[int, dict[str, Any]]]  # when they come, and their fields


def fetch(p: Play, t: int, due: Letters) -> Letters:
    """Opens and empties the letters that have come by then, and returns the others."""
    here = [p.letter(t, came, **letter) for came, letter in due if came <= t]
    for record in here:
        p.taken(t, record)
    return [(came, letter) for came, letter in due if came > t]


def evenings(n: int = 17) -> list[bytes]:
    """Evenings of 300 purchases, 200 crafts of what was bought and 300 postings. A third of
    these sells, the rest comes back a day later: about 400 letters."""
    rnd = random.Random(2)
    plays: list[Play] = []
    due: Letters = []
    auction = 0
    for day in range(n):
        t = NOW - T0 - (n - day) * DAY + 100
        p = Play(t, prev=plays[-1] if plays else None)
        plays.append(p)
        for i in range(10):
            p.recipe(t, 901 + i, 11 + i, 1, [(1 + i, 3), (1 + (i + 1) % 10, 1)])
        t += 60
        due = fetch(p, t, due)
        p.open(t)
        for i in range(300):
            item, qty, t = 1 + i % 10, rnd.randrange(5, 60), t + 7
            total = qty * (100 + item + day % 3)
            p.buy(t - 2, qty, total, item)
            due.append((t, won(item, qty, total)))
        t += 60
        due = fetch(p, t, due)
        p.close(t)
        for i in range(200):
            t += 2
            p.cast(t, 901 + i // 20, 1, 11 + i // 20)
        p.open(t)
        for i in range(300):
            item, t, auction = 11 + i // 20 if i < 200 else 21 + i % 20, t + 1, auction + 1
            price = 20_000 + 100 * item + day % 5
            posted(p, t, auction, item, price)
            p.add(t, "own", id=auction, sold=0, qty=1, price=price, left=DAY - 1, **goods(item))
            if rnd.random() < 0.33:
                due.append((t + rnd.randrange(HOUR, DAY - 60), sold(NAMES[item], price)))
            else:
                due.append((t + DAY - 60, back(item, 1)))
        p.close(t)
        p.add(t, "end")
    return [written(*plays)]


def merchants(n: int = 6_000) -> list[bytes]:
    """Goods made and sold to a merchant one by one, over 60 days."""
    plays = days()
    for i in range(n):
        p = plays[i * 60 // n]
        t = p.number - T0 + 4 * (i % (n // 60)) + 10
        if not p.records:
            p.recipe(t, 901, 11, 1, [(1, 3)])
        p.cast(t + 3, 901, 1, 11)
        line = [11, link(11), -1, 50, 0, 1]
        visit = {"from": T0 + t + 4, "after": p.n, "npc": 1, "rows": [line]}
        p.add(t + 4, "shop", **visit, rise=50, fall=0)
    return [written(*plays)]


def small_lots(n: int = 6_000) -> list[bytes]:
    """Purchases of five units and their letters, over 60 days."""
    plays = days()
    for p in plays:
        due: Letters = []
        t = p.number - T0
        p.open(t)
        for i in range(n // 60):
            item, t = 1 + i % 10, t + 7
            total = 5 * (100 + item)
            p.buy(t - 2, 5, total, item)
            due.append((t, won(item, 5, total)))
        fetch(p, t + 60, due)
        p.close(t + 60)
    return [written(*plays)]


# --- hostile ones: a loop inside a loop --------------------------------------------------


def two_computers(n: int = 4_000) -> list[bytes]:
    """Both show the same letters, all of one content and one second."""
    plays = [Play(), Play(5, db="BBBB0002")]
    for p in plays:
        for _ in range(n):
            p.letter(100_000, 5_000, **sold(NAMES[20], 100))
    return [written(*plays)]


def equal_letters(n: int = 12_000) -> list[bytes]:
    """Letters of one content over 60 days."""
    plays = days()
    for i in range(n):
        p = plays[i % 60]
        t = p.number - T0
        p.letter(t + 10, t - 10, **sold(NAMES[20], 100))
    return [written(*plays)]


def one_minute(n: int = 5_000) -> list[bytes]:
    """Purchases and letters of one minute, and hardly any letter fits a purchase."""
    p = Play()
    p.open(0)
    for i in range(n):
        p.buy(i % 58, 3 + i % 5, 1_000)
    for i in range(n):
        p.letter(9_000, i % 60, **won(1, 2 + i % 3, 700))
    return [written(p)]


def purchase_chain(n: int = 12_000) -> list[bytes]:
    """Purchases of one item without letters, each five seconds after the one before."""
    p = Play()
    p.open(0)
    for i in range(n):
        p.buy(5 * i, 10, 9_590)
    return [written(p)]


def no_answers(n: int = 40_000) -> list[bytes]:
    """Orders of one minute that got no answer."""
    p = Play()
    p.open(0)
    for i in range(n // 2):
        p.add(i // 1_000, "buy", item=1, qty=10)
        p.add(i // 1_000, "buy_yes", item=1, qty=10)
    return [written(p)]


def no_numbers(n: int = 40_000) -> list[bytes]:
    """Postings of one minute that got no number."""
    p = Play()
    p.open(0)
    for i in range(n):
        p.add(i // 1_000, "post", qty=5, unit=1_000 + i, dur=3, dep=5, **goods(20))
    return [written(p)]


def two_houses(n: int = 10_000) -> list[bytes]:
    """As many auctions as sales in one minute, half of them on the other house, and all so cheap
    that no house takes a cut: no rule can tell whose sale a letter is."""
    p = Play()
    for h, where in enumerate(({}, {"npc": 15677, "maps": (1434, 1415)})):
        p.open(30 * h, **where)  # type: ignore[arg-type]
        for i in range(n // 2):
            posted(p, 30 * h, 1 + 2 * i + h, 20, 6)
        p.close(30 * h + 5)
    for _ in range(n - 1):
        p.letter(100_000, 5_000, **sold(NAMES[20], 6))
    return [written(p)]


def one_second(n: int = 30_000) -> list[bytes]:
    """Sales of one second, of which the ledger holds nothing."""
    p = Play()
    for _ in range(n):
        p.letter(100_000, 5_000, **sold(NAMES[20], 100))
    return [written(p)]


def characters(n: int = 10_000) -> list[bytes]:
    """A character for each session."""
    plays = []
    for i in range(n):
        p = Play(i - DAY, guid=f"Player-4711-0B{i:06X}")
        p.letter(i - DAY + 9, i - DAY, **sold(NAMES[20], 100))
        plays.append(p)
    return [written(*plays)]


# --- hostile ones: short to write, long in memory ----------------------------------------


def many(n: int, kind: str, fields: Callable[[int], dict[str, Any]]) -> bytes:
    """A file with records of one kind, a thousand in each session."""
    plays = [Play(20 * i - 20 * DAY) for i in range((n + 999) // 1_000)]
    for i in range(n):
        p = plays[i // 1_000]
        p.add(p.number - T0 + 5, kind, **fields(i))
    return written(*plays)


def letters(n: int, fields: Callable[[int], dict[str, Any]]) -> bytes:
    return many(n, "letter", lambda i: {"seen": T0 - 20 * DAY, "left": 29.5} | fields(i))


def full_letters(n: int = 40_000) -> list[bytes]:
    """Sixteen goods in each letter, no two alike, and the tool knows none of them."""

    def of(i: int) -> dict[str, Any]:
        slots = range(1_000 + 16 * i, 1_016 + 16 * i)
        return {"what": "expired", "att": [[k, f"item:{k}", 5, f"Thing {k}"] for k in slots]}

    return [letters(n, of)]


def long_texts(n: int = 40_000) -> list[bytes]:
    """One wide character makes all characters of its text four bytes long."""
    wide = "\N{GRINNING FACE}" + "x" * (MAX_TEXT - 7)
    names = ("type", "what", "from", "name")
    return [letters(n, lambda i: {name: f"{i:06}{wide}" for name in names})]


def full_recipes(n: int = 40_000) -> list[bytes]:
    """Thirty reagents in each record: no text makes more lists and numbers."""
    return [many(n, "recipe", lambda i: {"spell": i, "need": [[999, 999]] * 30})]


def full_bags(n: int = 100) -> list[bytes]:
    """Characters whose bags, bank and mailbox hold as much as the limit of all of them allows."""
    plays = []
    for i in range(n):
        p = Play(i - DAY, guid=f"Player-4711-0B{i:06X}", db=f"FILE{i // 10:04}")
        rows = [[999, None, 999]] * 900
        p.state = {part: {"t": NOW - HOUR, "rows": rows} for part in ("bags", "bank", "mail")}
        plays.append(p)
    return [written(*plays)]


def all_full() -> list[bytes]:
    """As much as the server keeps of one user: content, states, and nearly 20,000 sessions."""
    idle = [written(*(Play(i - k * DAY) for i in range(9_800))) for k in (30, 25)]
    return full_recipes() + full_bags() + idle


# --- hostile ones: short to write, long to answer ----------------------------------------


def sales(n: int = 60_000) -> list[bytes]:
    """Short letters, and each is an entry of its own."""
    return [letters(n, lambda i: sold(NAMES[11 + i % 30], 100 + i))]


def variants(n: int = 60_000) -> list[bytes]:
    """Sales of which each has another name, and asks which one of a hundred skus it was."""
    return [letters(n, lambda i: sold(f"Sword {i}", 100))]


def strange_names(n: int = 40_000) -> list[bytes]:
    """Sales of items with names of twenty words, and the tool knows none of them."""
    return [letters(n, lambda i: sold(" ".join(f"{i:x}{c}" for c in "abcdefghijklmnopqrst"), 100))]


def long_recipes(n: int = 29_800) -> list[bytes]:
    """Crafts of 300 recipes in turn, with thirty reagents each that the ledger does not hold:
    two short records are 61 trades. With more than 60,000 of them in one session none would keep
    its content."""
    p = Play()
    for spell in range(300):
        p.recipe(0, spell, 40, 1, [(item, 1) for item in range(1, 31)])
    for i in range(n):
        p.cast(10 + 10 * i, i % 300, 1, 40)
    return [written(p)]


def rich(n: int = 30_000) -> list[bytes]:
    """The letters of one purchase, each with the most money that a record can name."""
    p = Play()
    p.open(0)
    p.buy(5, 10, 1_000)
    for i in range(n):
        p.letter(400, 7 + i // 1_000, **won(1, 11, MAX_NUMBER))
    return [written(p)]


# --- above a limit -----------------------------------------------------------------------


def long_lists(n: int = 2_000) -> list[bytes]:
    """Letters with 500 goods and recipes with 500 reagents."""
    goods = {"what": "expired", "att": [[1, None, 1, None]] * 500}
    recipe = {"spell": 1, "need": [[1, 1]] * 500}
    return [letters(n, lambda i: goods), many(n, "recipe", lambda i: recipe)]


def many_lines(n: int = 7_800) -> list[bytes]:
    """Visits to a merchant with 500 lines each."""
    p = Play()
    rows = [[11, None, -1, 50, 0, 1]] * 500
    for i in range(n):
        p.add(i, "shop", **{"from": T0 + i, "after": 0, "rows": rows, "rise": 25_000, "fall": 0})
    return [written(p, at_once=100)]


def many_sessions(n: int = 1_000_000) -> list[bytes]:
    """Headers without records."""
    heads = ((str(T0 - DAY + i), {"guid": ALDA}) for i in range(n))
    parts = batched(heads, 40_000, strict=False)
    return [b"".join(packed({"r": [], "s": dict(part)}) for part in parts)]


SHAPES: dict[str, Callable[..., list[bytes]]] = {
    make.__name__: make
    for make in (
        evenings,
        merchants,
        small_lots,
        two_computers,
        equal_letters,
        one_minute,
        purchase_chain,
        no_answers,
        no_numbers,
        two_houses,
        one_second,
        characters,
        full_letters,
        long_texts,
        full_recipes,
        full_bags,
        all_full,
        sales,
        variants,
        strange_names,
        long_recipes,
        rich,
        long_lists,
        many_lines,
        many_sessions,
    )
}


# --- the real API ------------------------------------------------------------------------


def write_items(conn: psycopg.Connection) -> None:
    """The items of `CATALOGUE`."""
    for item, name in NAMES.items():
        conn.execute(
            "INSERT INTO item (item_id, name, is_commodity) VALUES (%s, %s, %s)",
            (item, name, item in CATALOGUE.commodities),
        )
    for (item, bonus), sku in SKUS.items():
        conn.execute(
            "INSERT INTO sku (sku_id, item_id, bonus_key) VALUES (%s, %s, %s)", (sku, item, bonus)
        )
    conn.execute("SELECT setval('sku_sku_id_seq', 1000)")


@dataclass
class Seen:
    """The answers that a user gets."""

    uploads: list[Any]
    inbox: Any
    preview: Any
    booked: Any
    after: Any  # the inbox of after the booking
    undone: Any  # and of after its undo; the same as `after` when nothing was written


Client = httpx.Client | TestClient


def ask(client: Client, method: str, path: str, **sent: Any) -> Any:
    """The answer to a request, with its time and size. `HTTPStatusError` when it is refused."""
    begin = time.perf_counter()
    r = client.request(method, f"/api/addon/{path}", **sent)
    spent, size = time.perf_counter() - begin, len(r.content) / 1e6
    print(f"{method} {path}: {r.status_code} after {spent:.1f} s, {size:.1f} MB", flush=True)
    if r.status_code != 200:
        print(f"    {r.text}", flush=True)
    return r.raise_for_status().json()


def visit(client: Client, files: list[bytes]) -> Seen:
    """Uploads the files in as many steps as they need, books every entry that asks nothing, and
    undoes it."""
    uploads = []
    for raw in files:
        uploads.append(ask(client, "POST", "upload", content=raw))
        while uploads[-1]["left_over"]:
            uploads.append(ask(client, "POST", "upload", content=raw))
    inbox = ask(client, "GET", "inbox")
    asks = {"questions", "hand", "after", "short"}
    answers = {e["key"]: {"do": "book"} for e in inbox["entries"] if not asks & e.keys()}
    print(f"    {len(inbox['entries'])} entries, {len(answers)} to be booked", flush=True)
    body = {"rev": inbox["rev"], "answers": answers, "costs": {}, "stock": {}, "wallet": False}
    preview = ask(client, "POST", "book?dry_run=true", json=body)
    booked = ask(client, "POST", "book", json=body)
    after = undone = ask(client, "GET", "inbox")
    if booked["booking"] is not None:
        [last] = (b for b in after["bookings"] if b["booking"] == booked["booking"])
        ask(client, "POST", "undo", json={"booking": last["booking"], "at": last["at"]})
        undone = ask(client, "GET", "inbox")
    return Seen(uploads, inbox, preview, booked, after, undone)


# --- by hand -----------------------------------------------------------------------------


def fill(conn: psycopg.Connection) -> None:
    """Empties the database. Then as many items as a server knows, the ledger of 250 days with
    150,000 trades and two links each, and as many records as the server keeps beside those of a
    file. Their content is gone, and they are older than all of the files, so those are
    proposed."""
    conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
    migrate(conn)
    write_items(conn)
    conn.execute(
        "INSERT INTO item (item_id, name, name_i18n) SELECT i, 'Thing ' || i,"
        " (SELECT jsonb_object_agg(l, 'Thing ' || i || ' of ' || l) FROM generate_series(1, 12) l)"
        " FROM generate_series(100001, 125000) i"
    )
    conn.execute("INSERT INTO sku (item_id) SELECT item_id FROM item WHERE item_id > 100000")
    conn.execute(
        "INSERT INTO trade (user_id, ts, house_id, sku_id, side, qty, unit_price, total, cut,"
        " source) SELECT 1, to_timestamp(%s - (150000 - i) * 144), 111, 21 + i / 2 %% 20,"
        " CASE i %% 2 WHEN 0 THEN 'buy' ELSE 'sell' END, 5, 100, 500, i %% 2 * 25, 'addon'"
        " FROM generate_series(0, 149999) i",
        (NOW,),
    )
    conn.execute(
        "INSERT INTO addon_character (guid, user_id, name, faction, house_id, include)"
        " VALUES (%s, 1, 'Testalda Beispiel', 'Alliance', 111, true)",
        (ALDA,),
    )
    first, each = NOW - 90 * DAY, (MAX_RECORDS - 65_000) // 73
    conn.execute(
        "INSERT INTO addon_record (user_id, record_id, guid, ts, kind, decision, payload)"
        " SELECT 1, 'OLD00001-' || %(first)s + s * 30000 || '-' || n, %(guid)s,"
        " to_timestamp(%(first)s + s * 30000 + n), CASE n WHEN 0 THEN 'session' ELSE 'letter' END,"
        " CASE WHEN n BETWEEN 1 AND 4110 THEN 'booked' END,"
        " CASE n WHEN 0 THEN jsonb_build_object('guid', %(guid)s::text) END"
        " FROM generate_series(0, 72) s, generate_series(0, %(each)s) n",
        {"guid": ALDA, "first": first, "each": each},
    )
    conn.execute(
        "INSERT INTO addon_trade (trade_id, user_id, record_id, booking)"
        " SELECT trade_id, 1, 'OLD00001-' || %s + trade_id %% 73 * 30000 || '-'"
        " || trade_id / 73 * 2 + n, 1 + trade_id / 600 FROM trade, generate_series(1, 2) n",
        (first,),
    )
    conn.execute("ANALYZE")


def memory(name: str) -> int:
    """`VmRSS` of this process, or `VmHWM`, its peak, in MB."""
    status = Path("/proc/self/status").read_text()
    return int(status.split(f"{name}:")[1].split()[0]) // 1024


def watched(name: str, step: Callable[..., Any]) -> Callable[..., Any]:
    """The same step, but it says what it took: seconds, and the most memory of the process."""

    def run(*args: Any, **kwargs: Any) -> Any:
        Path("/proc/self/clear_refs").write_text("5")  # the peak begins anew
        begin = time.perf_counter()
        try:
            return step(*args, **kwargs)
        finally:
            spent = time.perf_counter() - begin
            print(f"    {name:12} {spent:6.2f} s {memory('VmHWM'):5} MB", flush=True)

    return run


def serve(settings: Settings, port: int) -> None:
    """`fah api`, at the time of the files."""
    from fah.addon import booking, inbox, plans, store
    from fah.api import addon
    from fah.api.app import create_app

    patch = pytest.MonkeyPatch()
    patch.setattr(addon, "utc_now", lambda: datetime.fromtimestamp(NOW, UTC))
    for module, names in {
        store: ("save", "load", "gaps", "bookings", "newest", "apply"),
        addon: ("interpret", "item_fields", "JSON"),
        booking: ("review", "book", "undo"),
        plans: ("fitting",),
        inbox: ("page", "preview"),
    }.items():
        for name in names:
            patch.setattr(module, name, watched(name, getattr(module, name)))
    print(f"the API at rest: {memory('VmRSS')} MB", flush=True)
    app = create_app(replace(settings, alert_timer=False))  # its work would count as the import's
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def log_in(client: httpx.Client, server: SpawnProcess) -> None:
    """As soon as the server answers."""
    while server.is_alive():
        try:
            r = client.post("/api/login", json={"username": "admin", "password": PASSWORD})
        except httpx.ConnectError:
            time.sleep(0.2)
        else:
            client.headers["Cookie"] = r.headers["set-cookie"].split(";")[0]  # for HTTPS only
            return
    sys.exit("the server has ended before it answered")


def main() -> None:
    settings = _settings(Path(tempfile.mkdtemp()), os.environ["DATABASE_URL"])
    for given in sys.argv[1:] or ["evenings"]:
        name, _, size = given.partition(":")
        files = SHAPES[name](int(size)) if size else SHAPES[name]()
        print(f"--- {given}: files of {[len(raw) for raw in files]} bytes", flush=True)
        with psycopg.connect(settings.database_url.get(), autocommit=True) as conn:
            fill(conn)
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            port = free.getsockname()[1]
        server = multiprocessing.get_context("spawn").Process(target=serve, args=(settings, port))
        server.start()
        try:
            base = f"http://127.0.0.1:{port}"
            with httpx.Client(base_url=base, headers=CSRF, timeout=600) as client:
                log_in(client, server)
                visit(client, files)
        except httpx.HTTPError as error:
            print(f"    the visit ends here: {error!r}", flush=True)
        finally:
            server.kill()
            server.join()


if __name__ == "__main__":
    main()
