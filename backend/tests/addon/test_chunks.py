"""Reading the addon's saved file (spec 13 section 1): the table, the limits, broken files."""

from __future__ import annotations

import base64
import contextlib
import json
import random
import tracemalloc
import weakref
import zlib
from typing import Any

import pytest

from fah import cli
from fah.addon import chunks
from fah.addon.chunks import Part, UploadError, missing_numbers, read_parts
from fah.addon.report import describe

NOW = 1_798_500_000  # 2026-12-28
S = 1_798_400_000  # a session
GUID = "Player-4811-0ABCDEF1"
HEADER = {"guid": GUID, "name": "Testalda", "faction": "Alliance", "region": "EU", "mode": 15}


def record(n: int, kind: str = "buy_ok", **fields: Any) -> dict[str, Any]:
    return {"s": S, "n": n, "t": S + n, "k": kind, **fields}


def pack(body: Any) -> bytes:
    text = body if isinstance(body, bytes) else json.dumps(body).encode()
    return b"FAHT1!" + base64.b64encode(zlib.compress(text))


def body(records: list[Any], **changes: Any) -> dict[str, Any]:
    return {
        "f": 1,
        "a": "1.0.0",
        "db": "ab12CD34",
        "s": {str(S): HEADER},
        "r": records,
        **changes,
    }


def saved(*parts: bytes) -> bytes:
    """A saved file: Lua code with each part as a string of its own."""
    lines = b"".join(b'"' + p + b'", -- [%d]\n' % i for i, p in enumerate(parts, 1))
    return b'\nForeverAHTraderDB = {\n["db"] = "ab12CD34",\n["parts"] = {\n' + lines + b"},\n}\n"


def read(raw: bytes) -> list[Part | None]:
    return list(read_parts(raw, NOW))


def only(raw: bytes) -> Part:
    [part] = read(raw)
    assert part is not None
    return part


def test_every_part_of_a_saved_file_is_found() -> None:
    first, second = read(saved(pack(body([record(1), record(2)])), pack(body([record(3)]))))
    assert first is not None and second is not None
    assert [r.id for r in first.records] == [f"ab12CD34-{S}-1", f"ab12CD34-{S}-2"]
    assert [r.n for r in second.records] == [3]
    assert first.version == "1.0.0" and first.sessions == {S: HEADER}


@pytest.mark.parametrize("raw", [b"", b"ForeverAHTraderDB = {}", b"FAHT1!", b"FAHT2!abcd"])
def test_no_part_at_all(raw: bytes) -> None:
    with pytest.raises(UploadError, match="no data of the addon"):
        read(raw)


