"""P18: the in-game addon as a download (spec 12 section 11), and the import of what it recorded
(spec 13 sections 4 and 6).

The zip is made from the addon's folder at each request: no list of its files stands here,
and nothing in a request can name another path.

The import keeps nothing between two requests: each one makes the list again from the stored
records. With many records that takes seconds and a good part of the API's memory, so all users
together get one such request at a time (`Turn`).
"""

from __future__ import annotations

import io
import logging
import re
import threading
import time
import zipfile
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

import anyio
import psycopg
from fastapi import Depends, Request
from fastapi.responses import Response

from fah.addon import booking, inbox, model, plans, store
from fah.addon.chunks import GUID, UploadError, read_parts
from fah.addon.interpret import interpret
from fah.addon.model import AnswerError, LedgerChange, Opened
from fah.api.common import JSON, ApiError, RawBody, utc_now
from fah.api.ledger import _body, advice_for
from fah.api.market import _st
from fah.api.routes import get_conn, private, user_id
from fah.ledger.core import LedgerError
from fah.ledger.store import item_fields

log = logging.getLogger(__name__)

NAME = "ForeverAHTrader"  # the addon's folder in the game; its `.toc` has the same name
# The version becomes part of a file name, so nothing but these characters may be in it.
VERSION = re.compile(r"^## Version:[ \t]*([0-9A-Za-z.-]+)[ \t]*$", re.MULTILINE)


# -- the download ------------------------------------------------------------------------


def version(folder: Path) -> str:
    """The version in the addon's `.toc`, the one the game shows."""
    found = VERSION.search((folder / f"{NAME}.toc").read_text("utf-8"))
    if found is None:
        raise ValueError(f"{NAME}.toc names no version")
    return found[1]


def pack(folder: Path) -> bytes:
    """The addon's folder as a zip, hidden files left out. The order, time and rights of the
    files do not come from the disk, so the same files always give the same bytes."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for path in sorted(folder.rglob("*")):
            inside = path.relative_to(folder)
            if not path.is_file() or any(part.startswith(".") for part in inside.parts):
                continue
            entry = zipfile.ZipInfo(f"{NAME}/{inside.as_posix()}")  # dated 1980-01-01
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16  # zipfile's own default is 0600: for the owner only
            zf.writestr(entry, path.read_bytes())
    return out.getvalue()


@private.get("/addon/download")
def download(request: Request) -> Response:
    folder = _st(request).settings.addon_dir / NAME
    try:
        filename = f"{NAME}-{version(folder)}.zip"
        body = pack(folder)
    except (OSError, ValueError) as exc:
        # The server was installed without the addon. Its paths are for the log only.
        log.error("no addon to download in %s: %s", folder, exc)
        raise ApiError(404, "the addon is not on this server") from exc
    return Response(
        body,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# -- one import at a time (spec 13 section 1, "Memory") ----------------------------------

WAIT = 25  # seconds a request waits before it is told to come back
_working = threading.Lock()  # upload, inbox, book, undo, characters and delete: one at a time
_bodies = threading.BoundedSemaphore(2)  # uploads in memory, 8 MB each
_own: defaultdict[int, threading.Lock] = defaultdict(threading.Lock)  # one upload of each user
# Who waits for which of these, the oldest first: user and path -> their newest request.
_queues: defaultdict[object, dict[tuple[int, str], Request]] = defaultdict(dict)


@asynccontextmanager
async def _inside(
    gate: threading.Lock | threading.BoundedSemaphore, request: Request
) -> AsyncIterator[None]:
    """Waits for the gate without a thread, so that the other pages go on. Who came first goes
    first. A newer request of the same user for the same thing takes the place of the older one:
    a page that was loaded anew has given that one up, and nobody would read its answer."""
    queue, key = _queues[gate], (user_id(request), request.url.path)
    queue[key] = request  # a dict keeps its order, also when a value is replaced
    end = time.monotonic() + WAIT
    try:
        while next(iter(queue.values())) is not request or not gate.acquire(blocking=False):
            await anyio.sleep(0.05)
            if queue.get(key) is not request or time.monotonic() > end:
                message = "another import is running; try again in a moment"
                raise ApiError(503, message, headers={"Retry-After": "10"})
    finally:
        if queue.get(key) is request:
            del queue[key]
    try:
        yield
    finally:
        gate.release()


async def body_place(request: Request) -> AsyncIterator[None]:
    """One for each user, whose second file waits outside: two that never arrive would keep
    everybody else out."""
    async with _inside(_own[user_id(request)], request), _inside(_bodies, request):
        yield


async def turn(request: Request) -> AsyncIterator[None]:
    async with _inside(_working, request):
        yield


# "function": all three end before the answer is sent, so a client that reads it slowly keeps
# nobody waiting. A route names them in this order, `raw: RawBody` before its `Turn`.
BodyPlace = Annotated[None, Depends(body_place, scope="function")]
Turn = Annotated[None, Depends(turn, scope="function")]
Conn = Annotated[Any, Depends(get_conn, scope="function")]


# -- the import --------------------------------------------------------------------------

CHANGED = "the list has changed; load it again"


def _now() -> int:
    return int(utc_now().timestamp())


@private.post("/addon/upload")
def upload(request: Request, _place: BodyPlace, raw: RawBody, _turn: Turn, conn: Conn) -> Response:
    """Stores the addon's saved file, which is the body as it is (`AddonUpload`)."""
    now = _now()
    try:
        with conn.transaction():
            saved = store.save(conn, user_id(request), read_parts(raw, now), now)
    except UploadError as exc:
        raise ApiError(400, str(exc)) from exc
    return JSON(asdict(saved))


