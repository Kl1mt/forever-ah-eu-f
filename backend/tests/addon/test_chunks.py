"""Reading the addon's saved file (spec 13 section 1): the table, the limits, broken files."""

from __future__ import annotations

import base64
import contextlib
import json
import random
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
        ({"item": 10**15 + 1}, "value out of range"),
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


def test_lists_and_rows() -> None:
    row = [2589, "item:2589", -300, 33, 0, 0]
    shop = record(1, "shop", **{"from": S}, rows=[row, [4306, None, 0, 5000, 0, 0]])
    part = only(pack(body([shop, shop | {"n": 2, "rows": [row] * 501}])))
    assert part.records[0].data["rows"] == [row, [4306, None, 0, 5000, 0, 0]]
    assert part.skipped == {"value out of range": 1}
    short = shop | {"rows": [[2589, "item:2589"]]}
    assert only(pack(body([short]))).skipped == {"value out of range": 1}


@pytest.mark.parametrize(
    ("field", "good", "bad"),
    [
        ("count", 0, -1),
        ("count", 10_000_000, 10_000_001),
        ("gold", 0, -1),
        ("gold", 10**15, 10**15 + 1),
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
    header = HEADER | {"region": 3, "pvp": True, "prev": S - 1}
    part = only(pack(body([record(1)], s={str(S): header, str(S - 1): {"name": "Testalda"}})))
    wanted = {k: v for k, v in header.items() if k not in ("region", "pvp")}
    assert part.sessions == {S: wanted} and len(part.records) == 1


@pytest.mark.parametrize("time", [1, 1_793_750_399, 4_102_444_801, 10**15])
def test_a_time_that_is_no_date(time: int) -> None:
    """Whoever makes a date of it later may rely on it."""
    letter = record(1, "letter", seen=time, left=29.5)
    shop = record(2, "shop", rows=[], **{"from": time})
    state = {GUID: {"gold": {"t": time, "gold": 5}, "mail": {"t": S, "more": 0}}}
    header = HEADER | {"prev": time if time < 10**10 else 10**10}
    part = only(pack(body([letter, shop, record(3)], s={str(S): header}, st=state)))
    assert [r.n for r in part.records] == [3] and part.skipped == {"value out of range": 2}
    assert part.sessions[S].get("prev") == (time if time < 10**10 else None)
    assert part.states == {GUID: {"mail": {"t": S, "more": 0}}}


def test_what_a_character_holds() -> None:
    goods = [[2589, "item:2589", 20]]
    state = {
        GUID: {
            "gold": {"t": S, "gold": 1_200_000},
            "bags": {"t": S, "rows": goods * 501},
            "mail": {"t": "late", "rows": goods},
            "auctions": {"t": S},
        },
        "Creature-1": {"gold": {"t": S, "gold": 1}},
    }
    part = only(pack(body([], st=state)))
    assert set(part.states) == {GUID} and set(part.states[GUID]) == {"gold", "bags"}
    assert len(part.states[GUID]["bags"]["rows"]) == 501
    more = {GUID: {"bags": {"t": S, "rows": goods * 3000}, "bank": {"t": S, "rows": goods * 3001}}}
    assert set(only(pack(body([], st=more))).states[GUID]) == {"bags"}


def test_limits_of_the_file(monkeypatch: pytest.MonkeyPatch) -> None:
    limits = (chunks.MAX_FILE, chunks.MAX_PARTS, chunks.MAX_TOTAL, chunks.MAX_RECORDS)
    assert limits == (8_000_000, 400, 60_000_000, 200_000)
    part = pack(body([record(1)]))
    with pytest.raises(UploadError, match="too large"):
        read(part + b" " * chunks.MAX_FILE)
    with pytest.raises(UploadError, match="more parts"):
        read(saved(*[part] * 401))
    monkeypatch.setattr(chunks, "MAX_RECORDS", 2)
    with pytest.raises(UploadError, match="more records"):
        read(saved(part, part, part))
    monkeypatch.setattr(chunks, "MAX_TOTAL", 500)
    with pytest.raises(UploadError, match="too large"):
        read(saved(part, part, part))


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
    assert lines[4] == "  2026-12-27 19:33:20  Testalda (Alliance, ?): 3 records, 1 missing"
    assert lines[5] == (
        "holds Testalda: gold at 2026-12-27 19:33:20: 5 copper; "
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