def test_a_damaged_part_costs_only_itself() -> None:
    good = pack(body([record(1)]))
    cut_off = good[: len(good) // 2]
    for bad in (cut_off, pack(b"no json"), pack([1, 2]), pack(body([record(1)], db="../x"))):
        parts = read(saved(good, bad, good))
        assert [p is None for p in parts] == [False, True, False]


@pytest.mark.parametrize(
    ("changes", "skipped"),
    [
        ({"s": []}, {"no session": 1}),
        ({"s": {"x": HEADER, "\u00b2": HEADER, "1" * 11: HEADER}}, {"no session": 1}),
        ({"s": {str(S): 7}}, {"no session": 1}),
        ({"r": [1, None, "x", [], record(1)]}, {"damaged": 4}),
        ({"st": [1]}, {}),
        ({"st": {GUID: []}}, {}),
    ],
)
def test_a_part_of_another_form_raises_nothing(
    changes: dict[str, Any], skipped: dict[str, int]
) -> None:
    part = only(saved(pack(body([record(1)], **changes))))
    assert (part.skipped, part.states) == (skipped, {})
    known = "no session" not in skipped
    assert (len(part.records), part.sessions) == ((1, {S: HEADER}) if known else (0, {}))


@pytest.mark.parametrize("word", [b"NaN", b"Infinity", b"-Infinity"])
def test_a_number_that_json_does_not_know_costs_the_part(word: bytes) -> None:
    """The database would refuse the whole upload because of it."""
    text = json.dumps(body([record(1, "quote", unit=959)])).encode().replace(b"959", word)
    assert read(saved(pack(text), pack(body([record(2)]))))[0] is None


def test_records_that_are_no_list_cost_the_part() -> None:
    assert read(saved(pack(body([], r={"1": record(1)})))) == [None]


def test_a_single_wrong_bit_never_changes_a_record() -> None:
    """The reason for zlib: raw Deflate accepts most wrong bits (spec 12 section 9)."""
    text = json.dumps(body([record(1, "quote", unit=959, total=9590)])).encode()
    packed = bytearray(zlib.compress(text))
    want = only(pack(text)).records
    for i in range(len(packed) * 8):
        packed[i // 8] ^= 1 << (i % 8)
        part = read(b"FAHT1!" + base64.b64encode(bytes(packed)))[0]
        assert part is None or part.records == want
        packed[i // 8] ^= 1 << (i % 8)


@pytest.mark.parametrize("version", [None, 7, "1.0\x00", "1" * 301])
def test_a_version_that_is_no_text(version: Any) -> None:
    part = only(pack(body([record(1)], a=version)))
    assert part.version == "" and len(part.records) == 1


def test_a_newer_format_is_refused_as_a_whole() -> None:
    with pytest.raises(UploadError, match="newer version"):
        read(saved(pack(body([record(1)])), pack(body([record(2)], f=2))))


def test_a_newer_addon_may_send_more() -> None:
    part = only(pack(body([record(1, "buy", item=2589, qty=10, new=[1]), record(2, "dance")])))
    assert [r.data for r in part.records] == [{"item": 2589, "qty": 10}]
    assert part.skipped == {"unknown kind": 1}


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"qty": 0}, "value out of range"),
        ({"qty": 10_000_001}, "value out of range"),
        ({"qty": -1}, "value out of range"),
        ({"qty": 1.5}, "value out of range"),
        ({"qty": True}, "value out of range"),
        ({"qty": "10"}, "value out of range"),
        ({"item": 10**11 + 1}, "value out of range"),
        ({"qty": None}, "incomplete"),
        ({"t": 1_793_750_399}, "time out of range"),  # a second before launch day
        ({"t": NOW + 601}, "time out of range"),
        ({"t": None}, "damaged"),
        ({"n": 0}, "damaged"),
        ({"s": S + 1}, "no session"),
        ({"k": ["buy"]}, "unknown kind"),
    ],
)
def test_a_bad_record_costs_only_itself(change: dict[str, Any], reason: str) -> None:
    good = [record(1, "buy", item=2589, qty=10), record(3)]
    part = only(pack(body([good[0], record(2, "buy", item=2589, qty=10) | change, good[1]])))
    assert [r.n for r in part.records] == [1, 3]
    assert part.skipped == {reason: 1}


@pytest.mark.parametrize("text", ["a\x00b", "\ud83d", "x" * 301, 7])
def test_a_text_the_database_cannot_hold(text: Any) -> None:
    letter = record(1, "letter", seen=S, left=29.5)
    part = only(pack(body([letter | {"name": text}, letter | {"n": 2, "name": "Zoë"}])))
    assert [r.data.get("name") for r in part.records] == ["Zoë"]


def test_a_byte_that_is_no_text_costs_one_record() -> None:
    letter = record(1, "letter", seen=S, left=29.5, name="Zoe")
    raw = json.dumps(body([letter, letter | {"n": 2, "name": "Tom"}])).encode()
    part = only(pack(raw.replace(b"Zoe", b"Zo\xeb")))
    assert [r.data["name"] for r in part.records] == ["Tom"]


SOLD = [2589, "item:2589", -300, 33, 0, 0]  # a line of a visit to a merchant


def shop(n: int, *rows: list[Any], **fields: Any) -> dict[str, Any]:
    visit = {"from": S, "after": 0, "npc": 5, "rise": 9_900, "fall": 0, "rows": list(rows)}
    return record(n, "shop", **(visit | fields))


def test_a_row_has_a_fixed_length_and_may_hold_null() -> None:
    part = only(pack(body([shop(1, SOLD, [4306, None, 0, 5000, 0, 0]), shop(2, SOLD[:2])])))
    assert [r.data["rows"] for r in part.records] == [[SOLD, [4306, None, 0, 5000, 0, 0]]]
    assert part.skipped == {"value out of range": 1}


@pytest.mark.parametrize("field", ["from", "after", "rise", "fall", "rows"])
def test_a_visit_to_a_merchant_without_one_of_these_says_nothing(field: str) -> None:
    """The gold decides what was sold, and `after` which crafts belong to the visit (3.7)."""
    part = only(pack(body([shop(1, SOLD), shop(2, SOLD, **{field: None})])))
    assert [r.n for r in part.records] == [1] and part.skipped == {"incomplete": 1}
    assert len(only(pack(body([shop(1, SOLD, npc=None)]))).records) == 1