@private.get("/addon/inbox")
def get_inbox(request: Request, _turn: Turn, conn: Conn) -> Response:
    """What the user's records propose (`AddonInbox`)."""
    uid, now = user_id(request), _now()
    with conn.transaction():
        source = store.load(conn, uid, now)
    # The rules take their time without the ledger's lock: the user may be editing a trade.
    opened = booking.review(source, interpret(source))
    with conn.transaction():
        body = inbox.page(
            opened,
            plans=plans.fitting(conn, uid, opened),
            gaps=store.gaps(conn, uid, now),
            bookings=store.bookings(conn, uid, source.since),
            newest=store.newest(conn, uid),
            offered=_offered(request),
            items=item_fields(conn, sorted(inbox.skus(opened))),
        )
    return JSON(body)


def _offered(request: Request) -> str | None:
    """The version of the addon that this server hands out, None when it has none."""
    try:
        return version(_st(request).settings.addon_dir / NAME)
    except (OSError, ValueError):
        return None


@private.post("/addon/book")
def book(
    request: Request, raw: RawBody, _turn: Turn, conn: Conn, dry_run: bool = False
) -> Response:
    """Books the answers to the list as one change of the ledger (`AddonBooked`). With `dry_run`
    it writes nothing and says what that change would be (`AddonPreview`)."""
    body, uid = _body(raw), user_id(request)
    try:
        with conn.transaction():
            source = store.load(conn, uid, _now())
            opened = booking.review(source, interpret(source))
            # Before the answers are read: a browser may send a request a second time by itself,
            # and only this keeps the second one from booking again. A body without `rev` is no
            # request at all, which `_answers` says.
            if body.get("rev", opened.rev) != opened.rev:
                raise ApiError(409, CHANGED)
            answers = _answers(conn, uid, opened, body)
            if dry_run:
                return JSON(_preview(conn, opened, answers))
            change = booking.book(opened, answers)
            followed = {new.row.opp_id for new in change.rows if new.row.opp_id is not None}
            advice = advice_for(conn, uid, followed)
            number = store.apply(conn, uid, source, change, advice=advice)
            done = None if number is None else store.booking(conn, uid, number)
    except AnswerError as exc:
        return JSON({"error": str(exc), "key": exc.key}, status_code=400)
    except LedgerError as exc:
        return JSON(inbox.refusal(source, exc), status_code=400)
    if done is None:
        return JSON({"booking": None, "entries": 0})
    return JSON({"booking": done.number, "entries": done.entries})


