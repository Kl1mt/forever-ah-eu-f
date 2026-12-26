"""Reading the addon's saved file (spec 13 section 1; the format is spec 12 section 9).

The file is Lua code, and no Lua is run: the parts in it are found by their mark. A part
is a string of its own, `FAHT1!` and Base64 of zlib-compressed JSON. Everything in it comes
from a user's upload, so nothing is trusted: unpacking stops at a limit, and every record is
checked by itself, so that a bad one costs only itself. Pure: bytes in, records out.
"""

from __future__ import annotations

import base64
import json
import re
import zlib
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import islice
from typing import Any

FORMAT = 1  # the newest format this server reads
MARK = re.compile(rb"FAHT1!([A-Za-z0-9+/]+={0,2})")

MAX_FILE = 8_000_000  # 300 parts of a gear trader are about 5 million bytes
MAX_PARTS = 400
MAX_PART = 2_000_000  # unpacked
MAX_TOTAL = 60_000_000  # all parts of a file, unpacked
MAX_RECORDS = 200_000  # every line of a visit to a merchant counts as one
MAX_SESSIONS = 10_000  # of one file, as the next one
MAX_CHARACTERS = 100  # with a state
MAX_STATE_SIZE = 5_000_000  # all states as text; the addon writes those of a file in one part
MAX_TEXT = 300
MAX_LINES = 500  # of a visit to a merchant
MAX_GOODS = 16  # in one letter: the mailbox has no more places
MAX_LIST = 30  # reagents, maps
MAX_STATE_LIST = 3_000  # goods of one character: bags, bank or letters
MAX_UNITS = 10_000_000
# Money and ids. The client takes no price above it and a purse holds no more; auction ids have
# nine digits. The sum of 60,000 is below 2^53, up to which a browser counts exactly.
MAX_NUMBER = 10**11
EARLIEST = int(datetime(2026, 11, 4, tzinfo=UTC).timestamp())  # launch
CLOCK_SLACK = 600  # seconds a client's clock may be ahead of ours

Check = Callable[[Any], bool]


class UploadError(ValueError):
    """The file as a whole cannot be read; the text is for the user."""


@dataclass(frozen=True, slots=True)
class Record:
    db: str  # id of the saved file
    session: int
    n: int  # running number in the session, from 1
    ts: int  # Unix seconds
    kind: str
    data: dict[str, Any]

    @property
    def id(self) -> str:
        return f"{self.db}-{self.session}-{self.n}"


@dataclass(slots=True)
class Part:
    db: str
    version: str  # of the addon that wrote the part
    sessions: dict[int, dict[str, Any]]  # headers by session number
    records: list[Record]
    states: dict[str, dict[str, Any]]  # what a character holds, by GUID
    skipped: Counter[str] = field(default_factory=Counter)  # reason -> records left out


# --- checks of single values -------------------------------------------------------------


def _number(low: int, high: int) -> Check:
    # `type` and not `isinstance`: true and false are ints in Python
    return lambda v: type(v) is int and low <= v <= high


def _text(v: Any) -> bool:
    """A text the database can hold: no NUL, no half of a surrogate pair."""
    if type(v) is not str or len(v) > MAX_TEXT or "\x00" in v:
        return False
    try:
        v.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _matches(pattern: re.Pattern[str]) -> Check:
    return lambda v: type(v) is str and pattern.fullmatch(v) is not None


def _days_left(v: Any) -> bool:
    return type(v) in (int, float) and 0 <= v <= 31


def _list(check: Check, limit: int) -> Check:
    return lambda v: type(v) is list and len(v) <= limit and all(check(x) for x in v)


def _row(*checks: Check) -> Check:
    """A fixed row, for example `[item, link, qty]`. An entry the game did not give is null."""

    def check(v: Any) -> bool:
        return (
            type(v) is list
            and len(v) == len(checks)
            and all(x is None or c(x) for x, c in zip(v, checks, strict=True))
        )

    return check


