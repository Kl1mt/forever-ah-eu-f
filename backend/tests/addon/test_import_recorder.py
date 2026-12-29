"""What the real addon writes is what the import reads (spec 13 section 11).

The other tests of the import take records that `records.Play` writes, as its author thought that
the addon writes them. Here a player (`trader.py`) plays evenings with the addon itself in the fake
client. Its records must be those that `Play` writes for the same evening, and what the import
makes of them must be what really happened.

More evenings of chance: `uv run python -m tests.addon.test_import_recorder FIRST LAST`.
"""

from __future__ import annotations

import base64
import json
import random
import re
import sys
import zlib
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field, replace
from functools import cache, partial
from typing import Any

import pytest

from fah.addon.booking import book, defaults, review
from fah.addon.chunks import Part, read_parts
from fah.addon.interpret import interpret
from fah.addon.model import DAY, Opened, read_link
from tests.addon.records import (
    AGILITY,
    ALDA,
    BAG,
    BERT,
    BOLT,
    CATALOGUE,
    CLOTH,
    HEALING,
    HOUR,
    LEATHER,
    ORK,
    SCALE,
    STEW,
    SWORD,
    T0,
    THREAD,
    TUNIC,
    World,
)
from tests.addon.trader import (
    BREW,
    RECIPES,
    SENDER,
    SEW_BAG,
    SEW_BOLT,
    Auction,
    Entry,
    Good,
    Person,
    Trader,
)

cloth, leather, bolt, bag = (CLOTH, ""), (LEATHER, ""), (BOLT, ""), (BAG, "")
agility, healing = (TUNIC, AGILITY), (TUNIC, HEALING)
COMMODITIES = (CLOTH, LEATHER, SCALE, STEW)

# What `Play` fills in as it likes. No reader may ask for it.
MADE_UP = {"open": {"fac", "gold", "probe"}, "made": {"op"}, "shop": {"npc"}}


# --- evenings ---------------------------------------------------------------------------------


def purchases(t: Trader) -> None:
    """Two equal ones, one whose price rises, one that fails, one of 20 stacks, one without an
    answer, three before the first answer, and one whose answer the player does not wait for. Of
    the last one nobody has seen the letter."""
    t.open()
    t.buy(CLOTH, 10, 200)
    t.buy(CLOTH, 10, 200)
    t.buy(LEATHER, 20, 4_000, 4_100)
    t.buy(SCALE, 5, 700, answer="no")
    t.buy(SCALE, 400, 50_000)
    t.buy(STEW, 7, 100, answer="none")
    t.buy_at_once((CLOTH, 10, 210), (LEATHER, 20, 4_000), (CLOTH, 10, 190))
    t.buy(SCALE, 3, 301, answer="late")
    t.wait(30)
    t.mail()
    t.open()
    t.buy(LEATHER, 20, 4_000, 4_100)
    t.close()


def bids(t: Trader) -> None:
    """At the buyout, below it, won or not, and without a word of the client about the auction. One
    seller gives up. The letters of the lower bids come while the player takes the others."""
    t.open()
    t.bid(agility, 9_000, 9_000)
    t.bid(healing, 5_000, 12_000, back="outbid", answered=True)
    t.bid(agility, 5_100, 12_000, back="cancelled")
    t.bid(healing, 6_000, 12_000)
    t.bid(bag, 4_000, 4_000)
    t.bid(bag, 4_100, 4_100, known=False)
    t.bid(bag, 3_000, 4_000, known=False)
    t.close()
    t.wait(HOUR - 6)
    t.mail()
    t.wait(60)
    t.mail()


def goods(t: Trader) -> None:
    """Something to post."""
    t.open()
    t.buy(CLOTH, 100, 2_000)
    t.buy(LEATHER, 50, 9_000)
    for good in (bag, bag, bag, bag, bag, agility, agility, healing):
        t.bid(good, 4_000, 4_000)
    t.close()
    t.mail()


def posts(t: Trader) -> None:
    """One after the other: ids with and without a name, questions of the game, and refusals."""
    goods(t)
    t.open(late=True)
    t.post(cloth, 30, 40)
    t.post(cloth, 20, 41, known=False)
    t.post(agility, 2, 20_000)
    t.post(healing, 1, 21_000, asked=True)
    t.post(cloth, 10, 42, asked=True)
    t.post(cloth, 5, 40, made=0)
    t.post(bag, 5, 9_000, made=3)
    t.look_at_own()
    t.close()


def quick_posts(t: Trader) -> None:
    """The answers come when the last one is clicked."""
    goods(t)
    t.open()
    t.posts((cloth, 30, 40), (leather, 20, 300), (bag, 3, 9_000))
    t.posts((cloth, 10, 45), (cloth, 10, 40), known=False)
    t.wait(5)
    t.look_at_own()


