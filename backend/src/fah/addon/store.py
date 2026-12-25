"""Database side of the import (spec 13): stores an upload, loads what the rules need, writes a
booking. All SQL of the tables `addon_character`, `addon_record` and `addon_trade` is here, except
what `fah addon-check` reads for itself (`deposits`, `delay`). Every function wants an open
transaction.
"""

from __future__ import annotations

import sys
from collections import Counter
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import batched, chain, pairwise
from typing import Any, Literal, get_args

import psycopg
from psycopg.types.json import Jsonb

from fah.addon.chunks import MAX_STATE_SIZE, Part, UploadError
from fah.addon.market import Market, market
from fah.addon.model import (
    BLACKWATER,
    DAY,
    DECIDING,
    HOME,
    Catalogue,
    Character,
    Decision,
    LedgerChange,
    Link,
    Session,
    Source,
    Stored,
    read_link,
    stored,
)
from fah.ledger import core
from fah.ledger import store as ledger
from fah.strategy import generate

UPLOAD_DAYS = 80  # a session that began before is left out of an upload, ...
KEEP_DAYS = 90  # ... so what the maintenance has deleted cannot come back
# Of one user. The headers of sessions count for MAX_SESSIONS alone.
MAX_NEW = 30_000  # in one upload: each is shown once before it can lose its content
MAX_CONTENT = 60_000
MAX_CONTENT_SIZE = 10_000_000  # of that content as text; 60,000 records of a trader have 5 million
MAX_RECORDS = 1_000_000
MAX_SESSIONS = 20_000

NAMES_AT_ONCE = 2_000  # names of sale letters in one query
LONGEST_NAME = 20  # words; the name of no item comes near


@dataclass(frozen=True, slots=True)
class Uploaded:
    """A character of an upload and what became of it."""

    name: str
    faction: str
    result: Market | Literal["other_user"]


@dataclass(frozen=True, slots=True)
class Saved:
    """What an upload brought. The headers of sessions are not counted."""

    parts: int  # the damaged ones too
    damaged: int  # parts that could not be read
    new: int
    known: int
    changed: int  # known, and stored with other content: the first version stays
    too_old: int  # of sessions that began more than 80 days ago
    skipped: Mapping[str, int]  # left out by the reader: reason -> records
    left_over: int  # new, and too many for one upload
    versions: list[str]  # of the addon, the newest first
    characters: list[Uploaded]  # every one of the file


@dataclass(frozen=True, slots=True)
class Booking:
    number: int
    at: datetime
    entries: int  # what the user ticked, as far as the links tell it
    first: datetime  # time of its oldest trade


@dataclass(frozen=True, slots=True)
class Gap:
    """A period of which records are missing; Unix seconds."""

    start: int
    end: int
    records: int


def _lock(conn: psycopg.Connection, uid: int) -> None:
    """Two uploads and a booking of one user wait for each other."""
    conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", (ledger.LEDGER_LOCK, uid))


def _time(ts: int) -> datetime:
    return datetime.fromtimestamp(ts, UTC)


def _many(conn: psycopg.Connection, query: str, params: Sequence[Any]) -> Iterator[Any]:
    """The rows of a large answer, a few at a time: otherwise the driver keeps all of them beside
    what is made of them."""
    with conn.cursor() as cur:
        yield from cur.stream(query, params, size=1_000)


def _one(conn: psycopg.Connection, query: str, params: Sequence[Any] | Mapping[str, Any]) -> Any:
    """The only row of a query that always has one."""
    row = conn.execute(query, params).fetchone()
    assert row is not None
    return row


# --- an upload (1) -----------------------------------------------------------------------


@dataclass(slots=True)
class _File:
    """What the parts of an upload say beside their records."""

    parts: int = 0
    damaged: int = 0
    too_old: int = 0
    skipped: Counter[str] = field(default_factory=Counter)
    versions: dict[str, int] = field(default_factory=dict)  # -> the newest session it wrote
    # By file and session. A header stands in every part with records of its session.
    headers: dict[tuple[str, int], Mapping[str, Any]] = field(default_factory=dict)
    states: dict[str, dict[str, Any]] = field(default_factory=dict)  # by character


