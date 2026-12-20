"""Battle.net API client for WoW: Forever (spec 01 section 1).

Token cache with refresh, retries with backoff and `Retry-After`, a global rate limit,
and a conditional GET that returns `(status, last_modified, body)`.
Never logs or raises with the token or the client secret in the message.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import format_datetime, parsedate_to_datetime
from typing import Any

import httpx
import orjson

from fah.config import Secret, Settings

log = logging.getLogger(__name__)

TOKEN_URL = "https://oauth.battle.net/token"  # noqa: S105
BACKOFF_SECONDS = (2.0, 5.0, 15.0, 30.0)
MAX_TRIES = 4
MAX_RETRY_AFTER_SECONDS = 300.0
# The read timeout limits the silence between two pieces of a body, not the body: a
# server that trickles would hold the poll cycle, and every other stream, without end.
# A whole response gets as long as one silence may last; a download takes under 1 s
# (FACTS.md). Checked when a piece arrives, so a try ends at most a read timeout later.
RESPONSE_DEADLINE_SECONDS = 120.0
TOKEN_REFRESH_MARGIN_SECONDS = 600.0
DEFAULT_MAX_RPS = 20.0
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


class BlizzardError(Exception):
    """A request failed for good. The message holds the path and status only."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class BlizzardAuthError(BlizzardError):
    """The token endpoint refused the client credentials."""


@dataclass(frozen=True)
class ApiResponse:
    status: int
    last_modified: datetime | None
    body: bytes
    elapsed_s: float
    headers: dict[str, str]

    def json(self) -> Any:
        try:
            return orjson.loads(self.body)
        except orjson.JSONDecodeError:
            raise BlizzardError(
                f"the body is not JSON ({len(self.body)} bytes)", self.status
            ) from None


def http_date(ts: datetime) -> str:
    """Format a timezone-aware time as an HTTP date (`If-Modified-Since`)."""
    if ts.tzinfo is None:
        raise ValueError("http_date needs a timezone-aware datetime")
    return format_datetime(ts.astimezone(UTC), usegmt=True)


def parse_http_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def parse_retry_after(value: str | None, now: datetime | None = None) -> float | None:
    """Seconds to wait from a `Retry-After` header (delta seconds or HTTP date)."""
    if not value:
        return None
    value = value.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    when = parse_http_date(value)
    if when is None:
        return None
    current = now or datetime.now(UTC)
    return max(0.0, (when - current).total_seconds())


