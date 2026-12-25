"""Both halves together: what the addon saves in an evening is what the web tool reads."""

from __future__ import annotations

from collections import Counter
from typing import Any

import pytest

from fah import cli
from fah.addon.chunks import missing_numbers, read_parts
from tests.addon.game import Game

EVENING = """
local AH = C_AuctionHouse
game.item(2589, "Linen Cloth", 13)
game.item(4306, "Silk Cloth", 150)
game.item(9809, "Old Cloak", 413)
game.bags[1][3] = { 4306, 18 }
game.bags[1][4] = { 9809, 1, 12728, " of the Bear" }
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

-- on the way to the mailbox, then back after a /reload
mail.send(letter("sold", 2, paid))
mail.send(letter("expired", 12))
mail.send(letter("cancelled", 20))
mail.send(letter("outbid", 1, { gold = 5000, goods = {} }))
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