def save(conn: psycopg.Connection, uid: int, parts: Iterable[Part | None], now: int) -> Saved:
    """Stores an upload (section 1). `chunks.UploadError` when nothing of it can be stored."""
    _lock(conn, uid)
    conn.execute(
        "CREATE TEMP TABLE tmp_upload (id TEXT, guid TEXT, ts timestamptz, kind TEXT,"
        ' payload JSONB, session BIGINT, n INT, line INT, db TEXT COLLATE "C") ON COMMIT DROP'
    )
    file = _File()
    for part in parts:
        file.parts += 1
        if part is None:
            file.damaged += 1
        else:
            _receive(conn, file, part, now - UPLOAD_DAYS * DAY)
        del part  # or it would still be there while the next one is unpacked
    characters = _judge(conn, uid, file.headers)
    refused = [guid for guid, c in characters.items() if c.result not in ("accepted", "off")]
    conn.execute(
        "DELETE FROM tmp_upload u USING unnest(%s::text[]) AS refused (guid)"
        " WHERE u.guid = refused.guid AND u.kind <> 'session'",
        (refused,),
    )
    conn.execute(
        "UPDATE tmp_upload u SET payload = payload - 'name'"
        " FROM unnest(%s::text[]) AS refused (guid) WHERE u.guid = refused.guid",
        (refused,),
    )
    known, changed = _drop_known(conn, uid)
    left_over = _drop_left_over(conn)
    new = _insert(conn, uid)
    _make_room(conn, uid)
    _rename(conn, uid)
    _update_states(conn, uid, file.states)
    conn.execute("DROP TABLE tmp_upload")  # the caller's transaction may hold a second upload
    return Saved(
        parts=file.parts,
        damaged=file.damaged,
        new=new,
        known=known,
        changed=changed,
        too_old=file.too_old,
        skipped=dict(file.skipped),
        left_over=left_over,
        versions=sorted(file.versions, key=file.versions.__getitem__, reverse=True),
        characters=sorted(characters.values(), key=lambda c: (c.name, c.faction)),
    )


def _receive(conn: psycopg.Connection, file: _File, part: Part, first: int) -> None:
    """Puts the records of a part into the table `tmp_upload`, those of sessions that began before
    `first` aside, and the rest of it into `file`."""
    file.skipped += part.skipped
    if part.version:
        newest = max(part.sessions, default=0)
        file.versions[part.version] = max(newest, file.versions.get(part.version, 0))
    for guid, state in part.states.items():
        _take_newer(file.states.setdefault(guid, {}), state)
    known = {number for number in part.sessions if (part.db, number) in file.headers}
    for number in part.sessions.keys() - known:
        file.headers[part.db, number] = part.sessions[number]
    with conn.cursor() as cur, cur.copy("COPY tmp_upload FROM STDIN") as copy:
        for r in stored(part):
            if r.session < first:
                file.too_old += r.kind != "session"
            elif r.kind != "session" or r.session not in known:
                guid = file.headers[r.db, r.session]["guid"]
                copy.write_row((r.id, guid, _time(r.ts), r.kind, Jsonb(r.data), *r.place))


def _take_newer(state: dict[str, Any], news: Mapping[str, Any]) -> bool:
    """Replaces the parts of a character's state of which `news` has a newer look."""
    newer = {name: p for name, p in news.items() if name not in state or p["t"] > state[name]["t"]}
    state |= newer
    return bool(newer)


def _judge(
    conn: psycopg.Connection, uid: int, headers: Mapping[tuple[str, int], Mapping[str, Any]]
) -> dict[str, Uploaded]:
    """What becomes of each character of a file (section 2). Makes those that are new: the best
    verdict on one of its sessions counts, and no later upload switches it."""
    sessions: dict[str, list[Mapping[str, Any]]] = {}
    for _, header in sorted(headers.items(), key=lambda x: x[0][1]):
        sessions.setdefault(header["guid"], []).append(header)
    known = {
        guid: (owner, include)
        for guid, owner, include in conn.execute(
            "SELECT guid, user_id, include FROM addon_character WHERE guid = ANY(%s)",
            (list(sessions),),
        )
    }
    out = {}
    for guid, mine in sorted(sessions.items()):  # in one order, so that two users cannot deadlock
        told = {name: value for header in mine for name, value in header.items()}  # the newest
        name, faction = told.get("name", ""), told.get("faction", "")
        result: Market | Literal["other_user"]
        if guid in known:
            owner, include = known[guid]
            result = "other_user" if owner != uid else "accepted" if include else "off"
        else:
            result = min((market(h) for h in mine), key=get_args(Market).index)
            if result in ("accepted", "off"):
                if name and faction in HOME:
                    made = conn.execute(
                        "INSERT INTO addon_character (guid, user_id, name, faction, house_id,"
                        " include) VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                        (guid, uid, name, faction, HOME[faction], result == "accepted"),
                    )
                    if made.rowcount == 0:  # an upload of another user made it just now
                        result = "other_user"
                else:  # its records are kept until a session tells who it is
                    result = "off"
        out[guid] = Uploaded(name, faction, result)
    return out


