"""The addon's records, sessions, visits and saved file (spec 12 sections 2, 3 and 9)."""

from __future__ import annotations

import json

import pytest

from fah.addon.chunks import MAX_FILE, Record
from tests.addon.game import Game


def uploaded(game: Game) -> list[Record]:
    """Every record of the saved file once, in its order."""
    found = {(r.session, r.n): r for part in game.upload() for r in part.records}
    return [found[key] for key in sorted(found)]


# --- records and sessions ------------------------------------------------------------------


def test_what_the_server_reads_is_what_the_addon_wrote(game: Game) -> None:
    game.do("game.setGold(5000000000) game.open('auction') game.run(3) game.setGold(77)")
    game.do("game.close('auction') game.logout()")
    records = uploaded(game)
    assert [r.kind for r in records] == ["open", "open", "gold", "close", "end"]
    assert [r.n for r in records] == [1, 2, 3, 4, 5]
    assert records[0].ts == 1798300000 and records[2].ts == 1798300003
    assert records[0].data["gold"] == 5_000_000_000  # more than 32 bits
    assert records[2].data == {"gold": 77}


def test_the_header_of_a_session(game: Game) -> None:
    game.do("game.rules[Enum.GameRule.HardcoreRuleset] = true game.reload() game.reload()")
    [first, second] = game.upload()[-1].sessions.values()
    assert first == {
        "guid": "Player-4711-0ABCDEF1",
        "name": "Testalda Beispiel",
        "faction": "Alliance",
        "region": "EU",
        "mode": 15,
        "pvp": 0,
        "rp": 0,
        "hc": 0,
        "locale": "enUS",
        "build": "1.60.1.71619",
        "addon": game.version,
    }
    assert second == first | {"hc": 1, "prev": 1798300000, "prev_n": 1}


@pytest.mark.parametrize(
    ("dropped", "field"),
    [
        ("NameUtil", "name"),
        ("UnitFactionGroup", "faction"),
        ("GetCurrentRegionName", "region"),
        ("C_GameRules.GetCurrentGameModeRecordID", "mode"),
        ("C_GameRules", "pvp"),
        ("GetLocale", "locale"),
        ("GetBuildInfo", "build"),
        ("C_AddOns.GetAddOnMetadata", "addon"),
    ],
)
def test_a_function_a_patch_has_dropped_costs_only_its_own_answer(dropped: str, field: str) -> None:
    game = Game(f"{dropped} = nil")
    game.do("game.fire('COMMODITY_PURCHASE_SUCCEEDED') game.reload()")
    [part] = game.upload()
    [header] = part.sessions.values()
    assert field not in header and header["guid"] == "Player-4711-0ABCDEF1"
    assert [r.kind for r in part.records if r.kind != "error"] == ["buy_ok", "end"]
    assert {r.data["where"] for r in part.records if r.kind == "error"} == {"header"}


def test_a_function_a_patch_has_dropped_costs_only_its_own_records() -> None:
    game = Game("C_AuctionHouse.PlaceBid = nil")
    game.do("game.click(function() C_AuctionHouse.CancelAuction(5) end)")
    assert game.fields() == [{"k": "cancel", "id": 5, "cost": 0}]


@pytest.mark.parametrize(
    ("last", "now", "session"),
    [
        (None, 1798398900, 1798398900),
        (1798398900, 1798398900, 1798398901),
        (1798300000, 1798400000, 1798400000),  # an older file was put back
    ],
)
def test_the_number_of_a_session(last: int | None, now: int, session: int) -> None:
    game = Game(f"game.now = {last or now}")
    if last is not None:
        game.do(f"game.logout() game.now = {now} game.start()")
    assert game.db[b"session"] == session


def test_a_crash_or_an_old_file_never_uses_an_id_twice(game: Game) -> None:
    game.do("game.open('auction') game.run(60) game.logout() game.run(60) game.start()")
    before = game.saved
    game.do("game.open('auction') game.run(60) game.crash() game.run(60) game.start()")
    game.do("game.open('auction') game.run(60) game.logout()")
    first = {r.id: r for r in uploaded(game)}
    game.do("game.run(60)")
    game.state[b"saved"] = before
    game.do("game.start() game.open('auction') game.run(60) game.logout()")
    second = {r.id: r for r in uploaded(game)}
    shared = first.keys() & second.keys()
    assert len(shared) == 4 and all(first[id] == second[id] for id in shared)
    assert len(second) > 4