def closed_at_once(t: Trader) -> None:
    """The player closes the window with the last click, and the ids come after that. Of the bags
    two were up by then. In the end some goods are sold, some came back, and some are still up."""
    goods(t)
    t.open()
    [a], _ = t.posts((cloth, 30, 40), (leather, 20, 300), leaves=True)
    t.open()
    t.post(bag, 5, 9_000, made=2, leaves=True)
    t.wait(HOUR)
    t.sell((a, 12))
    t.wait(DAY)
    t.mail()
    t.open()
    t.post(leather, 30, 250, leaves=True)


def sales(t: Trader) -> None:
    """In parts, two auctions in one letter, by a bid, cancelled, with and without a bid on it, and
    expired."""
    goods(t)
    t.open()
    [a] = t.post(cloth, 40, 50)
    [b] = t.post(cloth, 40, 50)
    t.post(cloth, 20, 60, lasts=2)
    [c, d] = t.post(bag, 2, 9_000, start=6_000)
    t.sell((a, 10))
    t.wait(100)
    t.sell((a, 5), (b, 7))
    t.wait(10)
    t.look_at_own()
    t.close()
    t.wait(HOUR)
    t.sell((a, 25))
    t.sell((c, 1), price=7_000)
    t.open()
    t.cancel(b)
    t.cancel(d, cost=600)
    t.close()
    t.wait(HOUR + 600)
    t.mail()
    t.logout()
    t.wait(DAY)
    t.login()
    t.mail()


def letters(t: Trader) -> None:
    """Seen and left, then taken in two more sessions."""
    t.open()
    t.buy(CLOTH, 100, 2_000)
    t.buy(LEATHER, 30, 6_000)
    t.close()
    t.mail(take=0)
    t.reload()
    t.mail(take=1)
    t.reload()
    t.mail()


def many_letters(t: Trader) -> None:
    """More than 500 records: the file has a part that is finished."""
    t.open()
    for i in range(80):
        t.buy(CLOTH, 10 + i % 3, 200 + i % 2)
    t.close()
    t.mail(take=25)
    t.mail()


def crafts(t: Trader) -> None:
    """Broken off, while an auction ends, with a product that varies, with a reagent saved, and
    after a /reload."""
    t.open()
    t.buy(CLOTH, 40, 800)
    t.buy(STEW, 20, 400)
    t.close()
    t.mail()
    t.open()
    t.post(cloth, 5, 40, lasts=1)
    t.close()
    t.wait(2 * HOUR - 5)
    t.craft(SEW_BOLT, 1, 1, 1, 0)
    t.open()
    t.close()
    t.mail()
    t.craft(BREW, 1, 3, 2)
    t.craft(SEW_BOLT, 1, 1, 1, back=[(CLOTH, 1)])
    t.shop()
    t.buy_thread(1)
    t.leave_shop()
    t.craft(SEW_BAG, 1, 1)
    t.reload()
    t.craft(SEW_BOLT, 1)


def enchanting(t: Trader) -> None:
    """The reward of a first craft comes beside its product, and an enchantment makes nothing."""
    t.open()
    t.buy(CLOTH, 40, 800)
    t.close()
    t.mail()
    t.craft(SEW_BOLT, 1)
    t.game.do(f"game.made({STEW}, 1, nil, {{ firstCraftReward = true }})")
    slots = f"{{ {{ 1, 3, {{ {CLOTH} }} }} }}"
    t.game.do(f"game.recipes[904] = {{ name = 'Agility', ability = 1904, slots = {slots} }}")
    t.game.do("game.craft(904)")
    t.game.do(f"game.made({SWORD}, 1, nil, {{ isEnchant = true }})")
    t.wait(10)


def merchant(t: Trader) -> None:
    """Sold, bought back at once and in the next visit, bought, repaired, and crafts in between.
    The list of what can be bought back is full, so in the last visit the merchant does not name
    his price for a bolt any more. From there the player goes straight to the mailbox."""
    t.open()
    t.buy(LEATHER, 40, 2_000)
    t.buy(CLOTH, 40, 800)
    t.close()
    t.mail()
    t.shop()
    t.sell_to_merchant(leather, 10)
    t.sell_to_merchant(cloth, 20)
    t.buy_back()
    t.buy_thread(1)
    t.repair(77)
    t.craft(SEW_BOLT, 1, 1, 1)
    t.craft(SEW_BAG, 1)
    t.sell_to_merchant(bag, 1)
    t.leave_shop()
    t.wait(20)
    t.shop()
    t.buy_back()
    t.craft(SEW_BOLT, 1, 1, 1, 1)
    t.sell_to_merchant(bolt, 1)
    for _ in range(12):
        t.sell_to_merchant(cloth, 1)
    t.leave_shop()
    t.shop()
    t.craft(SEW_BAG, 1)
    t.mail()


def bank(t: Trader) -> None:
    t.open()
    t.buy(LEATHER, 40, 2_000)
    t.close()
    t.mail()
    t.bank(leather, 15)
    t.bank(leather, -5)


