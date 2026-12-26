"""Both halves together: what the addon saves in an evening is what the web tool reads."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

import pytest

from fah import cli
from fah.addon.chunks import missing_numbers, read_parts
from tests.addon.game import Game, link

EVENING = """
local AH = C_AuctionHouse
game.item(1251, "Linen Bandage", 10)
game.item(2321, "Fine Thread", 2)
game.item(2589, "Linen Cloth", 13)
game.item(4306, "Silk Cloth", 150)
game.item(9809, "Old Cloak", 413)
game.item(10940, "Strange Dust", 3)
game.bags[1][3] = { 4306, 18 }
game.bags[1][4] = { 9809, 1, 12728, " of the Bear" }
game.bags[2] = { { 2589, 20 }, { 2589, 20 }, { 2589, 7 } }
game.bags[6] = { { 4306, 200 }, { 9809, 1, 12729, " of the Owl" } }
game.recipes[3275] = { name = "Linen Bandage", ability = 7, item = 1251, makes = 1,
  slots = { { 1, 1, { 2589 } } } }
game.recipes[7771] = { name = "Enchant Cloak - Minor Protection", ability = 8, makes = 1,
  slots = { { 1, 1, { 10940 } } } }
local function letter(what, count, more)
  local out = { what = what, item = 4306, count = count, gold = 0, goods = { { 4306, count } } }
  for name, value in pairs(more or {}) do out[name] = value end
  return out
end
local paid = { type = "seller", bid = 4000, buyout = 2, dep = 60, cut = 200, gold = 3860,
  goods = {}, player = "Fremder Spieler" }
local bought = { type = "buyer", bid = 9590, buyout = 10, dep = 0, cut = 0 }

-- at the auction house: two purchases, a bid, two posts, a cancellation, the own auctions
game.auction.info[7] = { itemKey = { itemID = 9809 }, buyoutAmount = 90000,
  itemLink = game.link(9809, 12728, " of the Bear") }
game.auction.own = {
  { auctionID = 5, itemKey = { itemID = 4306 }, itemLink = game.link(4306), quantity = 20,
    buyoutAmount = 2000, status = 0, timeLeftSeconds = 50000 },
  { auctionID = 6, itemKey = { itemID = 2589 }, itemLink = game.link(2589), quantity = 3,
    buyoutAmount = 40, status = 1, timeLeftSeconds = 1200 },
}
game.open("auction")
game.run(10)
for _ = 1, 2 do
  game.click(function() AH.StartCommoditiesPurchase(4306, 10) end)
  game.run(1)
  game.fire("COMMODITY_PRICE_UPDATED", 959, 9590)
  game.click(function() AH.ConfirmCommoditiesPurchase(4306, 10) end)
  game.run(1)
  game.fire("COMMODITY_PURCHASE_SUCCEEDED")
  mail.send(letter("won", 10, bought), game.now + 1)
end
game.click(function() AH.PlaceBid(7, 90000) end)
game.fire("AUCTION_HOUSE_PURCHASE_COMPLETED", 7)
game.click(function() AH.PostCommodity({ bagID = 1, slotIndex = 3 }, 3, 18, 2000) end)
game.fire("AUCTION_HOUSE_AUCTION_CREATED", 8)
game.click(function() AH.PostItem({ bagID = 1, slotIndex = 4 }, 2, 1, 50000, 90000) end)
game.fire("AUCTION_HOUSE_POST_ERROR")
game.click(function() AH.CancelAuction(5) end)
game.fire("AUCTION_CANCELED", 5)
game.fire("AUCTION_HOUSE_SHOW_FORMATTED_NOTIFICATION", 4, "Fremder Spieler hat gekauft", 6)
game.setGold(123456)
game.close("auction")
game.run(5)

-- at the merchant: two sales, one of them bought back, thread, and a bandage in between
game.merchant.goods = { { 2321, 10, 1 } }
game.open("merchant")
game.sell(2, 1)
game.run(1)
game.sell(2, 2)
game.run(1)
game.buyBack(2, 1)
game.restock(3, 1, 1, 5)
game.craft(3275)
game.bags[2][3] = { 2589, 6 }
game.put(3, 2, { 1251, 1 })
game.made(1251, 1)
game.close("merchant")
game.run(5)

-- two more, which save one cloth, and a third one broken off; the first enchantment, which brings
-- a reward; then to the bank
game.craft(3275)
game.made(1251, 1)
game.craft(3275)
game.made(1251, 1, { { 2589, 1 } })
game.craft(3275, true)
game.craft(7771)
game.made(9809, 1, nil, { isEnchant = true })
game.made(10940, 2, nil, { firstCraftReward = true })
game.bags[2][3] = { 2589, 5 }
game.put(3, 2, { 1251, 3 })
game.open("bank")
game.run(5)
game.bags[3][1] = nil
game.put(6, 3, { 2321, 5 })
game.close("bank")