@pytest.mark.parametrize(
    ("whole", "field", "entry", "most"),
    [
        (record(1, "letter", seen=S, left=29.5), "att", [2589, "item:2589", 5, "Linen Cloth"], 16),
        (record(1, "recipe", spell=3915), "need", [2589, 5], 30),
        (record(1, "made", item=4344, qty=1), "back", [2589, 5], 30),
        (record(1, "open"), "maps", 1453, 30),
        (shop(1), "rows", SOLD, 500),
    ],
    ids=lambda v: v if isinstance(v, str) else "",
)
def test_the_longest_lists(whole: dict[str, Any], field: str, entry: Any, most: int) -> None:
    """The addon never writes a longer one, and a few bytes of a file must not become minutes of
    work for the import."""
    longer = whole | {"n": 2, field: [entry] * (most + 1)}
    part = only(pack(body([whole | {field: [entry] * most}, longer])))
    assert [len(r.data[field]) for r in part.records] == [most]
    assert part.skipped == {"value out of range": 1}


@pytest.mark.parametrize(
    ("field", "good", "bad"),
    [
        ("count", 0, -1),
        ("count", 10_000_000, 10_000_001),
        ("gold", 0, -1),
        ("gold", 10**11, 10**11 + 1),
        ("left", 0, -0.001),
        ("left", 31, 31.001),
    ],
)
def test_the_limits_of_a_number(field: str, good: int, bad: float) -> None:
    letter = record(1, "letter", seen=S, left=29.5)
    part = only(pack(body([letter | {field: good}, letter | {"n": 2, field: bad}])))
    assert [r.data[field] for r in part.records] == [good]
    assert part.skipped == {"value out of range": 1}


def test_a_field_that_is_missing() -> None:
    """What the game did not tell costs a record only if nothing is left to say."""
    part = only(pack(body([record(1, "notice", what=4), record(2, "notice", id=7)])))
    assert [r.data for r in part.records] == [{"what": 4}]
    assert part.skipped == {"incomplete": 1}


def test_a_record_names_another_one() -> None:
    taken = record(1, "taken", of=f"{S}-12")
    part = only(pack(body([taken, *(taken | {"n": 2, "of": bad} for bad in (12, "12", "a-1"))])))
    assert [r.data for r in part.records] == [{"of": f"{S}-12"}]


def test_a_header_needs_only_its_character() -> None:
    header = HEADER | {"region": 3, "pvp": True, "prev": 10**10, "prev_n": 6}
    part = only(pack(body([record(1)], s={str(S): header, str(S - 1): {"name": "Testalda"}})))
    wanted = {k: v for k, v in header.items() if k not in ("region", "pvp", "prev")}
    assert part.sessions == {S: wanted} and len(part.records) == 1


@pytest.mark.parametrize("time", [1, 1_793_750_399, 4_102_444_801, 10**15])
def test_a_time_that_is_no_date(time: int) -> None:
    """Whoever makes a date of it later may rely on it."""
    letter = record(1, "letter", seen=time, left=29.5)
    visit = shop(2, **{"from": time})
    state = {GUID: {"gold": {"t": time, "gold": 5}, "mail": {"t": S, "more": 0}}}
    part = only(pack(body([letter, visit, record(3)], st=state)))
    assert [r.n for r in part.records] == [3] and part.skipped == {"value out of range": 2}
    assert part.states == {GUID: {"mail": {"t": S, "more": 0}}}


@pytest.mark.parametrize(("prev", "kept"), [(1, True), (S - 1, True), (S, False), (S + 1, False)])
def test_the_session_before_has_a_smaller_number(prev: int, kept: bool) -> None:
    """The readers follow `prev` from session to session. One that names itself, or two that name
    each other, would lead them round in a circle."""
    header = HEADER | {"prev": prev, "prev_n": 6}
    part = only(pack(body([record(1)], s={str(S): header, str(S + 1): HEADER | {"prev": S}})))
    assert part.sessions[S] == (header if kept else HEADER)
    assert part.sessions[S + 1]["prev"] == S and len(part.records) == 1