WHOLE = _number(0, MAX_NUMBER)
COUNT = _number(0, MAX_UNITS)
UNITS = _number(1, MAX_UNITS)
CHANGE = _number(-MAX_UNITS, MAX_UNITS)
RUNNING = _number(1, 1_000_000_000)
FLAG = _number(0, 1)
TIME = _number(EARLIEST, 4_102_444_800)  # until the year 2100: such a number is a date
SESSION = _number(1, 9_999_999_999)
GOODS = _row(WHOLE, _text, UNITS)
GUID = re.compile(r"Player-\d{1,10}-[0-9A-Fa-f]{1,16}")
FILE_ID = re.compile(r"[A-Za-z0-9]{8}")
OTHER = re.compile(r"\d{1,10}-\d{1,10}")  # session and number of another record of the file

_ITEM: dict[str, Check] = {"item": WHOLE, "link": _text, "name": _text}
_POST: dict[str, Check] = _ITEM | {
    "com": FLAG,
    "qty": UNITS,
    "unit": WHOLE,
    "bid": WHOLE,
    "dur": _number(1, 3),
    "dep": WHOLE,
}

# Fields of each kind (spec 12 section 4). A field that is not named here is dropped, so a
# newer addon may send more; a kind that is not named here is skipped and counted.
KINDS: dict[str, dict[str, Check]] = {
    "open": {
        "npc": WHOLE,
        "fac": _text,
        "maps": _list(WHOLE, MAX_LIST),
        "gold": WHOLE,
        "probe": _row(WHOLE, WHOLE, WHOLE),
    },
    "close": {},
    "buy": {"item": WHOLE, "qty": UNITS},
    "quote": {"unit": WHOLE, "total": WHOLE},
    "quote_no": {},
    "buy_yes": {"item": WHOLE, "qty": UNITS},
    "buy_ok": {},
    "buy_no": {},
    "bid": _ITEM | {"id": WHOLE, "amount": WHOLE, "buyout": WHOLE},
    "bid_ok": {"id": WHOLE},
    "post": _POST,
    "post_ask": {},
    "post_yes": _POST,
    "post_ok": _ITEM | {"id": WHOLE, "unit": WHOLE},
    "post_no": {},
    "refused": {"code": WHOLE},
    "cancel": {"id": WHOLE, "cost": WHOLE},
    "gone": {"id": WHOLE},
    "notice": {"what": WHOLE, "id": WHOLE},
    "own": _ITEM
    | {"id": WHOLE, "sold": FLAG, "qty": UNITS, "price": WHOLE, "bid": WHOLE, "left": WHOLE},
    "gold": {"gold": WHOLE},
    "letter": {
        "type": _text,
        "what": _text,
        "from": _text,
        "name": _text,
        "count": COUNT,
        "bid": WHOLE,
        "buyout": WHOLE,
        "dep": WHOLE,
        "cut": WHOLE,
        "gold": WHOLE,
        "seen": TIME,
        "left": _days_left,
        "att": _list(_row(WHOLE, _text, UNITS, _text), MAX_GOODS),
        "part": FLAG,
    },
    "taken": {"of": _matches(OTHER)},
    "shop": {
        "from": TIME,
        "after": WHOLE,
        "npc": WHOLE,
        "rows": _list(_row(WHOLE, _text, CHANGE, WHOLE, WHOLE, COUNT), MAX_LINES),
        "rise": WHOLE,
        "fall": WHOLE,
    },
    "recipe": {
        "spell": WHOLE,
        "ability": WHOLE,
        "item": WHOLE,
        "makes": UNITS,
        "need": _list(_row(WHOLE, UNITS), MAX_LIST),
    },
    "cast": {"spell": WHOLE},
    "made": {
        "item": WHOLE,
        "link": _text,
        "qty": UNITS,
        "op": WHOLE,
        "back": _list(_row(WHOLE, UNITS), MAX_LIST),
        "ench": FLAG,
        "extra": FLAG,
    },
    "end": {},
    "error": {"where": _text, "text": _text},
}

