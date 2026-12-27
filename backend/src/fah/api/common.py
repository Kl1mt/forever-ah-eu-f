"""Shared API pieces: JSON encoding, the error format, pagination and sort (spec 09 s1).

Money is integer copper and stays an int in JSON. Times are ISO 8601 UTC with a `Z`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Any

import orjson
from fastapi import Depends, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect

MAX_LIMIT = 200
DEFAULT_LIMIT = 50
MAX_OFFSET = 10_000_000  # no list is that long; PostgreSQL takes a bigint at most (P15 h2-4)
NUL_REFUSED = "a text must not contain a NUL character"
UNICODE_REFUSED = "a text is not valid Unicode"


def to_json(content: Any) -> bytes:
    """orjson with UTC `Z` times. Naive datetimes are taken as UTC (the database returns
    timestamptz as aware values, so this only guards hand-built ones).

    Indented on purpose (P13): orjson 3.13.0, the newest release, can overflow its
    buffer when its default compact format writes a list holding user-controlled
    strings (PYSEC-2026-4404, -4406, no fixed version yet); the advisories name only
    the compact format. Caddy compresses the whitespace away."""
    return orjson.dumps(
        content,
        option=orjson.OPT_UTC_Z
        | orjson.OPT_NAIVE_UTC
        | orjson.OPT_NON_STR_KEYS
        | orjson.OPT_INDENT_2,
    )


def _no_constant(name: str) -> Any:
    raise ValueError(f"{name} is not JSON")


def _refuse_bad_text(body: Any) -> None:
    """Answer 400 when a string of a parsed body, a key included, holds a NUL character
    or a surrogate without its pair: PostgreSQL cannot store the first and the database
    driver cannot send the second, so each was a 500 wherever a text is stored or
    searched. Walked with a list, not by recursion: the body may be nested deeply."""
    todo = [body]
    while todo:
        value = todo.pop()
        if isinstance(value, str):
            if "\x00" in value:
                raise ApiError(400, NUL_REFUSED)
            try:
                value.encode("utf-8")
            except UnicodeEncodeError:
                raise ApiError(400, UNICODE_REFUSED) from None
        elif isinstance(value, dict):
            todo.extend(value)
            todo.extend(value.values())
        elif isinstance(value, list):
            todo.extend(value)


def parse_json(raw: bytes | str) -> Any:
    """A request body, parsed by the standard library rather than orjson: orjson 3.13.0
    caches object keys by a 64-bit hash without comparing them (PYSEC-2026-4403), so a
    crafted key could rename a field of this or a later request. Rejects NaN and
    Infinity like orjson did. Raises `ValueError` for what is not JSON, thousands of
    nested brackets included (P15 h2-6); the callers answer 400. A text that no table
    can hold is refused here for every endpoint (`_refuse_bad_text`, P15 h2-3, h2-6)."""
    try:
        body = json.loads(raw, parse_constant=_no_constant)
    except RecursionError as exc:
        raise ValueError("nested too deep") from exc
    _refuse_bad_text(body)
    return body


def query_refusal(request: Request) -> Response | None:
    """The answer to a query string that no endpoint may see, or None (called for every
    API request by the app's first middleware; P15 h2-3, h2-4). A NUL character in a
    parameter is a 400: PostgreSQL text cannot hold one, and each search text was a 500.
    An `offset` over `MAX_OFFSET` is a 422, also on the endpoints that declare `offset`
    themselves (`page_params` says the same through FastAPI)."""
    raw: bytes = request.scope.get("query_string", b"")
    if b"%00" in raw or b"\x00" in raw:
        return error_response(400, NUL_REFUSED)
    if b"offset=" in raw:
        for value in request.query_params.getlist("offset"):
            if value.isascii() and value.isdigit():
                digits = value.lstrip("0") or "0"
                if len(digits) > len(str(MAX_OFFSET)) or int(digits) > MAX_OFFSET:
                    return error_response(422, f"offset: at most {MAX_OFFSET}")
    return None


async def read_body(request: Request) -> bytes:
    """The request body, as a dependency (`raw: RawBody`). Beside `own_place` of `fah.api.places`
    and `turn` and `body_place` of `fah.api.addon`, which wait without a thread, it is the only
    one among the routes and their dependencies that runs on the event loop: every handler is a
    plain `def`, which FastAPI runs in a worker thread, so waiting for a pooled connection,
    argon2 and SQL never block the event loop (P15 h1-2). Name it before `Conn` in a handler: the
    body is then read before a connection is taken, and a slow upload holds none."""
    return await request.body()


RawBody = Annotated[bytes, Depends(read_body)]


class JSON(Response):
    """Routes return `JSON(data)` themselves: FastAPI's own encoder would write times
    as `+00:00` strings before this class saw them."""

    media_type = "application/json"

    def render(self, content: Any) -> bytes:
        return to_json(content)


class ApiError(HTTPException):
    """Raise anywhere in a route to answer `{"error": message}` with `status`."""

    def __init__(self, status: int, message: str, headers: dict[str, str] | None = None) -> None:
        super().__init__(status_code=status, detail=message, headers=headers)


def error_response(status: int, message: str, headers: dict[str, str] | None = None) -> Response:
    return JSON({"error": message}, status_code=status, headers=headers)


async def _http_error(_: Request, exc: Exception) -> Response:
    assert isinstance(exc, StarletteHTTPException)
    detail = exc.detail if isinstance(exc.detail, str) else "request failed"
    return error_response(exc.status_code, detail, getattr(exc, "headers", None))


async def _validation_error(_: Request, exc: Exception) -> Response:
    assert isinstance(exc, RequestValidationError)
    parts = []
    for err in exc.errors():
        loc = ".".join(str(x) for x in err.get("loc", ()) if x not in ("body", "query"))
        parts.append(f"{loc}: {err.get('msg', 'invalid')}" if loc else str(err.get("msg")))
    return error_response(422, "; ".join(parts) or "invalid request")


async def _client_gone(_: Request, exc: Exception) -> Response:
    """The client went away before it had sent its request. Nobody reads this answer."""
    return Response(status_code=499)


async def _server_error(_: Request, exc: Exception) -> Response:
    return error_response(500, f"internal error ({type(exc).__name__})")


EXCEPTION_HANDLERS = {
    StarletteHTTPException: _http_error,
    RequestValidationError: _validation_error,
    ClientDisconnect: _client_gone,
    Exception: _server_error,
}


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Page:
    limit: int
    offset: int
    sort: str | None
    order: str  # 'asc' | 'desc'

    def order_by(self, columns: dict[str, str], default: str) -> str:
        """SQL ORDER BY text from a whitelist {sort name: SQL expression}. An unknown sort
        name is a 400, never interpolated."""
        key = self.sort or default
        if key not in columns:
            allowed = ", ".join(sorted(columns))
            raise ApiError(400, f"sort must be one of: {allowed}")
        direction = "ASC" if self.order == "asc" else "DESC"
        # rows without the value come last in both directions (spec 09 section 1; P15, h2-1)
        return f"{columns[key]} {direction} NULLS LAST"


def page_params(
    limit: int = Query(DEFAULT_LIMIT, ge=1, le=MAX_LIMIT),
    offset: int = Query(0, ge=0, le=MAX_OFFSET),
    sort: str | None = Query(None, max_length=40),
    order: str = Query("desc", pattern="^(asc|desc)$"),
) -> Page:
    return Page(limit=limit, offset=offset, sort=sort, order=order)


def paged(items: list[Any], total: int, page: Page, **extra: Any) -> dict[str, Any]:
    return {"items": items, "total": total, "limit": page.limit, "offset": page.offset, **extra}
