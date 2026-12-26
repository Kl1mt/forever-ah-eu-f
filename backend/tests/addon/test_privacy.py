"""P18: the repository is public, so nothing in it names a real player (spec 13 section 9).

A file that was recorded in the game gets invented names before it becomes a fixture, and they
stand on the lists here."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from fah.addon import chunks
from fah.addon.model import DAY
from fah.addon.where import HOUSE_NAMES
from tests.addon import example
from tests.addon.game import Game
from tests.addon.records import BERT, ORK, Play, saved

NAMES = {
    "Testalda",
    "Testalda Beispiel",
    "Testbert Beispiel",
    "Testork Beispiel",
    "Fremder Spieler",
}
GUIDS = re.compile(r"Player-(1-000000[0-9A-Fa-f]{2}|4711-0ABCDEF[0-9]|4711-0B|4811-0ABCDEF1)")
ACCOUNTS = {"<account>"}

REPO = Path(__file__).resolve().parents[3]
FOLDERS = ("addon", "backend/tests", "docs", "frontend/e2e", "frontend/src")
NO_TEXT = {".png", ".pyc", ".woff2"}

GUID = re.compile(r"Player-\d+-[0-9A-Fa-f]+(?![0-9A-Fa-f{])")  # `{`: the test makes the rest
ACCOUNT = re.compile(r"Account[\\/]+([^\\/\n]+)[\\/]")
TABLE = re.compile(r"\{[^{}]*\}")  # one without tables in it, in Python, Lua, JSON and TypeScript
NAME = re.compile(r"""\bname["'\]]*\s*[:=]\s*(["'])(?!\1)(.*?)\1""")  # "" is no name
OF_A_CHARACTER = re.compile(r"\b(faction|region|build)\b")


def strangers(text: str) -> set[str]:
    """Every name of a character, GUID and account folder that is on no list, in a text and in
    the parts of the addon that it holds."""
    found = set()
    for packed in chunks.MARK.findall(text.encode()):
        body, _ = chunks._unpack(packed)
        if body is not None:
            found |= strangers(json.dumps(body, ensure_ascii=False))
            players = {header.get("name") for header in body["s"].values()}
            senders = {r.get("from") for r in body["r"] if r["k"] == "letter"}
            found |= (players | senders - HOUSE_NAMES.keys()) - NAMES - {None}
        elif len(packed) > 100:  # the shorter ones are inventions of the tests
            found.add("a part that cannot be read")

    text = text.replace('\\"', '"')  # the saved file holds JSON in its strings
    found |= {guid for guid in GUID.findall(text) if not GUIDS.fullmatch(guid)}
    found |= set(ACCOUNT.findall(text)) - ACCOUNTS

    def look(table: re.Match[str]) -> str:
        if OF_A_CHARACTER.search(table[0]):
            found.update({name for _, name in NAME.findall(table[0])} - NAMES)
        return ""

    while (outside := TABLE.sub(look, text)) != text:
        text = outside
    return found


def test_nothing_in_the_repository_names_a_real_player() -> None:
    found = {}
    for path in (p for folder in FOLDERS for p in (REPO / folder).rglob("*")):
        if path.is_file() and path.suffix not in NO_TEXT and path != Path(__file__):
            names = strangers(path.read_bytes().decode(errors="replace"))
            if names:
                found[str(path.relative_to(REPO))] = names
    assert found == {}


WHO, ID = "Not Listed", "Player-99999-99999999"


def letter(**fields: Any) -> Play:
    play = Play()
    play.sold(20, 10, 1, 100, **fields)
    return play


@pytest.mark.parametrize(
    ("text", "found"),
    [
        (saved(Play(name=WHO)).decode(), {WHO}),
        (saved(Play(guid=ID, name=None)).decode(), {ID}),
        (saved(letter(**{"from": WHO})).decode(), {WHO}),
        (saved(letter(**{"from": "Alliance Auction House"})).decode(), set()),
        ("FAHT1!" + "A" * 101, {"a part that cannot be read"}),
        (f'{{"characters": [{{"name": "{WHO}", "faction": "Horde", "state": {{}}}}]}}', {WHO}),
        (f"const alt = {{ guid: '{ID}', name: '{WHO}', faction: 'Horde' }}", {ID, WHO}),
        (f'HEADER = {{"guid": ALDA, "region": "EU", "name": "{WHO}"}}', {WHO}),
        ('{"guid": ALDA, "kind": "sale", "name": "Tunic"}', set()),  # an entry, with its item
        ("WTF/Account/<account>/SavedVariables/ForeverAHTrader.lua", set()),
        ("WTF/Account/NOT#1/SavedVariables/ForeverAHTrader.lua", {"NOT#1"}),
        (r"WTF\\Account\\NOT#1\\SavedVariables", {"NOT#1"}),
    ],
)
def test_what_is_on_no_list_is_found(text: str, found: set[str]) -> None:
    assert strangers(text) == found


def test_the_open_part_of_a_saved_file_is_read_too() -> None:
    game = Game('game.player.name, game.player.surname = "Not", "Listed"')
    game.do("game.reload()")
    assert strangers(game.saved.decode()) == {WHO}
    assert strangers(chunks.MARK.sub(b"", game.saved).decode()) == {WHO}


def test_who_plays_in_the_tests_is_invented(game: Game) -> None:
    one, _ = example.first_evening()
    others = [Play(9 * DAY + i, guid=guid) for i, guid in enumerate((BERT, ORK))]
    assert strangers(saved(one, example.second_evening(one), *others).decode()) == set()
    game.do("game.reload()")
    assert strangers(game.saved.decode()) == set()