# Without these a record says nothing.
NEEDED: dict[str, tuple[str, ...]] = {
    "buy": ("item", "qty"),
    "quote": ("total",),
    "buy_yes": ("item", "qty"),
    "bid": ("id", "amount"),
    "bid_ok": ("id",),
    "post_ok": ("id",),
    "cancel": ("id",),
    "gone": ("id",),
    "notice": ("what",),
    "own": ("id", "sold", "qty"),
    "gold": ("gold",),
    "letter": ("seen", "left"),
    "taken": ("of",),
    "shop": ("from", "after", "rise", "fall", "rows"),
    "recipe": ("spell",),
    "cast": ("spell",),
    "made": ("item", "qty"),
}

HEADER: dict[str, Check] = {
    "guid": _matches(GUID),
    "name": _text,
    "faction": _text,
    "region": _text,
    "mode": WHOLE,
    "pvp": FLAG,
    "rp": FLAG,
    "hc": FLAG,
    "locale": _text,
    "build": _text,
    "addon": _text,
    "prev": SESSION,
    "prev_n": WHOLE,
}

STATE: dict[str, dict[str, Check]] = {
    "gold": {"t": TIME, "gold": WHOLE},
    "bags": {"t": TIME, "rows": _list(GOODS, MAX_STATE_LIST)},
    "bank": {"t": TIME, "rows": _list(GOODS, MAX_STATE_LIST)},
    "mail": {"t": TIME, "rows": _list(GOODS, MAX_STATE_LIST), "gold": WHOLE, "more": COUNT},
}


# --- reading -----------------------------------------------------------------------------


def _fields(raw: Mapping[str, Any], known: Mapping[str, Check]) -> dict[str, Any] | None:
    """The known fields of `raw`, or None when one of them breaks its limits."""
    out: dict[str, Any] = {}
    for name, check in known.items():
        value = raw.get(name)
        if value is None:
            continue
        if not check(value):
            return None
        out[name] = value
    return out


def _unpack(packed: bytes) -> tuple[dict[str, Any] | None, int]:
    """The JSON object of one part and its size, or None when the part is damaged."""
    unzip = zlib.decompressobj()
    size = 0
    try:
        data = unzip.decompress(base64.b64decode(packed, validate=True), MAX_PART)
        size = len(data)
        if not unzip.eof:  # cut off, or larger than any part the addon writes
            return None, size
        # a byte that is no UTF-8 becomes half a surrogate pair: its record is skipped
        # below, and the other records of the part stay
        out = json.loads(data.decode("utf-8", "surrogateescape"), parse_constant=_no_constant)
    except (ValueError, zlib.error, RecursionError):
        return None, size
    return (out if isinstance(out, dict) else None), size


def _no_constant(name: str) -> Any:
    raise ValueError(f"{name} is not JSON")


def _sessions(raw: Any) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    if not isinstance(raw, dict):
        return out
    for number, header in raw.items():
        if not (number.isascii() and number.isdigit() and len(number) <= 10):
            continue
        if not isinstance(header, dict):
            continue
        # a value we did not expect costs only itself here, never a whole evening
        fields = {k: header[k] for k, check in HEADER.items() if k in header and check(header[k])}
        if "prev" in fields and fields["prev"] >= int(number):
            # whoever follows `prev` from session to session must come to an end
            del fields["prev"]
            fields.pop("prev_n", None)
        if "guid" in fields:
            out[int(number)] = fields
    return out


def _states(raw: Any) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(raw, dict):
        return out
    for guid, state in raw.items():
        if not GUID.fullmatch(guid) or not isinstance(state, dict):
            continue
        parts = {}
        for name, known in STATE.items():
            value = state.get(name)
            fields = _fields(value, known) if isinstance(value, dict) else None
            if fields and "t" in fields:
                parts[name] = fields
        out[guid] = parts
    return out


def _record(
    raw: Any, db: str, sessions: Mapping[int, Any], latest: int, skipped: Counter[str]
) -> Record | None:
    if not isinstance(raw, dict):
        skipped["damaged"] += 1
        return None
    session, n, ts, kind = raw.get("s"), raw.get("n"), raw.get("t"), raw.get("k")
    if type(session) is not int or type(ts) is not int or type(n) is not int or not RUNNING(n):
        skipped["damaged"] += 1
    elif session not in sessions:
        skipped["no session"] += 1
    elif not isinstance(kind, str) or kind not in KINDS:
        skipped["unknown kind"] += 1
    elif not EARLIEST <= ts <= latest:
        skipped["time out of range"] += 1
    else:
        data = _fields(raw, KINDS[kind])
        if data is None:
            skipped["value out of range"] += 1
        elif any(name not in data for name in NEEDED.get(kind, ())):
            skipped["incomplete"] += 1
        else:
            return Record(db, session, n, ts, kind, data)
    return None