def test_every_file_has_an_id_of_its_own() -> None:
    ids = [Game(f"math.randomseed({i})").db[b"db"].decode() for i in range(1, 6)]
    assert len(set(ids)) == 5
    assert all(len(id) == 8 and id.isalnum() for id in ids)


def test_two_characters_share_the_file(game: Game) -> None:
    game.do("game.reload() game.logout() game.player.guid = 'Player-4711-0ABCDEF2' game.run(9)")
    game.do("game.start() game.logout()")
    last = game.upload()[-1]
    assert [h["guid"][-1] for h in last.sessions.values()] == ["1", "1", "2"]
    assert len({r.db for r in last.records}) == 1


# --- values --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "text"),
    [
        ("3", "3"),
        ("2^40", "1099511627776"),
        ("-7", "-7"),
        ("29.5", "29.50000"),
        ("1/3", "0.33333"),
        ("0/0", "null"),
        ("math.huge", "null"),
        ("{}", "{}"),
        ("{ n = 0 }", "[]"),
        ("{ n = 3, 1, nil, 'x' }", '[1,null,"x"]'),
        ("{ b = 1, a = 'x' }", '{"a":"x","b":1}'),
    ],
)
def test_the_json_writer(game: Game, value: str, text: str) -> None:
    assert game.do(f"return game.addon.encode({value})") == text.encode()


def test_every_text_survives_the_json_writer(game: Game) -> None:
    for text in ['Say "hi" \\ there', "a\nb\r\tc\x01\x1f\x7f", "Größe 경매 %s", "null\x00byte"]:
        game.state[b"text"] = text.encode()
        assert json.loads(game.do("return game.addon.encode(game.text)")) == text


def test_a_decimal_comma_does_no_harm(game: Game) -> None:
    game.do(
        "local f = string.format string.format = function(...) return (f(...):gsub('%.', ',')) end"
    )
    assert game.do("return game.addon.encode(29.5)") == b"29.50000"


def test_a_hidden_value_counts_as_missing(game: Game) -> None:
    game.do("game.npc.guid, game.npc.faction = game.secret, game.secret")
    game.do("game.open('auction') game.run(3)")
    game.do("game.player.faction = game.secret game.reload()")
    assert [b'"faction"' in header for header in game.db[b"heads"].values()] in ([1, 0], [0, 1])
    first = game.fields("open")[0]
    assert "npc" not in first and "fac" not in first and first["maps"] == [1453, 1415, 947, 946]
    game.do("game.fire('AUCTION_HOUSE_SHOW_FORMATTED_NOTIFICATION', 4, 'x', game.secret)")
    game.do("game.click(function() C_AuctionHouse.StartCommoditiesPurchase(5, game.secret) end)")
    assert game.fields("notice") + game.fields("buy") == [
        {"k": "notice", "what": 4},
        {"k": "buy", "item": 5},
    ]


# --- handlers and visits ---------------------------------------------------------------------


def test_an_error_stops_only_its_own_handler() -> None:
    game = Game()
    game.do("C_Map.GetBestMapForUnit = function() error('broken' .. ('!'):rep(500)) end")
    game.do("for i = 1, 30 do game.open('auction') game.close('auction') end game.setGold(5)")
    errors = game.fields("error")
    assert len(errors) == 20
    assert errors[0]["where"] == "auction begins" and "broken" in errors[0]["text"]
    assert {len(e["text"]) for e in errors} == {200}
    assert len(game.fields("close")) == 30
    assert game.errors == []


@pytest.mark.parametrize(
    ("text", "kept"),
    [("('x'):rep(199) .. 'ä'", "x" * 199 + "?"), ("'Größe\\n\\0 5'", "Gr????e?? 5")],
)
def test_the_reader_takes_the_text_of_every_error(text: str, kept: str) -> None:
    """It refuses half a letter, which the cut after 200 bytes could leave."""
    game = Game()
    game.do(f"C_Map.GetBestMapForUnit = function() error({text}, 0) end")
    game.do("game.open('auction') game.reload()")
    assert [r.data["text"] for r in uploaded(game) if r.kind == "error"] == [kept]