def _drop_known(conn: psycopg.Connection, uid: int) -> tuple[int, int]:
    """Takes out of `tmp_upload` what is stored already, and all but the first of records that the
    file holds more than once. Returns how many those were, and how many had other content."""
    stored_before = _one(
        conn,
        "WITH known AS (DELETE FROM tmp_upload u USING addon_record r"
        " WHERE r.user_id = %s AND r.record_id = u.id"
        " RETURNING u.kind, u.payload <> r.payload AS differs)"
        " SELECT count(*), count(*) FILTER (WHERE differs) FROM known WHERE kind <> 'session'",
        (uid,),
    )
    twice = _one(
        conn,
        # COPY appends, so the smallest `ctid` is the first. The others are compared with this one
        # only: a file may hold one record 200,000 times.
        "WITH twice AS (DELETE FROM tmp_upload u USING tmp_upload first,"
        " (SELECT id, min(ctid) AS place FROM tmp_upload GROUP BY id HAVING count(*) > 1) again"
        " WHERE u.id = again.id AND u.ctid > again.place AND first.ctid = again.place"
        " RETURNING u.payload <> first.payload AS differs)"
        " SELECT count(*), count(*) FILTER (WHERE differs) FROM twice",
        (),
    )
    return stored_before[0] + twice[0], stored_before[1] + twice[1]


def _drop_left_over(conn: psycopg.Connection) -> int:
    """Takes out of `tmp_upload` what comes after the oldest MAX_NEW records, headers too."""
    row = _one(
        conn,
        "WITH last AS (SELECT session, n, line, db FROM tmp_upload WHERE kind <> 'session'"
        " ORDER BY session, n, line, db OFFSET %s LIMIT 1),"
        " later AS (DELETE FROM tmp_upload u USING last"
        " WHERE (u.session, u.n, u.line, u.db) > (last.session, last.n, last.line, last.db)"
        " RETURNING u.kind)"
        " SELECT count(*) FROM later WHERE kind <> 'session'",
        (MAX_NEW - 1,),
    )
    return int(row[0])


def _insert(conn: psycopg.Connection, uid: int) -> int:
    """Stores what is left of `tmp_upload`. A record that a trade rests on comes back as booked: the
    user has deleted the addon's data since."""
    row = _one(
        conn,
        "WITH new AS (INSERT INTO addon_record"
        " (user_id, record_id, guid, ts, kind, payload, decision)"
        " SELECT %(uid)s, u.id, u.guid, u.ts, u.kind, u.payload,"
        " CASE WHEN u.kind = ANY(%(deciding)s) AND EXISTS (SELECT FROM addon_trade a"
        " WHERE a.user_id = %(uid)s AND a.record_id = u.id) THEN 'booked' END"
        " FROM tmp_upload u RETURNING kind)"
        " SELECT count(*) FROM new WHERE kind <> 'session'",
        {"uid": uid, "deciding": list(DECIDING)},
    )
    return int(row[0])


def _too_many() -> UploadError:
    return UploadError(
        "the server holds too many notes of yours; delete the addon's data under"
        ' "Characters", then upload the file again'
    )


