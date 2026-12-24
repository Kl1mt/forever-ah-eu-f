"""The addon's records, sessions, visits and saved file (spec 12 sections 2, 3 and 9)."""

from __future__ import annotations

import json
import zlib

import pytest

from fah.addon.chunks import Part, Record, read_parts
from tests.addon.game import Game


def upload(game: Game) -> list[Part]:
    """What the server reads out of the saved file."""
    parts = [part for part in read_parts(game.saved, game.now) if part is not None]
    assert not any(part.skipped for part in parts)
    return parts


def uploaded(game: Game) -> list[Record]:
    """Every record of the saved file once, in its order."""
    found = {(r.session, r.n): r for part in upload(game) for r in part.records}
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
    [first, second] = upload(game)[-1].sessions.values()
    assert first == {
        "guid": "Player-4711-0ABCDEF1",
        "name": "Testalda",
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
    last = upload(game)[-1]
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
    first = game.fields("open")[0]
    assert "npc" not in first and "fac" not in first and first["maps"] == [1453, 1415, 947, 946]


# --- handlers and visits ---------------------------------------------------------------------


def test_an_error_stops_only_its_own_handler() -> None:
    game = Game()
    game.do("C_Map.GetBestMapForUnit = function() error('broken') end")
    game.do("for i = 1, 30 do game.open('auction') game.close('auction') end game.setGold(5)")
    errors = game.fields("error")
    assert len(errors) == 20
    assert errors[0]["where"] == "auction begins" and "broken" in errors[0]["text"]
    assert len(game.fields("close")) == 30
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


def test_leaving_the_world_ends_every_visit(game: Game) -> None:
    game.do("game.item(2589, 'Linen Cloth', 13) game.open('auction') game.run(5)")
    game.do("game.fire('PLAYER_LEAVING_WORLD') game.close('auction')")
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
    [last, part] = sorted(upload(game), key=lambda p: len(p.records))
    assert len(part.records) == 500 and len(part.sessions) == 5
    assert len(last.records) == 100 and set(last.sessions) == {max(part.sessions)}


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


def test_parts_are_small(game: Game) -> None:
    game.do("game.item(4306, 'Silk Cloth', 150)")
    game.do(
        "for i = 1, 500 do game.run(7) game.click(function()"
        " C_AuctionHouse.StartCommoditiesPurchase(4306, i) end) end"
    )
    data = game.db[b"parts"][1][b"data"]
    assert data.startswith(b"FAHT1!") and len(data) < 12_000
    assert zlib.crc32(data)  # one string, not a table: the file stays loadable [A21]


def test_a_broken_saved_file_does_not_stop_the_addon() -> None:
    game = Game("game.saved = 'ForeverAHTraderDB = 5'")
    game.do("game.fire('COMMODITY_PURCHASE_SUCCEEDED')")
    assert game.fields() == [{"k": "buy_ok"}]
