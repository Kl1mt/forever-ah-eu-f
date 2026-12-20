"""Wowhead tooltip client (spec 01 section 5 step 2; FACTS.md section 4).

One request per second, a plain generic User-Agent, at most two retries, 20 s for a
whole response. Only the tooltip host and the icon CDN are used.

A refusal (403), a rate limit (429) or a server error that names a `Retry-After` is not
retried: the client pauses, and until the pause is over `tooltip` raises without sending
anything. The metadata job leaves its Wowhead work for a later run while `paused()`.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

import httpx
import orjson

from fah.blizzard.client import parse_retry_after, read_in_time

log = logging.getLogger(__name__)

TOOLTIP_URL = "https://nether.wowhead.com/forever/tooltip/item/{id}"
ICON_URL = "https://wow.zamimg.com/images/wow/icons/medium/{icon}.jpg"
USER_AGENT = "Mozilla/5.0 (compatible; item-tooltip-client)"
MIN_INTERVAL_S = 1.0
# The client's 20 s limit each read, not the answer: a tooltip (a few kB) that trickled
# would hold the metadata run, and with it the worker's cycle. A whole response gets as
# long as one silence may last (P15; the Blizzard client has the same rule).
RESPONSE_DEADLINE_S = 20.0
RETRIES = 2
RETRY_STATUSES = {500, 502, 503, 504}
PAUSE_STATUSES = {403, 429}
PAUSE_S = 600.0  # the pause when the answer names no `Retry-After`
MAX_PAUSE_S = 3600.0  # the longest `Retry-After` that is followed in one go


class WowheadError(Exception):
    """The tooltip endpoint failed (not a 404) after retries."""


class WowheadClient:
    def __init__(
        self,
        http: httpx.Client | None = None,
        *,
        min_interval_s: float = MIN_INTERVAL_S,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = http or httpx.Client(
            timeout=20.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True
        )
        self._own_http = http is None
        self._min_interval = min_interval_s
        self._clock = clock
        self._sleep = sleep
        self._last: float | None = None
        self._paused_until: float | None = None
        self.calls = 0

    def close(self) -> None:
        if self._own_http:
            self._http.close()

    def __enter__(self) -> WowheadClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _wait(self) -> None:
        if self._last is not None:
            gap = self._min_interval - (self._clock() - self._last)
            if gap > 0:
                self._sleep(gap)
        self._last = self._clock()

    def paused(self) -> bool:
        """Wowhead refused or rate limited a request and the wait is not over."""
        return self._paused_until is not None and self._clock() < self._paused_until

    def tooltip(self, item_id: int, *, bonus: str | None = None) -> dict[str, Any] | None:
        """The tooltip document, or None when Wowhead does not know the item (404)."""
        if self.paused():
            raise WowheadError(f"item {item_id}: paused after a refusal or rate limit")
        url = TOOLTIP_URL.format(id=item_id)
        params = {"bonus": bonus} if bonus else None
        for attempt in range(RETRIES + 1):
            self._wait()
            self.calls += 1
            try:
                request = self._http.build_request(
                    "GET", url, params=params, headers={"User-Agent": USER_AGENT}
                )
                r = read_in_time(self._http, request, self._clock, RESPONSE_DEADLINE_S)
            except (httpx.TransportError, httpx.TimeoutException) as exc:
                log.warning("wowhead %s: %s", item_id, type(exc).__name__)
                if attempt == RETRIES:
                    raise WowheadError(f"item {item_id}: {type(exc).__name__}") from None
                self._sleep(2.0 * (attempt + 1))
                continue
            if r.status_code == 404:
                return None
            if r.status_code == 200:
                try:
                    data = orjson.loads(r.content)
                except orjson.JSONDecodeError:
                    raise WowheadError(f"item {item_id}: body is not JSON") from None
                if not isinstance(data, dict):
                    raise WowheadError(f"item {item_id}: body is not an object")
                return data
            retry_after = parse_retry_after(r.headers.get("Retry-After"))
            if r.status_code in PAUSE_STATUSES or (
                r.status_code in RETRY_STATUSES and retry_after is not None
            ):
                pause = min(PAUSE_S if retry_after is None else retry_after, MAX_PAUSE_S)
                self._paused_until = self._clock() + pause
                log.warning("wowhead: HTTP %d, paused for %.0f s", r.status_code, pause)
                raise WowheadError(f"item {item_id}: HTTP {r.status_code}")
            if r.status_code not in RETRY_STATUSES or attempt == RETRIES:
                raise WowheadError(f"item {item_id}: HTTP {r.status_code}")
            self._sleep(2.0 * (attempt + 1))
        raise AssertionError("unreachable")