def test_an_error_in_a_hook_or_a_timer_becomes_a_record() -> None:
    game = Game()
    game.do("C_AuctionHouse.IsThrottledMessageSystemReady = function() error('broken') end")
    game.do("C_AuctionHouse.GetAuctionInfoByID = function() error('broken') end")
    game.do("game.open('auction') game.run(3)")
    game.do("game.click(function() C_AuctionHouse.PlaceBid(5, 100) end)")
    assert [e["where"] for e in game.fields("error")] == ["own auctions", "PlaceBid"]
    assert game.errors == []


def test_an_event_the_client_does_not_know_costs_only_its_recorder() -> None:
    game = Game("game.dropEvent('COMMODITY_PRICE_UPDATED')")
    assert list(game.state[b"refused"].values()) == [b"COMMODITY_PRICE_UPDATED"]
    game.do("game.fire('COMMODITY_PURCHASE_SUCCEEDED')")
    assert game.fields() == [{"k": "buy_ok"}]


def test_the_addon_uses_no_event_this_client_lacks(game: Game) -> None:
    assert list(game.state[b"refused"].values()) == []


@pytest.mark.parametrize("tells", ["interaction", "own", "both"])
def test_a_visit_begins_and_ends_once(game: Game, tells: str) -> None:
    game.do(f"game.item(2589, 'Linen Cloth', 13) game.tells = '{tells}'")
    game.do("game.open('auction') game.run(5) game.close('auction')")
    assert [r["k"] for r in game.fields()] == ["open", "close"]


WINDOWS = ["auction", "bank", "mail", "merchant"]


@pytest.mark.parametrize("kind", WINDOWS)
@pytest.mark.parametrize("tells", ["interaction", "own"])
def test_a_window_opens_and_closes_either_way(kind: str, tells: str) -> None:
    """One addon waited for MAIL_SHOW alone and never saw it."""
    game = Game(f"game.tells = '{tells}'")
    is_open = f"return game.addon.visit.{kind} ~= nil"
    assert game.do(f"game.open('{kind}') {is_open}")
    assert not game.do(f"game.close('{kind}') {is_open}")


@pytest.mark.parametrize("number", [8, 67, 68])
def test_the_three_kinds_of_a_banker(game: Game, number: int) -> None:
    is_open = "return game.addon.visit.bank ~= nil"
    assert game.do(f"game.fire('PLAYER_INTERACTION_MANAGER_FRAME_SHOW', {number}) {is_open}")
    assert not game.do(f"game.fire('PLAYER_INTERACTION_MANAGER_FRAME_HIDE', {number}) {is_open}")


@pytest.mark.parametrize("kind", WINDOWS)
def test_no_window_stays_open_when_the_world_is_left(game: Game, kind: str) -> None:
    """From elsewhere the bank and the letters read empty."""
    game.do(f"game.open('{kind}') game.travel(5)")
    assert game.do(f"return game.addon.visit.{kind} == nil")


def test_leaving_the_world_ends_a_visit_once(game: Game) -> None:
    game.do("game.item(2589, 'Linen Cloth', 13) game.open('auction') game.run(5)")
    game.do("game.fire('PLAYER_LEAVING_WORLD')")
    assert [r["k"] for r in game.fields()] == ["open", "close"]
    game.do("game.close('auction')")
    assert [r["k"] for r in game.fields()] == ["open", "close"]
    game.do("game.open('auction') game.run(5) game.logout()")
    assert [r.kind for r in uploaded(game)] == ["open", "close", "open", "close", "end"]


# --- the saved file ----------------------------------------------------------------------------


def test_nothing_is_lost_without_an_upload(game: Game) -> None:
    """Five sessions of 120 records, one upload after the last."""
    for _ in range(5):
        game.do("for i = 1, 119 do game.fire('COMMODITY_PURCHASE_SUCCEEDED') end")
        game.do("game.logout() game.run(60) game.start()")
    records = uploaded(game)
    assert len(records) == 600
    assert len({r.session for r in records}) == 5
    assert len(game.db[b"parts"]) == 1 and len(game.db[b"open"]) == 100
    [last, part] = sorted(game.upload(), key=lambda p: len(p.records))
    assert len(part.records) == 500 and len(part.sessions) == 5
    assert len(last.records) == 100 and set(last.sessions) == {max(part.sessions)}