def ways_out(t: Trader) -> None:
    """The windows are open when the player walks through a portal, reloads and logs out."""
    t.open(late=True)
    t.buy(LEATHER, 40, 2_000)
    t.travel()
    t.mail()
    t.shop()
    t.sell_to_merchant(leather, 5)
    t.travel()
    t.shop()
    t.sell_to_merchant(leather, 6)
    t.reload()
    t.open()
    t.post(leather, 7, 100)
    t.reload()
    t.open()
    t.post(leather, 8, 100)
    t.logout()


def two_characters(t: Trader) -> None:
    """One sells while the other one plays."""
    t.open()
    t.buy(LEATHER, 40, 2_000)
    t.close()
    t.mail()
    t.open()
    [a] = t.post(leather, 20, 100)
    t.logout()
    t.login(BERT)
    t.open()
    t.buy(CLOTH, 10, 100)
    t.close()
    t.sell((a, 20))
    t.mail()
    t.wait(4_000)
    t.logout()
    t.login()
    t.mail()


def horde(t: Trader) -> None:
    t.logout()
    t.login(ORK)
    t.open()
    t.buy(LEATHER, 40, 2_000)
    t.close()
    t.mail()
    t.open()
    [a] = t.post(leather, 20, 100)
    t.close()
    t.sell((a, 20))
    t.wait(4_000)
    t.mail()


def two_computers(t: Trader) -> None:
    """Both files show the letters and the own auctions of one character."""
    t.open()
    t.buy(LEATHER, 40, 2_000)
    t.close()
    t.mail(take=0)
    t.logout()
    t.login(computer="notebook")
    t.mail()
    t.open()
    t.post(leather, 20, 100)
    t.logout()
    t.login()
    t.open()
    t.close()
    t.wait(DAY)
    t.mail()


def equal_sales(t: Trader) -> None:
    """Three bags at one price. The letters of the first two come within five seconds, and each
    computer shows one of them. The third one comes an hour later."""
    goods(t)
    t.open()
    a, b, c = t.post(bag, 3, 9_000)
    t.close()
    t.sell((a, 1))
    t.wait(5)
    t.sell((b, 1))
    t.wait(HOUR - 5)
    t.mail()
    t.logout()
    t.login(computer="notebook")
    t.wait(5)
    t.mail()
    t.logout()
    t.sell((c, 1))
    t.wait(HOUR)
    t.login()
    t.mail()


def crash(t: Trader) -> None:
    """The records of a session are lost: its purchases come from their letters, and its auctions
    from the list."""
    t.open()
    t.buy(LEATHER, 40, 2_000)
    t.close()
    t.mail()
    t.reload()
    t.open()
    t.buy(CLOTH, 40, 800)
    [a] = t.post(leather, 20, 100)
    t.look_at_own()
    t.close()
    t.mail(take=0)
    t.crash()
    t.login()
    t.open()
    t.close()
    t.sell((a, 20))
    t.wait(4_000)
    t.mail()


def blackwater(t: Trader) -> None:
    """The money of the sale stays in its letter."""
    t.open()
    t.buy(LEATHER, 40, 2_000)
    t.close()
    t.mail()
    t.open(117)
    [a] = t.post(leather, 20, 100)
    t.close()
    t.sell((a, 20))
    t.wait(4_000)
    t.mail(take=0)


type Script = Callable[[Trader], None]
SCRIPTS: list[Script] = [purchases, bids, posts, quick_posts, closed_at_once, sales, letters]
SCRIPTS += [many_letters, crafts, merchant, bank, ways_out, two_characters, horde, two_computers]
SCRIPTS += [equal_sales, crash, blackwater]
each_script = pytest.mark.parametrize("script", SCRIPTS, ids=lambda script: script.__name__)


@cache
def played(script: Script) -> Trader:
    return play(Trader(), script)


def play(t: Trader, script: Script) -> Trader:
    script(t)
    if t.online:
        t.logout()
    return t


# --- the same records --------------------------------------------------------------------------


def parts_of(file: bytes, now: int) -> list[Part]:
    """What the server reads of a file. It must take every record. The headers come first, because
    a state is stored with a character that a header names."""
    parts = [part for part in read_parts(file, now) if part is not None]
    assert not any(part.skipped for part in parts)
    return sorted(parts, key=lambda part: bool(part.states))


class Moment(float):
    """A time that both files tell to the second."""

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Moment) and abs(self - other) <= 1


def meaning(kind: str, data: dict[str, Any]) -> dict[str, Any]:
    """The fields of a record without what `Play` makes up and what a link says in two ways."""
    out = {name: value for name, value in data.items() if name not in MADE_UP.get(kind, ())}
    if "link" in out:
        out["link"] = read_link(out["link"])
    for name, value in out.items():
        if name in ("att", "rows"):
            out[name] = sorted([item, read_link(text), *more] for item, text, *more in value)
    if kind == "letter":
        out["end of life"] = Moment(out.pop("seen") + out.pop("left") * DAY)
    return out