class RateLimiter:
    """Spaces requests at least `1 / max_rps` seconds apart, across threads."""

    def __init__(
        self,
        max_rps: float,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._interval = 1.0 / max_rps
        self._clock = clock
        self._sleep = sleep
        self._next = 0.0
        self._lock = threading.Lock()

    def wait(self) -> None:
        with self._lock:
            now = self._clock()
            delay = self._next - now
            self._next = max(now, self._next) + self._interval
        if delay > 0:
            self._sleep(delay)


class _Deadline(httpx.SyncByteStream):
    """A response stream that stops with a read timeout once `expired()` is true."""

    def __init__(
        self, inner: httpx.SyncByteStream, expired: Callable[[], bool], seconds: float
    ) -> None:
        self._inner, self._expired, self._seconds = inner, expired, seconds

    def __iter__(self) -> Iterator[bytes]:
        for chunk in self._inner:
            if self._expired():
                raise httpx.ReadTimeout(f"no complete response within {self._seconds:.0f} s")
            yield chunk

    def close(self) -> None:
        self._inner.close()


def read_in_time(
    http: httpx.Client,
    request: httpx.Request,
    clock: Callable[[], float],
    seconds: float,
    *,
    auth: tuple[str, str] | None = None,
) -> httpx.Response:
    """Send `request` and read the whole body within `seconds` of `clock`; a body that
    takes longer ends in `httpx.ReadTimeout`. Checked when a piece arrives, so a try
    ends at most a read timeout later."""
    deadline = clock() + seconds
    response = (
        http.send(request, stream=True)
        if auth is None
        else http.send(request, stream=True, auth=auth)
    )
    try:
        assert isinstance(response.stream, httpx.SyncByteStream)
        response.stream = _Deadline(response.stream, lambda: clock() > deadline, seconds)
        response.read()
    finally:
        response.close()
    return response


class BlizzardClient:
    def __init__(
        self,
        client_id: str,
        client_secret: Secret,
        region: str = "eu",
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        max_rps: float = DEFAULT_MAX_RPS,
    ) -> None:
        self._client_id = client_id
        self._secret = client_secret
        self.region = region
        self.api_base = f"https://{region}.api.blizzard.com"
        self._sleep = sleep
        self._clock = clock
        self._limiter = RateLimiter(max_rps, clock=clock, sleep=sleep)
        self._token: str | None = None
        self._token_expires_at = 0.0
        self._token_lock = threading.Lock()
        self._http = httpx.Client(
            http2=False,
            timeout=httpx.Timeout(connect=10.0, read=120.0, write=30.0, pool=30.0),
            headers={"Accept-Encoding": "gzip", "User-Agent": "fah/0.1"},
            transport=transport,
        )

    @classmethod
    def from_settings(cls, settings: Settings, **kwargs: Any) -> BlizzardClient:
        settings.require_blizzard()
        return cls(
            settings.blizzard_client_id,
            settings.blizzard_client_secret,
            settings.blizzard_region,
            **kwargs,
        )

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> BlizzardClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"BlizzardClient(region={self.region!r})"

    # -- token ---------------------------------------------------------------

    def token(self, *, force: bool = False) -> str:
        with self._token_lock:
            remaining = self._token_expires_at - self._clock()
            if force or self._token is None or remaining < TOKEN_REFRESH_MARGIN_SECONDS:
                try:
                    self._fetch_token()
                except BlizzardError as exc:
                    # An early refresh that fails is not the request's failure while
                    # the cached token is still valid; the next request tries again.
                    left = self._token_expires_at - self._clock()
                    if force or self._token is None or left <= 0:
                        raise
                    log.warning("token refresh failed (%s); the token has %.0f s left", exc, left)
            assert self._token is not None
            return self._token

    def invalidate_token(self) -> None:
        with self._token_lock:
            self._token = None
            self._token_expires_at = 0.0

    def _fetch_token(self) -> None:
        def send() -> httpx.Response:
            # The same deadline for the whole response as an API request (P15).
            request = self._http.build_request(
                "POST", TOKEN_URL, data={"grant_type": "client_credentials"}
            )
            return self._read_in_time(request, auth=(self._client_id, self._secret.get()))

        response = self._send_with_retries("token", send)
        if response.status_code in (400, 401, 403):
            raise BlizzardAuthError(
                f"token request refused with HTTP {response.status_code}", response.status_code
            )
        if response.status_code != 200:
            raise BlizzardError(
                f"token request failed with HTTP {response.status_code}", response.status_code
            )
        try:
            payload = orjson.loads(response.content)
            token = str(payload["access_token"])
            expires_in = float(payload.get("expires_in", 86400))
        except (orjson.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
            raise BlizzardError("token response is not the expected JSON") from exc
        self._token = token
        self._token_expires_at = self._clock() + expires_in
        log.info("blizzard token refreshed, valid for %.0f s", expires_in)

    # -- requests ------------------------------------------------------------

    def get(
        self,
        path: str,
        namespace: str,
        *,
        if_modified_since: datetime | None = None,
        params: dict[str, str] | None = None,
    ) -> ApiResponse:
        """GET an API path. Returns 200, 304 and 404 as responses; raises on other
        failures after retries. `namespace` is given without the region suffix,
        e.g. `dynamic-forever`."""
        if not path.startswith("/"):
            raise ValueError("path must start with '/'")
        url = self.api_base + path
        query = {"namespace": f"{namespace}-{self.region}", **(params or {})}
        extra: dict[str, str] = {}
        if if_modified_since is not None:
            extra["If-Modified-Since"] = http_date(if_modified_since)

        started = self._clock()
        refreshed = False
        while True:
            token = self.token()

            def send(token: str = token) -> httpx.Response:
                request = self._http.build_request(
                    "GET", url, params=query, headers={"Authorization": f"Bearer {token}", **extra}
                )
                return self._read_in_time(request)

            response = self._send_with_retries(path, send)
            if response.status_code == 401 and not refreshed:
                log.info("HTTP 401 on %s, refreshing the token", path)
                self.invalidate_token()
                refreshed = True
                continue
            break

        status = response.status_code
        if status not in (200, 304, 404):
            raise BlizzardError(f"GET {path} failed with HTTP {status}", status)
        return ApiResponse(
            status=status,
            last_modified=parse_http_date(response.headers.get("Last-Modified")),
            body=response.content if status == 200 else b"",
            elapsed_s=self._clock() - started,
            headers={
                k.lower(): v
                for k, v in response.headers.items()
                if k.lower() not in {"set-cookie", "authorization"}
            },
        )

    def _read_in_time(
        self, request: httpx.Request, *, auth: tuple[str, str] | None = None
    ) -> httpx.Response:
        """Send, and read the whole body within `RESPONSE_DEADLINE_SECONDS`."""
        return read_in_time(self._http, request, self._clock, RESPONSE_DEADLINE_SECONDS, auth=auth)

    def conditional_get(
        self, path: str, namespace: str, if_modified_since: datetime | None = None
    ) -> tuple[int, datetime | None, bytes]:
        """`(status, last_modified, body)`; body is empty unless status is 200."""
        r = self.get(path, namespace, if_modified_since=if_modified_since)
        return r.status, r.last_modified, r.body

    def get_json(self, path: str, namespace: str) -> Any | None:
        """Parsed JSON of a 200, or None on 404."""
        r = self.get(path, namespace)
        return None if r.status == 404 else r.json()

    def _send_with_retries(self, what: str, send: Callable[[], httpx.Response]) -> httpx.Response:
        for attempt in range(MAX_TRIES):
            last_try = attempt == MAX_TRIES - 1
            self._limiter.wait()
            try:
                response = send()
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                if last_try:
                    raise BlizzardError(
                        f"{what}: {type(exc).__name__} after {MAX_TRIES} tries"
                    ) from None
                wait = BACKOFF_SECONDS[attempt]
                log.warning("%s: %s, retry in %.0f s", what, type(exc).__name__, wait)
                self._sleep(wait)
                continue
            except httpx.DecodingError as exc:
                # A body that cannot be decoded (damaged gzip). Not retried here.
                raise BlizzardError(
                    f"{what}: the body could not be decoded ({type(exc).__name__})"
                ) from None
            if response.status_code in RETRY_STATUSES and not last_try:
                retry_after = parse_retry_after(response.headers.get("Retry-After"))
                wait = (
                    min(retry_after, MAX_RETRY_AFTER_SECONDS)
                    if retry_after is not None
                    else BACKOFF_SECONDS[attempt]
                )
                log.warning("%s: HTTP %d, retry in %.0f s", what, response.status_code, wait)
                self._sleep(wait)
                continue
            return response
        raise AssertionError("unreachable")