def _part(body: dict[str, Any], latest: int) -> Part | None:
    """The part in an unpacked object, None when the addon cannot have written it."""
    db, records, version = body.get("db"), body.get("r"), body.get("a")
    if type(body.get("f")) is not int or type(db) is not str or not FILE_ID.fullmatch(db):
        return None
    if not isinstance(records, list):
        return None
    skipped: Counter[str] = Counter()
    sessions = _sessions(body.get("s"))
    checked = (_record(r, db, sessions, latest, skipped) for r in records)
    return Part(
        db=db,
        version=version if isinstance(version, str) and _text(version) else "",
        sessions=sessions,
        records=[r for r in checked if r is not None],
        states=_states(body.get("st")),
        skipped=skipped,
    )


def _weight(part: Part) -> int:
    """How many records of `MAX_RECORDS` a part uses up, those that were skipped included."""
    lines = (len(r.data["rows"]) for r in part.records if r.kind == "shop")
    return len(part.records) + part.skipped.total() + sum(max(n - 1, 0) for n in lines)


def read_parts(raw: bytes, now: int) -> Iterator[Part | None]:
    """The parts of an upload one by one, None for a damaged one, so that a caller can store
    and drop each before the next is unpacked. `now` is the server's time in Unix seconds.
    Raises `UploadError` when there is nothing to read or the file is over a limit."""
    if len(raw) > MAX_FILE:
        raise UploadError("this file is too large to be the addon's saved file")
    marks = [m.span(1) for m in islice(MARK.finditer(raw), MAX_PARTS + 1)]
    if not marks:
        raise UploadError("no data of the addon found in this file")
    if len(marks) > MAX_PARTS:
        raise UploadError("this file holds more parts than the addon writes")
    size = records = states = 0
    sessions: set[tuple[str, int]] = set()
    characters: set[str] = set()
    for start, end in marks:
        body, unpacked = _unpack(raw[start:end])
        size += unpacked
        if size > MAX_TOTAL:
            raise UploadError("this file is too large to be the addon's saved file")
        form = body.get("f") if body else None
        if type(form) is int and form > FORMAT:
            raise UploadError("this file comes from a newer version of the addon")
        part = _part(body, now + CLOCK_SLACK) if body else None
        if part is not None:
            records += _weight(part)
            sessions.update((part.db, number) for number in part.sessions)
            characters.update(part.states)
            states += len(json.dumps(part.states))
        if records > MAX_RECORDS:
            raise UploadError("this file holds more notes than the addon keeps")
        if len(sessions) > MAX_SESSIONS:
            raise UploadError("this file holds notes from more logins than the addon keeps")
        if len(characters) > MAX_CHARACTERS or states > MAX_STATE_SIZE:
            raise UploadError("this file holds more characters than the addon keeps")
        yield part
        del body, part  # two parts are never in memory at once


def missing_numbers(
    sessions: Mapping[int, Mapping[str, Any]], numbers: Mapping[int, Iterable[int]]
) -> dict[int, int]:
    """Records of one saved file that were written and are not here: how many are missing
    in each session. `numbers` are the record numbers that are here, by session. A session's
    end is known only from the header of the one after it (`prev`, `prev_n`)."""
    here = {s: set(ns) for s, ns in numbers.items()}
    last = {s: max(ns, default=0) for s, ns in here.items()}
    for header in sessions.values():
        before = header.get("prev")
        if before:
            last[before] = max(last.get(before, 0), header.get("prev_n", 0))
    gaps = {s: n - len(here.get(s, ())) for s, n in last.items()}
    return {s: n for s, n in sorted(gaps.items()) if n > 0}