def _make_room(conn: psycopg.Connection, uid: int) -> None:
    """The limits of a user (section 1, "Memory")."""
    sessions, records, content, size = _one(
        conn,
        "SELECT count(*) FILTER (WHERE kind = 'session'),"
        " count(*) FILTER (WHERE kind <> 'session'),"
        " count(*) FILTER (WHERE kind <> 'session' AND payload IS NOT NULL),"
        " coalesce(sum(octet_length(payload::text)) FILTER (WHERE kind <> 'session'), 0)"
        " FROM addon_record WHERE user_id = %s",
        (uid,),
    )
    if sessions > MAX_SESSIONS or records > MAX_RECORDS:
        raise _too_many()
    if content > MAX_CONTENT or size > MAX_CONTENT_SIZE:
        conn.execute(
            "WITH full_ones AS (SELECT split_part(record_id, '-', 1) AS db,"
            " split_part(record_id, '-', 2)::bigint AS session, count(*) AS n,"
            " sum(octet_length(payload::text)) AS size FROM addon_record"
            " WHERE user_id = %(uid)s AND kind <> 'session' AND payload IS NOT NULL GROUP BY 1, 2),"
            " added_up AS (SELECT db, session, sum(n) OVER newer AS n, sum(size) OVER newer AS size"
            " FROM full_ones WINDOW newer AS (ORDER BY session DESC, db DESC))"
            " UPDATE addon_record r SET payload = NULL FROM added_up a"
            " WHERE (a.n > %(most)s OR a.size > %(size)s)"
            " AND r.user_id = %(uid)s AND r.kind <> 'session'"
            " AND split_part(r.record_id, '-', 1) = a.db"
            " AND split_part(r.record_id, '-', 2)::bigint = a.session",
            {"uid": uid, "most": MAX_CONTENT, "size": MAX_CONTENT_SIZE},
        )


def _rename(conn: psycopg.Connection, uid: int) -> None:
    """Gives characters the name of their newest session, whichever upload brought it."""
    conn.execute(
        "UPDATE addon_character c SET name = s.name"
        " FROM (SELECT DISTINCT ON (guid) guid, payload->>'name' AS name FROM addon_record"
        " WHERE user_id = %(uid)s AND kind = 'session' AND payload ? 'name'"
        " ORDER BY guid, ts DESC) s"
        " WHERE c.guid = s.guid AND c.user_id = %(uid)s AND c.name <> s.name",
        {"uid": uid},
    )


def _update_states(
    conn: psycopg.Connection, uid: int, states: Mapping[str, Mapping[str, Any]]
) -> None:
    """What the user's characters hold, part by part where the upload has a newer look."""
    rows = conn.execute(
        "SELECT guid, state FROM addon_character WHERE user_id = %s AND guid = ANY(%s)",
        (uid, list(states)),
    ).fetchall()
    for guid, before in rows:
        state = before or {}
        if _take_newer(state, states[guid]):
            conn.execute(
                "UPDATE addon_character SET state = %s, state_ts = %s WHERE guid = %s",
                (Jsonb(state), _time(max(part["t"] for part in state.values())), guid),
            )
    (size,) = _one(
        conn,
        "SELECT coalesce(sum(octet_length(state::text)), 0) FROM addon_character"
        " WHERE user_id = %s",
        (uid,),
    )
    if size > MAX_STATE_SIZE:
        raise _too_many()


# --- what the rules need -----------------------------------------------------------------


def load(conn: psycopg.Connection, uid: int, now: int) -> Source:
    """Everything the rules know about a user. Takes the ledger's lock, so that trades and links
    agree until the transaction ends."""
    _lock(conn, uid)
    characters = {
        guid: Character(guid, name, faction, home, include, state or {})
        for guid, name, faction, home, include, state in conn.execute(
            "SELECT guid, name, faction, house_id, include, state FROM addon_character"
            " WHERE user_id = %s ORDER BY name, guid",
            (uid,),
        )
    }
    records = _records(conn, uid)
    since = _complete_since(conn, uid, now)
    trades = {t.trade_id: t for t in ledger.load_trades(conn, uid)}
    wallet = _one(conn, "SELECT max(ts) FROM wallet_log WHERE user_id = %s", (uid,))[0]
    settings = generate.load_settings(conn, uid)
    return Source(
        now=now,
        since=since,
        home_house=settings.home_house,
        asks_house=settings.trade_blackwater or settings.home_house == BLACKWATER,
        wallet_ts=int(wallet.timestamp()) if wallet else 0,
        characters=characters,
        sessions=_sessions(conn, uid),
        records=records,
        decisions=_decisions(conn, uid),
        links=_links(conn, uid, since),
        trades=trades,
        catalogue=_catalogue(conn, records, characters, trades.values()),
    )