def told(files: Iterable[bytes], now: int) -> dict[str, Any]:
    """Everything that files say: headers, records, and what every character holds."""
    out: dict[str, Any] = {}
    for file in files:
        for part in parts_of(file, now):
            out |= {f"{part.db}-{number}": header for number, header in part.sessions.items()}
            out |= {r.id: (r.kind, r.ts - T0, meaning(r.kind, r.data)) for r in part.records}
            for guid, state in part.states.items():
                for name, seen in state.items():
                    what = meaning(name, {k: v for k, v in seen.items() if k != "t"})
                    out[f"{part.db} {guid} {name}"] = what
    return out


@each_script
def test_the_addon_writes_what_the_tests_of_the_import_write(script: Script) -> None:
    t = played(script)
    assert t.game.errors == []
    assert told(t.files, t.game.now) == told(t.by_hand(), t.game.now)


def written(file: bytes) -> dict[tuple[int, int], dict[str, Any]]:
    """The records in a file as the addon wrote them, by session and number."""
    texts = re.findall(rb"FAHT1!([A-Za-z0-9+/=]+)", file)
    parts = [json.loads(zlib.decompress(base64.b64decode(text))) for text in texts]
    return {(r["s"], r["n"]): r for part in parts for r in part["r"]}


@each_script
def test_the_server_keeps_every_field(script: Script) -> None:
    t = played(script)
    for file in t.files:
        kept = {
            (r.session, r.n): {"s": r.session, "n": r.n, "t": r.ts, "k": r.kind, **r.data}
            for part in parts_of(file, t.game.now)
            for r in part.records
        }
        assert kept == written(file)


class Asked(dict[str, Any]):
    """The fields of a record. `names` gets those that somebody asks for."""

    def __init__(self, data: Mapping[str, Any], names: set[str]) -> None:
        super().__init__(data)
        self.names = names

    def __getitem__(self, name: str) -> Any:
        self.names.add(name)
        return super().__getitem__(name)

    def __contains__(self, name: object) -> bool:
        self.names.add(str(name))
        return super().__contains__(name)

    def get(self, name: str, default: Any = None) -> Any:
        self.names.add(name)
        return super().get(name, default)


def test_the_import_asks_only_for_what_the_addon_writes() -> None:
    """A name that no record has would read as "left out" and never as a mistake."""
    writes: defaultdict[str, set[str]] = defaultdict(set)
    asked: defaultdict[str, set[str]] = defaultdict(set)
    for t in (*map(played, [*SCRIPTS, enchanting]), unread()):
        for file in t.files:
            for r in written(file).values():
                writes[r["k"]] |= r.keys()
        source = uploaded(World(), t.files, t.now).source(t.game.now)
        records = {
            guid: [replace(r, data=Asked(r.data, asked[r.kind])) for r in mine]
            for guid, mine in source.records.items()
        }
        source = replace(source, records=records)
        review(source, interpret(source))
    asked["shop"].remove("row")  # one of its `rows`: `model.stored` keeps each line by itself
    assert asked.keys() >= {"open", "buy", "bid", "post", "post_ok", "own", "letter", "made"}
    for kind, names in asked.items():
        assert names <= writes[kind] - MADE_UP.get(kind, set()), kind


# --- what the import makes of them ---------------------------------------------------------


def uploaded(world: World, files: Iterable[bytes], at: int) -> World:
    for part in (part for file in files for part in parts_of(file, T0 + at)):
        world.save(part)
    return world


def book_all(world: World, now: int) -> Opened:
    """Books what the page has ticked, and opens it again."""
    source = world.source(now)
    found = interpret(source)
    world.apply(book(review(source, found), defaults(found)), now=now)
    source = world.source(now)
    return review(source, interpret(source))


def imported(t: Trader, *, often: bool = False) -> tuple[World, Opened]:
    """`often`: the user uploads and books after every /reload and logout, not once in the end."""
    world = World()
    uploads = [(at, [file]) for at, _, file in t.saves] if often else [(t.now, t.files)]
    for at, files in uploads:
        opened = book_all(uploaded(world, files, at), T0 + at)
    return world, opened


def added_up(rows: Iterable[Entry]) -> dict[tuple[str, int, int], tuple[int, int, int]]:
    """Units, money and cut by side, house and item: the import joins equal crafts, and the losses
    of a day. What a merchant bought can come from either house, so it counts without one, and what
    goes from one house to the other does not count."""
    out: dict[tuple[str, int, int], tuple[int, int, int]] = {}
    for side, house, sku, units, total, cut in rows:
        if side != "move":
            key = side, 0 if side == "vendor_sell" else house, sku
            before = out.get(key, (0, 0, 0))
            out[key] = before[0] + units, before[1] + total, before[2] + cut
    return {key: sums for key, sums in out.items() if any(sums)}


def result(world: World, opened: Opened) -> dict[str, Any]:
    """What the user sees after the import."""
    return {
        "ledger": added_up(world.rows()),
        "stock": {line.sku: (line.ledger, line.game) for line in opened.stock},
        "gold": opened.purse and opened.purse.copper,
        "left open": opened.found.proposals,
        "not booked": opened.found.notes,
        "refused": opened.refused,
    }