-- on the way to the mailbox, then back after a /reload
mail.send(letter("sold", 2, paid))
mail.send(letter("expired", 12))
mail.send(letter("cancelled", 20))
mail.send(letter("outbid", 1, { gold = 5000, goods = {} }))
mail.send({ subject = "Hello", sender = "Fremder Spieler", canReply = true, gold = 700,
  goods = { { 2589, 30 } } })
mail.open()
game.run(5)
mail.openAll(0.4, game.now + 30, 0)
game.run(40)
mail.close()
game.reload()
game.run(60)
mail.send(letter("sold", 3, paid))
mail.open()
game.run(5)
mail.close()
game.logout()
"""


@pytest.fixture
def evening() -> Game:
    game = Game()
    game.do(EVENING)
    assert game.errors == [] and game.fields("error") == []
    return game


def test_the_tool_reads_all_the_addon_saved(evening: Game) -> None:
    written = evening.records()
    kinds = Counter(r["k"] for r in written)
    assert kinds == {
        "open": 1,
        "close": 1,
        "buy": 2,
        "quote": 2,
        "buy_yes": 2,
        "buy_ok": 2,
        "bid": 1,
        "bid_ok": 1,
        "post": 2,
        "post_ok": 1,
        "post_no": 1,
        "cancel": 1,
        "gone": 1,
        "notice": 1,
        "own": 2,
        "gold": 1,
        "shop": 1,
        "recipe": 2,
        "cast": 4,
        "made": 5,
        "letter": 7,
        "taken": 6,
        "end": 2,  # also at a /reload
    }

    parts = list(read_parts(evening.saved, evening.now))
    read: dict[tuple[int, int], dict[str, Any]] = {}
    sessions: dict[int, dict[str, Any]] = {}
    for part in parts:
        assert part is not None and part.skipped == {} and part.version == evening.version
        sessions |= part.sessions
        for r in part.records:
            assert r.db == evening.db[b"db"].decode()
            read[r.session, r.n] = {"s": r.session, "n": r.n, "t": r.ts, "k": r.kind, **r.data}
    assert [read[key] for key in sorted(read)] == written
    assert len(sessions) == 2 and all(h["name"] == "Testalda Beispiel" for h in sessions.values())
    numbers = {s: [n for session, n in read if session == s] for s in sessions}
    assert missing_numbers(sessions, numbers) == {}


def test_the_visit_to_the_merchant(evening: Game) -> None:
    [shop] = evening.fields("shop")
    assert sorted(shop["rows"]) == [
        [1251, link(1251), 1, 0, 0, 0],
        [2321, link(2321), 5, 0, 10, 1],
        [2589, link(2589), -21, 13, 0, 0],
    ]
    assert (shop["rise"], shop["fall"]) == (520, 310)


def test_the_tool_reads_what_the_character_holds(evening: Game) -> None:
    """The reader drops a part of it that breaks a limit and does not count that."""
    [character] = evening.db[b"chars"].values()
    written = {k.decode(): json.loads(v) for k, v in character[b"state"].items()}
    [read] = [part.states for part in evening.upload() if part.states]
    assert read == {"Player-4711-0ABCDEF1": written}
    times = [written[part].pop("t") for part in ("gold", "bags", "bank", "mail")]
    assert evening.now - 200 < min(times) and max(times) <= evening.now
    assert written == {
        "gold": {"gold": 123666},
        "bags": {
            "rows": [
                [4306, link(4306), 18],
                [9809, link(9809, 12728), 1],
                [2589, link(2589), 25],
                [1251, link(1251), 3],
            ]
        },
        "bank": {
            "rows": [[4306, link(4306), 200], [9809, link(9809, 12729), 1], [2321, link(2321), 5]]
        },
        "mail": {"rows": [[2589, link(2589), 30]], "gold": 3860, "more": 0},
    }


def test_the_command_shows_it(
    evening: Game, tmp_path: Any, capsys: pytest.CaptureFixture[str], monkeypatch: Any
) -> None:
    monkeypatch.setattr("fah.cli.time.time", lambda: float(evening.now))
    file = tmp_path / "ForeverAHTrader.lua"
    file.write_bytes(evening.saved)
    assert cli.main(["addon-check", "--file", str(file), "--records"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].endswith(f"0 damaged; addon {evening.version}")
    assert lines[1] == f"records: {len(evening.records())}; skipped: none"
    assert [line for line in lines if " missing" in line] == []
    assert len(lines) > len(evening.records()) + 5