def _sessions(conn: psycopg.Connection, uid: int) -> dict[tuple[str, int], Session]:
    out = {}
    for record_id, header in _many(
        conn,
        "SELECT record_id, payload FROM addon_record WHERE user_id = %s AND kind = 'session'",
        (uid,),
    ):
        db, number, _ = record_id.split("-")
        out[db, int(number)] = Session.of(db, int(number), header)
    return out


def _records(conn: psycopg.Connection, uid: int) -> dict[str, list[Stored]]:
    """The records with content of the included characters, in the order of `place`. No rule here
    reads `gold`, and there are many."""
    out: dict[str, list[Stored]] = {}
    for record_id, guid, ts, kind, payload in _many(
        conn,
        "SELECT record_id, guid, extract(epoch FROM ts)::bigint, kind, payload"
        " FROM addon_record JOIN addon_character USING (user_id, guid)"
        " WHERE user_id = %s AND include AND payload IS NOT NULL"
        " AND kind NOT IN ('session', 'gold')",
        (uid,),
    ):
        db, session, n, *line = record_id.split("-")
        # the same 50 names in every record
        data = {sys.intern(name): value for name, value in payload.items()}
        r = Stored(record_id, db, int(session), int(n), int(line[0]) if line else 0, ts, kind, data)
        out.setdefault(guid, []).append(r)
    for mine in out.values():
        mine.sort(key=lambda r: r.place)
    return out


def _complete_since(conn: psycopg.Connection, uid: int, now: int) -> int:
    """From this time on every record is here with its content, as far as it was uploaded."""
    dropped = _one(
        conn,
        # A filter: with a WHERE Postgres looks for the newest one from the end of the index on
        # `ts`, and most users have none, so it goes through the records of everybody.
        "SELECT extract(epoch FROM max(ts) FILTER (WHERE payload IS NULL))::bigint"
        " FROM addon_record WHERE user_id = %s",
        (uid,),
    )[0]
    return max(now - UPLOAD_DAYS * DAY, (dropped or 0) + 1)


def _decisions(conn: psycopg.Connection, uid: int) -> dict[str, Decision]:
    """Of the records with content. Nothing can be proposed of the others, and there are many."""
    rows = _many(
        conn,
        "SELECT record_id, decision FROM addon_record"
        " WHERE user_id = %s AND decision IS NOT NULL AND payload IS NOT NULL",
        (uid,),
    )
    once: dict[str, Decision] = {}  # as in `_links`
    return {record: once.setdefault(decision, decision) for record, decision in rows}


def _links(conn: psycopg.Connection, uid: int, since: int) -> list[Link]:
    """The links of the records with content, and of the trades that `Source.by_hand` looks at.
    The others would be those of years."""
    rows = _many(
        conn,
        "SELECT a.trade_id, a.record_id, r.guid, r.kind, a.booking, a.booked_at, a.before"
        " FROM addon_trade a JOIN trade t USING (trade_id)"
        " LEFT JOIN addon_record r ON r.user_id = a.user_id AND r.record_id = a.record_id"
        " WHERE a.user_id = %s AND (r.payload IS NOT NULL OR t.ts >= %s)"
        " ORDER BY a.trade_id, a.record_id",
        (uid, _time(since - 2 * DAY)),
    )
    # Characters, kinds, bookings and their times are few, but in every link they come as new
    # objects.
    held: dict[Any, Any] = {}
    once = held.setdefault
    return [
        Link(trade, record, once(guid, guid), once(kind, kind), once(n, n), once(at, at), before)
        for trade, record, guid, kind, n, at, before in rows
    ]