def truth(t: Trader) -> dict[str, Any]:
    """And what he should see: what happened, and nothing left to do."""
    stock, held = t.stock, t.held
    skus = {*stock, *held}
    return {
        "ledger": added_up(t.rows),
        "stock": {sku: (stock[sku], held[sku]) for sku in skus if stock[sku] or held[sku]},
        "gold": t.gold,
        "left open": [],
        "not booked": [],
        "refused": None,
    }


@pytest.mark.parametrize("often", [False, True], ids=["one-upload", "many-uploads"])
@each_script
def test_the_import_books_what_happened(script: Script, often: bool) -> None:
    t = played(script)
    assert result(*imported(t, often=often)) == truth(t)


@pytest.mark.parametrize("script", [crafts, merchant], ids=["crafts", "merchant"])
def test_a_game_that_tells_of_the_product_first(script: Script) -> None:
    """Which of the two comes first nobody knows [C11]."""
    t = play(Trader(made_first=True), script)
    assert told(t.files, t.game.now) == told(t.by_hand(), t.game.now)
    assert result(*imported(t)) == truth(t)


@pytest.mark.parametrize("script", [sales, blackwater], ids=["sales", "blackwater"])
def test_a_sender_that_nobody_knows(script: Script, monkeypatch: pytest.MonkeyPatch) -> None:
    """In another language. Then the cut, the auction and the visit tell the house."""
    for house in SENDER:
        monkeypatch.setitem(SENDER, house, "Auktionshaus")
    t = play(Trader(), script)
    assert result(*imported(t)) == truth(t)


@each_script
def test_the_truth_adds_up(script: Script) -> None:
    """What the characters have more or less than at first has its reason in the ledger, to the
    copper and to the piece. Only a repair is not in it."""
    t = played(script)
    gold = len(t.people) * Person.gold - (77 if script is merchant else 0)
    for side, _, _, _, total, cut in t.rows:
        gold += (total if side in ("sell", "vendor_sell") else -total) - cut
    assert (t.gold, t.held) == (gold, t.stock)


def test_a_day_worked_out_by_hand() -> None:
    """So that the truth of `Trader` is proved too."""
    t = Trader()
    t.open()
    t.buy(LEATHER, 100, 10_000)
    t.buy(CLOTH, 12, 240)
    t.close()
    t.mail()
    t.open()
    [a] = t.post(leather, 40, 300)  # the deposit is 60% of 80 for each, 1,920
    t.sell((a, 25))  # 7,500, less 5%, and 1,200 of the deposit
    t.close()
    t.craft(SEW_BOLT, 1, 1, 1)
    t.shop()
    t.sell_to_merchant(leather, 10)
    t.buy_thread(1)
    t.leave_shop()
    t.craft(SEW_BAG, 1)
    t.wait(DAY)  # 15 leather come back
    t.mail()
    t.logout()
    rows: list[tuple[int, str, int, int, int, int, int]] = [
        (8, "buy", 111, LEATHER, 100, 10_000, 0),
        (10, "buy", 111, CLOTH, 12, 240, 0),
        (31, "craft_in", 111, CLOTH, 6, 0, 0),
        (31, "craft_out", 111, BOLT, 3, 0, 0),
        (31, "buy", 111, THREAD, 5, 50, 0),
        (34, "vendor_sell", 111, LEATHER, 10, 800, 0),
        (37, "craft_in", 111, BOLT, 3, 0, 0),
        (37, "craft_in", 111, THREAD, 1, 0, 0),
        (37, "craft_out", 111, BAG, 1, 0, 0),
        (22 + DAY, "deposit_lost", 111, LEATHER, 15, 720, 0),
        # The letter of the sale is written when the mailbox is opened [A13].
        (37 + DAY, "sell", 111, LEATHER, 25, 7_500, 375),
    ]
    true = truth(t)
    assert true["ledger"] == added_up(row[1:] for row in rows)
    assert true["stock"] == {LEATHER: (65, 65), CLOTH: (6, 6), THREAD: (4, 4), BAG: (1, 1)}
    spent = 10_000 + 240 + 50 + 1_920
    assert true["gold"] == Person.gold - spent + 800 + 7_500 - 375 + 1_200
    world, opened = imported(t)
    assert result(world, opened) == true
    assert sorted(
        (int(x.ts.timestamp()) - T0, x.side, x.house_id, x.sku_id, x.qty, x.total, x.cut)
        for x in world.trades.values()
    ) == sorted(rows)


def test_an_enchantment_is_listed_and_a_reward_is_no_product() -> None:
    world, opened = imported(played(enchanting))
    assert added_up(world.rows()) == {
        ("buy", 111, CLOTH): (40, 800, 0),
        ("craft_in", 111, CLOTH): (2, 0, 0),
        ("craft_out", 111, BOLT): (1, 0, 0),
    }
    assert [(note.kind, note.reason) for note in opened.found.notes] == [("craft", "no_product")]