def _answers(
    conn: psycopg.Connection, uid: int, opened: Opened, body: dict[str, Any]
) -> model.Request:
    """The answers of an `AddonBookRequest`. Whether they fit the entries only `booking` knows."""
    said = body.get("answers")
    follows = isinstance(said, dict) and any(
        isinstance(answer, dict) and "opp_id" in answer for answer in said.values()
    )
    fitting = plans.fitting(conn, uid, opened) if follows else {}
    try:
        given = inbox.read_request(body, fitting)
    except AnswerError:
        raise
    except ValueError as exc:
        raise ApiError(400, str(exc)) from exc
    # A question without choices takes any item, but it has to be one.
    chosen = {answer.sku: key for key, answer in given.answers.items() if answer.sku is not None}
    known = item_fields(conn, sorted(chosen))
    for sku, key in chosen.items():
        if sku not in known:
            raise AnswerError(key, "this item cannot be chosen")
    return given


def _preview(conn: psycopg.Connection, opened: Opened, answers: model.Request) -> dict[str, Any]:
    change: LedgerChange | LedgerError
    try:
        change = booking.book(opened, answers)
    except LedgerError as exc:
        change = exc
    return inbox.preview(opened, change, item_fields(conn, sorted(inbox.skus(opened, change))))


@private.post("/addon/undo")
def undo(request: Request, raw: RawBody, _turn: Turn, conn: Conn) -> Response:
    """Takes a booking back, or puts entries of "Not booked" back into the list (`AddonUndone`)."""
    asked, uid = _undo_request(_body(raw)), user_id(request)
    number = None
    try:
        with conn.transaction():
            source = store.load(conn, uid, _now())
            found = interpret(source)
            if isinstance(asked, list):
                change = booking.put_back(found, asked)
            else:
                number, at = asked
                _check_undo(store.booking(conn, uid, number), at, source.since)
                change = booking.undo(source, found, number)
            store.apply(conn, uid, source, change, number=number)
    except AnswerError as exc:
        raise ApiError(404, str(exc)) from exc
    except LedgerError as exc:
        return JSON(inbox.refusal(source, exc), status_code=400)
    return JSON({"opened": sum(decision is None for decision in change.decisions.values())})


def _undo_request(body: dict[str, Any]) -> list[str] | tuple[int, datetime]:
    """An `AddonUndoRequest`: keys of entries, or number and time of a booking."""
    if body.keys() == {"keys"}:
        keys = body["keys"]
        if isinstance(keys, list) and all(isinstance(key, str) for key in keys):
            return keys
    elif body.keys() == {"booking", "at"}:
        number, at = body["booking"], body["at"]
        if type(number) is int and 0 < number <= model.INT and isinstance(at, str):
            with suppress(ValueError):
                return number, datetime.fromisoformat(at)
    raise ApiError(400, 'body must be {"booking": number, "at": its time} or {"keys": [...]}')


def _check_undo(done: store.Booking | None, at: datetime, since: int) -> None:
    if done is None:
        raise ApiError(404, "no such booking")
    if done.at != at:  # numbers are used again after an undo
        raise ApiError(409, CHANGED)
    if done.first.timestamp() < since:
        raise ApiError(400, "this booking is too old to undo; delete its trades in the trade log")


@private.put("/addon/characters/{guid}")
def put_character(request: Request, guid: str, raw: RawBody, _turn: Turn, conn: Conn) -> Response:
    """Whether the list is made of this character's records too."""
    include = _body(raw).get("include")
    if not isinstance(include, bool):
        raise ApiError(400, "include must be true or false")
    with conn.transaction():
        # The pattern first: PostgreSQL takes no text with a NUL character, and a path may hold one.
        if not (GUID.fullmatch(guid) and store.set_include(conn, user_id(request), guid, include)):
            raise ApiError(404, "no such character")
    return JSON({"guid": guid, "include": include})


@private.delete("/addon/data")
def delete_data(request: Request, _turn: Turn, conn: Conn) -> Response:
    """Deletes the user's records and characters; the trades stay."""
    with conn.transaction():
        deleted = store.delete_data(conn, user_id(request))
    return JSON({"deleted": deleted})