def test_what_a_character_holds() -> None:
    goods = [[2589, "item:2589", 20]]
    state = {
        GUID: {
            "gold": {"t": S, "gold": 1_200_000},
            "bags": {"t": S, "rows": goods * 501},
            "bank": {"rows": goods},  # nobody knows when this was
            "mail": {"t": "late", "rows": goods},
            "auctions": {"t": S},
        },
        "Creature-1": {"gold": {"t": S, "gold": 1}},
    }
    part = only(pack(body([], st=state)))
    assert set(part.states) == {GUID} and set(part.states[GUID]) == {"gold", "bags"}
    assert len(part.states[GUID]["bags"]["rows"]) == 501
    for name in ("bags", "bank", "mail"):
        most, more = ({name: {"t": S, "rows": goods * n}} for n in (3_000, 3_001))
        assert only(pack(body([], st={GUID: most}))).states == {GUID: most}
        assert only(pack(body([], st={GUID: more}))).states == {GUID: {}}


def test_limits_of_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    limits = (chunks.MAX_FILE, chunks.MAX_PARTS, chunks.MAX_TOTAL, chunks.MAX_RECORDS)
    assert limits == (8_000_000, 400, 60_000_000, 200_000)
    assert (chunks.MAX_SESSIONS, chunks.MAX_CHARACTERS) == (10_000, 100)
    part = pack(body([record(1)]))
    with pytest.raises(UploadError, match="too large"):
        read(part + b" " * chunks.MAX_FILE)
    with pytest.raises(UploadError, match="more parts"):
        read(saved(*[part] * 401))
    monkeypatch.setattr(chunks, "MAX_RECORDS", 2)
    with pytest.raises(UploadError, match="more notes"):
        read(saved(part, part, part))
    monkeypatch.setattr(chunks, "MAX_TOTAL", 500)
    with pytest.raises(UploadError, match="too large"):
        read(saved(part, part, part))


def test_every_line_of_a_visit_counts_as_a_record(monkeypatch: pytest.MonkeyPatch) -> None:
    """They are stored one by one (section 1): without this a file could hold 7,800 visits of
    500 lines. What is skipped counts too, because reading it took the same time."""
    visits = pack(body([shop(1, SOLD, SOLD, SOLD), record(2), record(3, "dance"), shop(4)]))
    monkeypatch.setattr(chunks, "MAX_RECORDS", 6)
    assert len(only(visits).records) == 3
    for raw in (saved(visits, pack(body([record(5)]))), pack(body([shop(1, *[SOLD] * 7)]))):
        with pytest.raises(UploadError, match="more notes than the addon keeps"):
            read(raw)


def test_at_most_ten_thousand_sessions_in_a_file() -> None:
    """The header of a session stands in every part that holds records of it."""
    many = {str(S + i): HEADER for i in range(10_000)}
    first, again = pack(body([], s=many)), pack(body([record(1)]))
    assert len(read(saved(first, again))) == 2
    for more in (body([], s={str(S - 1): HEADER}), body([], db="ab12CD35")):
        with pytest.raises(UploadError, match="more logins than the addon keeps"):
            read(saved(first, again, pack(more)))


def test_at_most_a_hundred_characters_with_a_state_in_a_file() -> None:
    def states(first: int, last: int) -> bytes:
        gold = {"gold": {"t": S, "gold": 1}}
        return pack(body([], st={f"Player-1-{i:08X}": gold for i in range(first, last + 1)}))

    assert len(read(saved(states(1, 60), states(50, 100)))) == 2
    with pytest.raises(UploadError, match="more characters than the addon keeps"):
        read(saved(states(1, 60), states(50, 101)))


def test_the_states_of_a_file_are_at_most_five_million_characters_of_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """All of them are in memory together: 100 characters with 9,000 goods each were 6 MB of file
    and 200 MB of memory. The addon writes them in one part, so they have two million at most."""
    assert chunks.MAX_STATE_SIZE == 5_000_000
    states = {GUID: {"bags": {"t": S, "rows": [[2589, "item:2589", 20]] * 3}}}
    part = pack(body([], st=states))
    monkeypatch.setattr(chunks, "MAX_STATE_SIZE", 2 * len(json.dumps(states)))
    assert len(read(saved(part, part))) == 2
    with pytest.raises(UploadError, match="more characters than the addon keeps"):
        read(saved(part, part, part))


