"""The letters in a simulated mailbox with random timing (spec 12 sections 6 and 12).

The game gives letters no number, so the addon can lose one or record it twice. These tests
measure how often: what the client listed is compared with what was recorded, per content.

The numbers in the spec come from long runs: `uv run python -m tests.addon.test_mailbox 1 3`
plays every setting with the seeds 1 and 2, about 7,000 letters each (a third argument picks
settings by a part of their name). LuaJIT is twice as fast as the game's Lua 5.1, and its random
numbers are the same on every machine."""

from __future__ import annotations

import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from typing import Any

import pytest
from lupa.luajit21 import LuaRuntime

from tests.addon.game import CLIENT, Game, items

BASE = {
    "letters": 500,  # a day, half of them in the four hours the player is there
    "group": 12,  # equal letters at once, at most
    "mixed": False,  # letters of several goods at once
    "apart": 1,  # 0: letters that come at once are all of one moment
    "collects": 0.9,  # share of the visits in which an "open all" addon runs
    "leaves": 0.0,  # share of the letters it leaves lying
    "reloads": 0.25,  # share of the visits with a /reload after it
    "soon": 240,  # seconds until then, at most
    "germanAfter": 0,  # day after which the client's language changes
}
LYING = {"collects": 0.6, "leaves": 0.3}
SLOW = {"fastest": 0.5, "slowest": 3, "latest": 3}
SLOW |= {"lateInvoice": 0.1, "lateSubject": 0.05, "lateGoods": 0.1}
# What the player does, and how the client behaves. Which of these is right, nobody knows [A25].
SETTINGS: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {
    "heavy days": ({}, {}),
    "groups of up to 40": ({"group": 40}, {}),
    "light days": ({"letters": 30, "group": 5}, {}),
    "lists of 50 letters": ({}, {"listed": 50}),
    "lists of 50, the days left count down": (LYING, {"listed": 50, "countsDown": True}),
    "a new list every 15 seconds": ({}, {"pause": 15}),
    "a closed mailbox reads empty": (LYING, SLOW | {"readsEmpty": True}),
    "the list is gone after the closing": (LYING, {"readsEmpty": True, "dropsList": True}),
    "many a /reload": (LYING | {"reloads": 0.6, "soon": 40}, {}),
    "the list is gone after a /reload": (LYING | {"reloads": 0.6}, {"keepsList": False}),
    "the texts load again after a /reload": (
        LYING | {"reloads": 0.8, "soon": 40},
        SLOW | {"loadsAgain": True, "lateInvoice": 0.4, "lateSubject": 0.1, "lateGoods": 0.4},
    ),
    "a slow server": ({}, SLOW),
    "letters of one moment": ({"apart": 0}, {}),
    "letters of one moment, a slow server": ({"apart": 0}, SLOW),
    "light days, letters of one moment": ({"letters": 30, "group": 5, "apart": 0}, {}),
    "up to 60 goods of one moment, some load late": (
        LYING | {"group": 60, "apart": 0, "mixed": True},
        {"lateInvoice": 0.1, "lateGoods": 0.1},
    ),
    "another language after a day": (LYING | {"germanAfter": 1}, {}),
    "the days left count down": (LYING | {"reloads": 0.6, "soon": 40}, {"countsDown": True}),
    "a letter every half a second, count down": (LYING | {"row": 0.5}, {"countsDown": True}),
    "a few different goods, count down": (
        {"letters": 12, "group": 5, "mixed": True},
        {"countsDown": True},
    ),
    "days left in whole seconds": (LYING | {"reloads": 0.6}, {"wholeSeconds": True}),
    "count down in whole seconds": (
        LYING | {"reloads": 0.6},
        {"wholeSeconds": True, "countsDown": True},
    ),
}
NUMBERS = ("count", "bid", "buyout", "dep", "cut")


def simulate(setting: str, seed: int, size: int = 1) -> Counter[str]:
    """`size` times about a thousand letters."""
    player, client = SETTINGS[setting]
    player = BASE | player
    days = size * (1000 // player["letters"] + 1)
    game = Game(runtime=LuaRuntime)
    game.do("for name, value in pairs(options) do mail.settings[name] = value end", **client)
    game.do("game.crash()")
    evenings = (CLIENT / "evenings.lua").read_text()
    game.do(evenings, **player, seed=seed, days=days)
    assert game.errors == [] and game.fields("error") == []

    def content(letter: dict[str, Any], name: str) -> tuple[Any, ...]:
        numbers = NUMBERS if "type" in letter else NUMBERS[:1]
        return letter["what"], name, *(letter.get(key, 1) for key in numbers)

    listed: Counter[tuple[Any, ...]] = Counter()
    gone: Counter[tuple[Any, ...]] = Counter()
    for sent in items(game.mail[b"letters"]):
        letter: dict[str, Any] = {
            k.decode(): v.decode() if isinstance(v, bytes) else v for k, v in sent.items()
        }
        if letter.get("listed") and "subject" not in letter:
            key = content(letter, f"Item {letter['item'] - 5000}")
            listed[key] += 1
            gone[key] += 1 if letter.get("gone") else 0
    recorded: dict[str, tuple[Any, ...]] = {}
    unread = 0  # taken before the addon could read all of them
    for record in game.records("letter"):
        if "part" in record:
            unread += 1
        else:
            key = content(record, record["name"].removeprefix("Deutsch: "))
            recorded[f"{record['s']}-{record['n']}"] = key
    records = Counter(recorded.values())
    taken = Counter(recorded[record["of"]] for record in game.records("taken"))
    lost, twice = (listed - records).total(), (records - listed).total()
    known = min(lost, unread)
    return Counter(
        listed=listed.total(),
        lost=lost - known,
        twice=twice + unread - known,
        unread=unread,
        unmarked=max((gone - taken).total() - unread, 0),  # gone, but without a record `taken`
        wrong=(taken - gone).total(),  # recorded as taken, but still there
    )


@pytest.mark.parametrize("setting", SETTINGS)
def test_letters_are_neither_lost_nor_counted_twice(setting: str) -> None:
    result = simulate(setting, seed=1)
    assert result["listed"] >= 900
    assert result["lost"] <= 0.001 * result["listed"], result
    assert result["twice"] <= 0.003 * result["listed"], result
    assert result["unread"] <= 0.005 * result["listed"], result
    assert result["unmarked"] <= 0.005 * result["listed"], result
    assert result["wrong"] == 0, result


def main(first: int, last: int, only: str = "") -> None:
    settings = [name for name in SETTINGS if only in name]
    with ProcessPoolExecutor() as pool:
        runs = {
            name: [pool.submit(simulate, name, seed, 5) for seed in range(first, last)]
            for name in settings
        }
        for name, results in runs.items():
            total = sum((r.result() for r in results), Counter[str]())
            kinds = ("lost", "twice", "unread", "unmarked", "wrong")
            share = {k: f"{100 * total[k] / total['listed']:.3f}%" for k in kinds}
            print(f"{name:40}", dict(total), share, flush=True)


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]), *sys.argv[3:])