def _catalogue(
    conn: psycopg.Connection,
    records: Mapping[str, Sequence[Stored]],
    characters: Mapping[str, Character],
    trades: Iterable[core.Trade],
) -> Catalogue:
    """What the tool knows about the items that records, states and trades name."""
    told = (r.data for mine in records.values() for r in mine)
    seen = (part for who in characters.values() for part in who.state.values())
    items: set[int] = set()
    for item, link in chain.from_iterable(map(_goods, chain(told, seen))):
        read = read_link(link) if link else None
        items.update(i for i in (item, read and read[0]) if i)
    names, begins = _names(
        conn,
        {
            r.data["name"].lower()
            for mine in records.values()
            for r in mine
            if r.data.get("type") == "seller" and r.data.get("name")
        },
    )
    held = {t.sku_id for t in trades}
    held |= {sku for found in (names, begins) for skus in found.values() for sku in skus}
    skus = conn.execute(
        "SELECT sku_id, item_id, bonus_key FROM sku WHERE item_id = ANY(%s) OR sku_id = ANY(%s)",
        (list(items), list(held)),
    ).fetchall()
    about = conn.execute(
        "SELECT i.item_id, i.is_commodity, v.price, i.vendor_sell"
        " FROM item i LEFT JOIN vendor_item v USING (item_id) WHERE i.item_id = ANY(%s)",
        (list(items | {item for _, item, _ in skus}),),
    ).fetchall()
    return Catalogue(
        skus={(item, bonus_key): sku for sku, item, bonus_key in skus},
        items={sku: item for sku, item, _ in skus},
        commodities=frozenset(item for item, commodity, _, _ in about if commodity),
        names=names,
        begins=begins,
        vendor_prices={item: price for item, _, price, _ in about if price is not None},
        vendor_sell={item: sell for item, _, _, sell in about if sell is not None},
    )


def _goods(data: Mapping[str, Any]) -> Iterator[tuple[int | None, str | None]]:
    """Item and link of everything that a record or a part of a state names."""
    yield data.get("item"), data.get("link")
    line = [data["row"]] if "row" in data else []
    for row in (*data.get("att", ()), *data.get("rows", ()), *line):
        yield row[0], row[1]
    for row in (*data.get("need", ()), *data.get("back", ())):
        yield row[0], None


def _names(
    conn: psycopg.Connection, called: Collection[str]
) -> tuple[dict[str, set[int]], dict[str, set[int]]]:
    """`Catalogue.names` and `begins` for the names in letters. The suffix of a sku is known in
    English only, so other languages often find no more than the item."""
    names: dict[str, set[int]] = {}
    begins: dict[str, set[int]] = {}
    for some in batched(sorted(called), NAMES_AT_ONCE, strict=False):
        starts = {name: _beginnings(name) for name in some}
        full: dict[str, set[int]] = {}  # name of a sku
        plain: dict[str, set[int]] = {}  # name of an item
        for text, sku, suffix in conn.execute(
            "SELECT n.text, s.sku_id, s.suffix_name FROM item i JOIN sku s USING (item_id)"
            " CROSS JOIN LATERAL (SELECT lower(i.name) AS text"
            " UNION SELECT lower(x.value) FROM jsonb_each_text(i.name_i18n) x) n"
            " WHERE n.text = ANY(%s)",
            (sorted({text for texts in starts.values() for text in texts}),),
            prepare=False,  # a prepared plan would go through all texts for every name
        ):
            full.setdefault(f"{text} {suffix.lower()}" if suffix else text, set()).add(sku)
            plain.setdefault(text, set()).add(sku)
        for name, texts in starts.items():
            if name in full:
                names[name] = full[name]
            elif found := next((text for text in texts if text in plain), None):
                begins[name] = plain[found]
    return names, begins


def _beginnings(name: str) -> list[str]:
    """The name and what is left of it without its last word, its last two and so on."""
    words = name.split(" ")[:LONGEST_NAME]
    return [" ".join(words[:n]) for n in range(len(words), 0, -1)]


# --- a booking (4) -----------------------------------------------------------------------


