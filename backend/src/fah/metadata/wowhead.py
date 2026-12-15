"""Wowhead tooltip client (spec 01 section 5 step 2; FACTS.md section 4).

One request per second, a plain generic User-Agent, at most two retries. Only the
tooltip host and the icon CDN are used.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

import httpx
import orjson

log = logging.getLogger(__name__)

TOOLTIP_URL = "https://nether.wowhead.com/forever/tooltip/item/{id}"
ICON_URL = "https://wow.zamimg.com/images/wow/icons/medium/{icon}.jpg"
USER_AGENT = "Mozilla/5.0 (compatible; item-tooltip-client)"
MIN_INTERVAL_S = 1.0
RETRIES = 2
RETRY_STATUSES = {429, 500, 502, 503, 504}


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

    def tooltip(self, item_id: int, *, bonus: str | None = None) -> dict[str, Any] | None:
        """The tooltip document, or None when Wowhead does not know the item (404)."""
        url = TOOLTIP_URL.format(id=item_id)
        params = {"bonus": bonus} if bonus else None
        for attempt in range(RETRIES + 1):
            self._wait()
            self.calls += 1
            try:
                r = self._http.get(url, params=params, headers={"User-Agent": USER_AGENT})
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
            if r.status_code not in RETRY_STATUSES or attempt == RETRIES:
                raise WowheadError(f"item {item_id}: HTTP {r.status_code}")
            self._sleep(2.0 * (attempt + 1))
        raise AssertionError("unreachable")