def test_what_is_found_or_used_up_beside_a_merchant() -> None:
    """A scale is found while gold goes for a repair: it was not bought back. Of two bowls of stew
    one is sold and one eaten: the gold pays for one, and the user decides."""
    t = Trader()
    t.open()
    t.buy(LEATHER, 40, 2_000)
    t.buy(STEW, 5, 100)
    t.close()
    t.mail()
    t.shop()
    t.sell_to_merchant(leather, 10)
    t.find((SCALE, ""), 1)
    t.repair(500)
    t.leave_shop()
    t.shop()
    t.sell_to_merchant((STEW, ""), 1)
    t.find((STEW, ""), -1)
    t.leave_shop()
    t.logout()
    world, opened = imported(t)
    assert world.rows() == [
        ("buy", 111, LEATHER, 40, 2_000, 0),
        ("buy", 111, STEW, 5, 100, 0),
        ("vendor_sell", 111, LEATHER, 10, 800, 0),
    ]
    [doubtful] = opened.found.proposals
    assert [(row.sku, row.qty, row.total) for row in doubtful.rows] == [(STEW, 1, 60)]


def test_goods_and_an_auction_from_before_the_addon() -> None:
    """Units that the ledger lacks come in for nothing, and thread at the price that every merchant
    asks. Of the auction nobody knows the deposit."""
    t = Trader()
    for good, units in ((leather, 30), (bolt, 3), ((THREAD, ""), 1)):
        t.find(good, units)
    t.craft(SEW_BAG, 1)
    t.auctions.append(Auction(77, t.who, leather, 111, 20, 300, None, 0, 5 * HOUR))
    t.open()
    [a] = t.post(leather, 30, 250)
    t.sell((a, 30))
    t.close()
    t.wait(DAY)
    t.mail()
    t.logout()
    world, opened = imported(t)
    assert added_up(world.rows()) == {
        ("adjust", 111, BOLT): (3, 0, 0),
        ("buy", 111, THREAD): (1, 10, 0),
        ("craft_in", 111, BOLT): (3, 0, 0),
        ("craft_in", 111, THREAD): (1, 0, 0),
        ("craft_out", 111, BAG): (1, 0, 0),
        ("adjust", 111, LEATHER): (30, 0, 0),
        ("sell", 111, LEATHER): (30, 7_500, 375),
    }
    lines = {line.sku: (line.ledger, line.game, line.open) for line in opened.stock}
    assert lines == {LEATHER: (0, 20, False), BAG: (1, 1, False)}
    [note] = opened.found.notes
    assert (note.reason, note.kind, note.sku, note.qty) == ("deposit", "lost", LEATHER, 20)
    assert opened.purse and opened.purse.copper == t.gold == Person.gold + 7_500 - 375


@cache
def unread() -> Trader:
    """The letters of a purchase and of a sale are taken before their texts have loaded."""
    t = Trader(lateInvoice=1, latest=60, lateSubject=0, lateGoods=0)
    t.open()
    t.buy(LEATHER, 20, 2_000)
    t.close()
    t.open_all(20)
    t.open()
    [a] = t.post(leather, 20, 300)
    t.close()
    t.sell((a, 20))
    t.wait(HOUR)
    t.open_all(20)
    t.logout()
    return t


def test_letters_that_were_taken_before_they_had_loaded() -> None:
    """What was seen live is booked, and the page names the other one."""
    t = unread()
    world, opened = imported(t)
    assert [r["part"] for file in t.files for r in written(file).values() if "part" in r] == [1, 1]
    assert world.rows() == [("buy", 111, LEATHER, 20, 2_000, 0)]
    assert [(note.kind, note.reason) for note in opened.found.notes] == [
        ("purchase", "not_loaded"),
        ("sale", "not_loaded"),
    ]


# --- evenings of chance -----------------------------------------------------------------------


@dataclass(frozen=True)
class Setting:
    guids: Sequence[str] = (ALDA,)
    computers: Sequence[str] = ("home",)
    houses: Sequence[int] = (111,)
    mailbox: Mapping[str, float] = field(default_factory=dict)  # as `Trader` takes it


# With a server that needs its time, and an addon that takes all letters. How the client behaves
# nobody knows [A25]. Its texts are never late: a letter that is taken before is not booked.
LOADED = {"lateInvoice": 0, "lateSubject": 0, "lateGoods": 0}
SETTINGS = {
    "one character": Setting(),
    "three characters": Setting((ALDA, BERT, ORK), ("home", "notebook"), (111, 111, 117)),
    "open all": Setting(mailbox=LOADED),
    "a slow server": Setting(mailbox=LOADED | {"fastest": 0.3, "slowest": 1.5}),
    "a closed mailbox reads empty": Setting(mailbox=LOADED | {"readsEmpty": 1}),
    "the list is gone after the closing": Setting(mailbox=LOADED | {"dropsList": 1}),
    "the list is gone after a /reload": Setting(mailbox=LOADED | {"keepsList": False}),
    "the texts load again after a /reload": Setting(mailbox=LOADED | {"loadsAgain": 1}),
    "the days left count down": Setting(mailbox=LOADED | {"countsDown": 1}),
    "lists of 50 letters": Setting(mailbox=LOADED | {"listed": 50, "pause": 15}),
}