def test_what_a_character_holds_is_in_the_last_part_only() -> None:
    game = Game()
    game.do("for i = 1, 500 do game.fire('COMMODITY_PURCHASE_SUCCEEDED') end")
    game.do("game.addon.setState('gold', { t = game.now - 0.25, gold = 7 }) game.logout()")
    game.do("game.player.guid = 'Player-4711-0B' game.start()")
    game.do("for i = 1, 500 do game.fire('COMMODITY_PURCHASE_SUCCEEDED') end game.logout()")
    states = [part.states for part in game.upload()]
    gold = {"gold": {"t": 1798300000, "gold": 7}}
    assert sorted(states, key=len) == [{}, {}, {"Player-4711-0ABCDEF1": gold, "Player-4711-0B": {}}]


def test_the_newest_parts_are_kept() -> None:
    game = Game()
    game.do("for i = 1, 299 do ForeverAHTraderDB.parts[i] = { t = i, data = 'old' } end")
    game.do("for i = 1, 1000 do game.run(1) game.fire('COMMODITY_PURCHASE_SUCCEEDED') end")
    parts = game.db[b"parts"]
    assert len(parts) == 300
    assert parts[1][b"t"] == 2
    assert [parts[i][b"t"] for i in (299, 300)] == [1798300001, 1798300501]


@pytest.mark.parametrize("broken", ["C_EncodingUtil.CompressString", "C_EncodingUtil.EncodeBase64"])
def test_a_client_that_cannot_compress_loses_nothing(broken: str) -> None:
    game = Game()
    game.do("game.fire('COMMODITY_PURCHASE_SUCCEEDED') game.reload()")
    last = game.db[b"last"]
    game.do(f"{broken}_, {broken} = {broken}, function() end")
    game.do("for i = 1, 700 do game.fire('COMMODITY_PURCHASE_SUCCEEDED') end game.reload()")
    assert game.db[b"last"] == last  # the part of the last logout stays
    assert [e["where"] for e in game.fields("error")] == ["PLAYER_LOGOUT"]
    assert len(game.db[b"open"]) == 704  # 1 + end, 700 + end + error
    game.do(f"{broken} = {broken}_ for i = 1, 296 do game.fire('COMMODITY_PURCHASE_SUCCEEDED') end")
    assert len(game.db[b"parts"]) == 1 and len(game.db[b"open"]) == 0
    assert game.errors == []


def test_a_client_that_never_compresses_does_not_fill_the_file(game: Game) -> None:
    game.do("C_EncodingUtil.CompressString = function() error('gone') end")
    game.do("for i = 1, 12000 do game.fire('COMMODITY_PURCHASE_SUCCEEDED') end")
    assert 9500 <= len(game.db[b"open"]) <= 10000
    assert game.records()[-1]["n"] == 12000


def test_a_full_file_of_a_gear_trader_can_be_uploaded(game: Game) -> None:
    """Gear needs the most room: every record has another link, price and auction."""
    game.do("""
        for i = 1, 250 do
          local id, price = math.random(1000, 30000), math.random(1, 3000) * 100
          game.item(id, "Cloak " .. id, 413)
          game.bags[1][1] = { id, 1, math.random(10000, 13000), " of the Bear" }
          game.run(math.random(3, 9))
          game.click(function()
            C_AuctionHouse.PostItem({ bagID = 1, slotIndex = 1 }, 2, 1, nil, price)
          end)
          game.fire("AUCTION_HOUSE_AUCTION_CREATED", 1.6e9 + math.random(1, 1e6))
        end
    """)
    data = game.db[b"parts"][1][b"data"]
    assert data.startswith(b"FAHT1!")  # one string, not a table: the file stays loadable [A21]
    # half the room for 300 parts: real links are longer, and letters and stock come on top
    assert len(data) > 10_000 and 300 * len(data) < MAX_FILE / 2


def test_a_broken_saved_file_does_not_stop_the_addon() -> None:
    game = Game("game.saved = 'ForeverAHTraderDB = 5'")
    game.do("game.fire('COMMODITY_PURCHASE_SUCCEEDED')")
    assert game.fields() == [{"k": "buy_ok"}]