def apply(
    conn: psycopg.Connection,
    uid: int,
    source: Source,
    change: LedgerChange,
    *,
    number: int | None = None,
    advice: Mapping[int, dict[str, Any]] | None = None,
) -> int | None:
    """Writes a booking, or with its number an undo, and returns the number; None when it linked
    no trade. `source` is the one the change was made of, `advice` the prediction of each plan
    (`opp_id`) that a row follows. `core.LedgerError` when the ledger refuses."""
    if number is None:
        number = _one(
            conn,
            "SELECT coalesce(max(booking), 0) + 1 FROM addon_trade WHERE user_id = %s",
            (uid,),
        )[0]
    batches: dict[str, int] = {}
    add = []
    for new in change.rows:
        craft = new.row.craft
        if craft is not None and craft not in batches:
            batches[craft] = ledger.next_batch(conn)
        trade = new.row.trade(0, None if craft is None else batches[craft])
        followed = None if trade.opp_id is None or advice is None else advice.get(trade.opp_id)
        add.append(ledger.NewTrade(trade, followed))
    try:
        ids = ledger.change(
            conn,
            uid,
            add=add,
            update=change.update,
            delete=change.delete,
            trades=source.trades.values(),
        )
        if change.wallet is not None:
            copper, ts = change.wallet
            ledger.set_wallet(conn, uid, copper, _time(ts))
    except psycopg.errors.NumericValueOutOfRange:  # each number is checked, their sum is not
        raise core.LedgerError(
            None, "an entry has more units or more gold than the ledger can hold"
        ) from None
    ties = [(i, tie) for i, new in zip(ids, change.rows, strict=True) for tie in new.ties]
    ties += change.ties
    gone = list(change.untie)
    conn.execute(
        "DELETE FROM addon_trade a"
        " USING unnest(%s::bigint[], %s::text[]) AS gone (trade_id, record_id)"
        " WHERE a.user_id = %s AND a.trade_id = gone.trade_id AND a.record_id = gone.record_id",
        ([trade_id for trade_id, _ in gone], [record_id for _, record_id in gone], uid),
    )
    now = _time(source.now)
    columns = "trade_id, user_id, record_id, booking, booked_at, before"
    with conn.cursor() as cur, cur.copy(f"COPY addon_trade ({columns}) FROM STDIN") as copy:
        for trade_id, tie in ties:
            before = None if tie.before is None else Jsonb(tie.before)
            when = (tie.booking or number, tie.booked_at or now)
            copy.write_row((trade_id, uid, tie.record_id, *when, before))
    conn.execute(
        "UPDATE addon_record r SET decision = d.decision"
        " FROM unnest(%s::text[], %s::text[]) AS d (record_id, decision)"
        " WHERE r.user_id = %s AND r.record_id = d.record_id",
        (list(change.decisions), list(change.decisions.values()), uid),
    )
    return number if any(tie.booking is None for _, tie in ties) else None


# An entry is the first record of a trade in its booking; a `deposit_lost` joins several letters,
# so there each record is one. Guesses, moves, units that were added (an `adjust` above 0; one
# below is a trade that the user has turned into "used by me") and goods bought at a merchant (a
# `buy` that rests on a line of a visit) are none. A number that has only such trades is no
# booking: they belong to trades logged by hand.
_BOOKINGS = """
SELECT booking, max(booked_at), count(DISTINCT entry), min(ts)
FROM (SELECT a.booking, a.booked_at, t.ts,
             CASE WHEN t.source = 'addon-fill' OR t.side = 'move'
                    OR (t.side = 'adjust' AND t.qty > 0)
                    OR (t.side = 'buy' AND a.record_id LIKE '%%-%%-%%-%%') THEN NULL
                  WHEN t.side = 'deposit_lost' THEN a.record_id
                  ELSE min(a.record_id) OVER (PARTITION BY a.trade_id, a.booking) END AS entry
      FROM addon_trade a JOIN trade t USING (trade_id)
      WHERE a.user_id = %(uid)s AND (%(number)s::bigint IS NULL OR a.booking = %(number)s)) x
GROUP BY booking
HAVING count(entry) > 0 AND (%(since)s::timestamptz IS NULL OR min(ts) >= %(since)s)
ORDER BY booking DESC
LIMIT 10
"""


def bookings(conn: psycopg.Connection, uid: int, since: int) -> list[Booking]:
    """The newest 10 whose trades all lie at or after `since`: they can be undone."""
    rows = conn.execute(_BOOKINGS, {"uid": uid, "number": None, "since": _time(since)})
    return [Booking(*row) for row in rows]


def booking(conn: psycopg.Connection, uid: int, number: int) -> Booking | None:
    """One booking, however old."""
    row = conn.execute(_BOOKINGS, {"uid": uid, "number": number, "since": None}).fetchone()
    return Booking(*row) if row else None