def test_two_parts_are_never_in_memory_at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """The process has 400 MB for all users, and 2 MB of text are many times that as objects."""

    class Body(dict[str, Any]):
        """A dictionary that can be watched."""

    class Watched(Part):
        __slots__ = ("__weakref__",)

    alive: list[weakref.ref[Any]] = []
    unpack = chunks._unpack

    def unpacked(packed: bytes) -> tuple[Body, int]:
        assert [ref() for ref in alive] == [None] * len(alive)
        found, size = unpack(packed)
        out = Body(found or {})
        alive.append(weakref.ref(out))
        return out, size

    def part(**fields: Any) -> Part:
        out = Watched(**fields)
        alive.append(weakref.ref(out))
        return out

    monkeypatch.setattr(chunks, "_unpack", unpacked)
    monkeypatch.setattr(chunks, "Part", part)
    for found in read_parts(saved(*[pack(body([record(n)])) for n in (1, 2, 3)]), NOW):
        assert found is not None
        del found
    assert len(alive) == 6


def test_a_file_full_of_marks_is_not_listed() -> None:
    """A million tiny parts: only as many are looked for as a file may hold."""
    raw = b"FAHT1!A" * 1_000_000
    tracemalloc.start()
    try:
        with pytest.raises(UploadError, match="more parts"):
            read(raw)
        assert tracemalloc.get_traced_memory()[1] < 1_000_000
    finally:
        tracemalloc.stop()


def test_a_part_of_two_million_bytes() -> None:
    text = json.dumps(body([record(1)])).encode()
    assert only(pack(text.ljust(1_999_999))).records
    assert read(pack(text.ljust(2_000_001))) == [None]


def test_a_bomb_is_not_unpacked() -> None:
    bomb = pack(b'{"f":1,"r":"' + b"a" * 50_000_000 + b'"}')
    assert len(bomb) < 100_000
    assert read(bomb) == [None]
    deep = pack(b"[" * 100_000 + b"]" * 100_000)
    assert read(deep) == [None]


def test_random_bytes_never_raise_anything_else() -> None:
    rng = random.Random(1)
    good = saved(pack(body([record(1, "buy", item=1, qty=1), record(2)])))
    for _ in range(300):
        raw = bytearray(good)
        for _ in range(rng.randint(1, 5)):
            raw[rng.randrange(len(raw))] = rng.randrange(256)
        with contextlib.suppress(UploadError):
            read(bytes(raw))


def test_records_that_are_missing() -> None:
    later = S + 1000
    sessions = {S: HEADER, later: HEADER | {"prev": S, "prev_n": 6}}
    # 1 to 6 were written, 4 and 6 are not here; the second session is whole
    assert missing_numbers(sessions, {S: [1, 2, 3, 5], later: [1, 2]}) == {S: 2}
    assert missing_numbers(sessions, {S: range(1, 7), later: [1, 2]}) == {}
    # nothing at all is here of the session before
    assert missing_numbers({later: sessions[later]}, {later: [1]}) == {S: 6}


def test_report() -> None:
    state = {GUID: {"gold": {"t": S, "gold": 5}, "bags": {"t": S, "rows": []}}}
    first = pack(body([record(1, "buy", item=2589, qty=10), record(3)]))
    again = pack(body([record(3), record(4)], st=state))
    lines = list(describe(read(saved(first, again, b"FAHT1!abcd")), records=True))
    assert lines[:3] == [
        "parts: 2 read, 1 damaged; addon 1.0.0",
        "records: 3; skipped: none",
        "kinds: 2 buy_ok, 1 buy",
    ]
    assert lines[4] == "  2026-12-27 19:33:20  character 1 (Alliance, ?): 3 records, 1 missing"
    assert lines[5] == (
        "holds character 1: gold at 2026-12-27 19:33:20: 5 copper; "
        "bags at 2026-12-27 19:33:20: 0 goods"
    )
    assert lines[6].endswith("buy       item=2589 qty=10")


def test_command(
    tmp_path: Any, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("fah.cli.time.time", lambda: float(NOW))
    file = tmp_path / "ForeverAHTrader.lua"
    file.write_bytes(saved(pack(body([record(1)]))))
    assert cli.main(["addon-check", "--file", str(file)]) == 0
    assert "records: 1; skipped: none" in capsys.readouterr().out
    file.write_bytes(b"nothing")
    assert cli.main(["addon-check", "--file", str(file)]) == 1
    assert "no data of the addon" in capsys.readouterr().err