class Chance:
    """Somebody who does anything at any time, with what the character has at that moment.

    About one evening in 1,000 shows what the import cannot know. Two auctions of an item are
    cancelled within a minute, and the letter of a sale out of one of them has not come yet (spec
    13 section 3.5). The first list of the mailbox came right after its closing (spec 12 section
    6, rule 3)."""

    def __init__(self, seed: int, setting: Setting) -> None:
        self.dice, self.setting = random.Random(seed), setting
        self.t = Trader(made_first=seed % 2 == 1, **setting.mailbox)
        self.t.game.do(f"math.randomseed({seed})")

    def play(self, steps: int) -> Trader:
        often = {self.buy: 6, self.buy_more: 1, self.bid: 2, self.post: 8, self.cancel: 2}
        often |= {self.sell: 9, self.look: 1, self.mail: 5, self.craft: 4, self.shop: 2}
        often |= {self.bank: 1, self.wait: 8, self.travel: 1, self.reload: 1, self.change: 1}
        for action in self.dice.choices([*often], [*often.values()], k=steps):
            action()
        self.t.logout()
        self.t.wait(DAY + 3 * HOUR)
        for guid in [*self.t.people]:
            self.t.login(guid)
            if self.setting.mailbox:
                # Long enough for all letters: what is taken in the last moment of a visit counts
                # twice until the next one (spec 12 section 8).
                for _ in range(3):
                    self.t.open_all(600)
                    self.t.wait(60)
            else:
                self.t.mail(self.dice.choice([None, 0, 2]))
            self.t.logout()
        return self.t

    def chance(self, percent: int) -> bool:
        return self.dice.randrange(100) < percent

    def goods(self) -> list[Good]:
        """What the character can part with. The thread of a merchant only goes into bags."""
        return [good for good, units in self.t.who.bags.items() if units and good[0] != THREAD]

    # Going somewhere ends the visit before.

    def auctions(self) -> None:
        if not self.t.house:
            ork = self.t.who.guid == ORK
            house = None if ork else self.dice.choice(self.setting.houses)
            self.t.open(house, late=self.chance(15))

    def away(self) -> None:
        if self.t.house:
            self.t.close()

    def travel(self) -> None:
        self.dice.choice([self.auctions, self.away, self.t.shop])()
        self.t.travel()

    def buy(self) -> None:
        self.auctions()
        item, units = self.dice.choice(COMMODITIES), self.dice.choice([1, 3, 10, 20, 50, 200, 480])
        total = units * self.dice.randint(10, 300) + self.dice.randrange(units)
        prices = [total - 5, total] if self.chance(15) else [total]
        answer = self.dice.choices(["yes", "no", "late", "none"], [85, 5, 5, 5])[0]
        self.t.buy(item, units, *prices, answer=answer)

    def buy_more(self) -> None:
        self.auctions()
        orders = []
        for _ in range(self.dice.randint(2, 4)):
            units = self.dice.choice([1, 5, 20, 40, 330])
            price = units * self.dice.randint(10, 300)
            orders.append((self.dice.choice(COMMODITIES), units, price))
        self.t.buy_at_once(*orders)

    def bid(self) -> None:
        self.auctions()
        good, buyout = self.dice.choice([bag, agility, healing]), self.dice.randint(3_000, 20_000)
        amount = buyout * 2 // 3 if self.chance(30) else buyout
        back = self.dice.choice(["", "", "outbid", "cancelled"])
        self.t.bid(good, amount, buyout, back=back, known=self.chance(85))

    def post(self) -> None:
        self.auctions()
        goods, offers = self.goods(), []
        for good in self.dice.sample(goods, min(len(goods), self.dice.choice([1, 1, 1, 2, 3]))):
            most = self.t.who.bags[good]
            units = self.dice.randint(1, most if good[0] in CATALOGUE.commodities else min(most, 5))
            offers.append((good, units, self.dice.randint(5, 40) * 25))
        how: dict[str, Any] = {"lasts": self.dice.randint(1, 3), "known": self.chance(80)}
        if self.chance(10):
            how["asked"] = True
        elif self.chance(10) and offers:
            good, units, _ = offers[-1]
            how["made"] = 0 if good[0] in CATALOGUE.commodities else self.dice.randrange(units)
        if self.chance(20):
            how["start"] = 20
        how["leaves"] = self.chance(15)
        if offers:
            self.t.posts(*offers, **how)

    def cancel(self) -> None:
        self.auctions()
        self.t.look_at_own()  # the button stands in that list
        mine = [a for a in self.t.auctions if (a.owner, a.house) == (self.t.who, self.t.house)]
        if up := [a for a in mine if a.left and a.end > self.t.now + 5]:
            a = self.dice.choice(up)
            self.t.cancel(a, cost=300 if a.start and self.chance(50) else 0)

    def sell(self) -> None:
        up = [a for a in self.t.auctions if a.left and a.end > self.t.now]
        if up:
            a = self.dice.choice(up)
            alike = [b for b in reversed(up) if same_price(a, b)]
            if a.good[0] not in CATALOGUE.commodities:
                self.dice.shuffle(alike)  # of commodities the newest sell first (FACTS section 1)
            left, parts = self.dice.randint(1, sum(b.left for b in alike[:2])), []
            for b in alike[:2]:
                if units := min(left, b.left):
                    parts.append((b, units))
                    left -= units
            self.t.sell(*parts)

    def look(self) -> None:
        self.auctions()
        self.t.look_at_own()

    def mail(self) -> None:
        self.away()
        self.letters(self.dice.choice([None, None, None, 0, 1, 3]))

    def letters(self, take: int | None) -> None:
        if self.setting.mailbox:
            self.t.open_all(self.dice.choice([3, 8, 20, 60, 130]))
        else:
            self.t.mail(take)

    def craft(self) -> None:
        self.away()
        spell = self.dice.choice([SEW_BOLT, SEW_BAG, BREW])
        need = RECIPES[spell].need
        most = min(self.t.who.bags[item, ""] // units for item, units in need)
        if most:
            crafts = range(self.dice.randint(1, min(most, 6)))
            made = [self.dice.randint(1, 3) if spell == BREW else 1 for _ in crafts]
            if self.chance(20):
                self.t.craft(spell, *made, 0)
            else:
                self.t.craft(spell, *made, back=[(need[0][0], 1)] if self.chance(20) else ())

    def shop(self) -> None:
        self.away()
        self.t.shop()
        for _ in range(self.dice.randint(1, 5)):
            does = self.dice.choice(["sell", "sell", "back", "buy", "repair", "craft"])
            goods = [good for good in self.goods() if not good[1]]
            if does == "sell" and goods:
                good = self.dice.choice(goods)
                self.t.sell_to_merchant(good, self.dice.randint(1, self.t.who.bags[good]))
            elif does == "back" and self.t.who.buyback:
                self.t.buy_back()
            elif does == "buy":
                self.t.buy_thread(self.dice.randint(1, 3))
            elif does == "repair":
                self.t.repair(self.dice.randint(1, 500))
            elif does == "craft":
                self.craft()
        self.dice.choice([self.t.leave_shop, self.t.leave_shop, self.auctions, self.mail])()

    def bank(self) -> None:
        self.away()
        stored = [good for good, units in self.t.who.bank.items() if units]
        if stored and self.chance(50):
            good = self.dice.choice(stored)
            self.t.bank(good, -self.dice.randint(1, self.t.who.bank[good]))
        elif goods := self.goods():
            good = self.dice.choice(goods)
            self.t.bank(good, self.dice.randint(1, self.t.who.bags[good]))

    def wait(self) -> None:
        self.t.wait(self.dice.choice([10, 60, 300, 1_200, 4_000, 10_000]))

    def reload(self) -> None:
        self.t.reload()

    def change(self) -> None:
        self.t.logout()
        self.t.wait(self.dice.choice([30, 600, 30_000]))
        self.t.login(self.dice.choice(self.setting.guids), self.dice.choice(self.setting.computers))


def same_price(a: Auction, b: Auction) -> bool:
    """One letter can pay for both."""
    return (a.owner, a.house, a.good, a.unit) == (b.owner, b.house, b.good, b.unit)


def faults(name: str, seed: int) -> list[str]:
    """What the import gets wrong of such an evening, and what `Play` writes in another way. One
    in four is long enough for a second part of the file."""
    setting = SETTINGS[name]
    t = Chance(seed, setting).play(60 * (1 + seed % 4))
    out = [*t.game.errors]
    if not setting.mailbox:
        real, hand = told(t.files, t.game.now), told(t.by_hand(), t.game.now)
        ids = [i for i in {**real, **hand} if real.get(i) != hand.get(i)]
        out += [f"{i}: {real.get(i)}, by hand {hand.get(i)}" for i in ids]
    true = truth(t)
    for often in (False, True):
        seen = result(*imported(t, often=often))
        out += [
            f"{part}: {seen[part]}, not {true[part]}" for part in true if seen[part] != true[part]
        ]
    return out


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("name", SETTINGS)
def test_an_evening_of_chance(name: str, seed: int) -> None:
    assert faults(name, seed) == []


def main(first: int, last: int, only: str = "") -> None:
    with ProcessPoolExecutor(2) as pool:
        for name in (name for name in SETTINGS if only in name):
            seeds = range(first, last)
            bad = 0
            for seed, found in zip(seeds, pool.map(partial(faults, name), seeds), strict=True):
                bad += bool(found)
                print(*(f"{name}, seed {seed}: {fault}\n" for fault in found), sep="", end="")
            print(f"{name}: {len(seeds)} evenings, {bad} with a fault", flush=True)


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]), *sys.argv[3:])