# --- the page and the user's data --------------------------------------------------------


def newest(conn: psycopg.Connection, uid: int) -> datetime | None:
    """The time of the user's newest record. Of a character that was refused only headers are
    here, and those are no news."""
    row = conn.execute(
        "SELECT ts FROM addon_character JOIN addon_record USING (user_id, guid)"
        " WHERE user_id = %s AND kind <> 'session' ORDER BY ts DESC LIMIT 1",
        (uid,),
    ).fetchone()
    return row[0] if row else None


def gaps(conn: psycopg.Connection, uid: int, now: int) -> list[Gap]:
    """The periods of which records are missing (section 1, "Records missing"): numbers of a
    session that are not here, up to the last one we know of. What was left out on purpose, old
    sessions and characters that are not the user's, is not missing."""
    here: dict[tuple[str, int], tuple[int, int]] = {}  # by file and session: records, the newest
    last: Counter[tuple[str, int]] = Counter()  # its last number; also of one that is not here
    strangers = set()
    for db, number, ours, records, highest, newest, prev, prev_n in conn.execute(
        "SELECT split_part(r.record_id, '-', 1), split_part(r.record_id, '-', 2)::bigint,"
        " bool_or(c.guid IS NOT NULL),"
        # of a visit to a merchant the first line is here when any is
        " count(*) FILTER (WHERE kind <> 'session'"
        " AND split_part(r.record_id, '-', 4) IN ('', '1')),"
        " max(split_part(r.record_id, '-', 3)::int), extract(epoch FROM max(ts))::bigint,"
        " max((payload->>'prev')::bigint) FILTER (WHERE kind = 'session'),"
        " max((payload->>'prev_n')::bigint) FILTER (WHERE kind = 'session')"
        " FROM addon_record r LEFT JOIN addon_character c USING (user_id, guid)"
        " WHERE r.user_id = %s GROUP BY 1, 2",
        (uid,),
    ):
        here[db, number] = records, newest
        last[db, number] = max(last[db, number], highest)
        if prev is not None:
            last[db, prev] = max(last[db, prev], prev_n or 0)
        if not ours:
            strangers.add((db, number))
    found = []
    for (db, start), (other, begin) in pairwise([*sorted(last), ("", 0)]):
        records, newest = here.get((db, start), (0, 0))
        missing = last[db, start] - records
        if missing > 0 and start >= now - UPLOAD_DAYS * DAY and (db, start) not in strangers:
            found.append(Gap(start, begin if other == db else newest, missing))
    out: list[Gap] = []
    for gap in sorted(found, key=lambda g: g.start):
        if out and gap.start - out[-1].end < DAY:
            before = out.pop()
            records = before.records + gap.records
            out.append(Gap(before.start, max(before.end, gap.end), records))
        else:
            out.append(gap)
    return out


def set_include(conn: psycopg.Connection, uid: int, guid: str, include: bool) -> bool:
    """Switches a character on or off. False: the user has no such character."""
    done = conn.execute(
        "UPDATE addon_character SET include = %s WHERE user_id = %s AND guid = %s",
        (include, uid, guid),
    )
    return done.rowcount == 1


def delete_data(conn: psycopg.Connection, uid: int) -> int:
    """Deletes all records and characters of a user and returns how many records those were. The
    trades and their links stay."""
    _lock(conn, uid)
    conn.execute("DELETE FROM addon_character WHERE user_id = %s", (uid,))
    row = _one(
        conn,
        "WITH gone AS (DELETE FROM addon_record WHERE user_id = %s RETURNING kind)"
        " SELECT count(*) FROM gone WHERE kind <> 'session'",
        (uid,),
    )
    return int(row[0])


def forget_old(conn: psycopg.Connection, now: datetime) -> int:
    """Deletes the sessions of all users that began more than 90 days ago (section 9). A session
    goes as a whole, so that no record loses its header."""
    first = now - timedelta(days=KEEP_DAYS)
    done = conn.execute(
        "DELETE FROM addon_record r USING app_user u WHERE r.user_id = u.user_id"
        " AND r.ts < %s"  # the index; the game restarts every week
        " AND split_part(r.record_id, '-', 2)::bigint < %s",
        (first + timedelta(days=8), first.timestamp()),
    )
    return done.rowcount
