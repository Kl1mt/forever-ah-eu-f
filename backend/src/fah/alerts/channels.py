"""Alert channels (spec 09 section 4): message text, batching, the Discord webhooks.

The in-app list is the `alert_event` table itself. Discord is the one outside channel;
`Channel` is the interface another one would implement, and `Channels` says which
channel an event goes to: the admins' one for built-in events, a user's own for that
user's events. A webhook URL is a `Secret` and never appears in a log line or an error
message.
"""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from fah.config import Secret

log = logging.getLogger(__name__)
_HOOK = re.compile(r"/api/webhooks/[^\s\"']+")


class _RedactWebhooks(logging.Filter):
    """httpx logs each request URL (at INFO, shown with `fah -v`): hide webhook tokens."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if "/api/webhooks/" in msg:
            record.msg, record.args = _HOOK.sub("/api/webhooks/[redacted]", msg), ()
        return True


for _name in ("httpx", "httpcore"):
    if not any(isinstance(f, _RedactWebhooks) for f in logging.getLogger(_name).filters):
        logging.getLogger(_name).addFilter(_RedactWebhooks())

BATCH_OVER = 5  # more than this many events go out as one message
MAX_CHARS = 2000  # Discord's limit for `content`
TRIES = 3
DIGEST_ITEMS = 10  # opportunities listed in one digest


@dataclass(frozen=True, slots=True)
class Event:
    event_id: int
    kind: str
    payload: Mapping[str, Any]
    username: str | None = None  # None: built in


class Channel(Protocol):
    def send(self, text: str) -> bool:
        """Deliver one message; False when it could not be delivered after retries."""
        ...


@dataclass(frozen=True)
class Channels:
    """Where Discord messages go (owner's choice 2026-12-19: no shared channel).

    Built-in events (no user) go to `admin`; a user's events go to that user's entry of
    `users` (login name in lower case, as the login matches names). A destination
    without a channel gets nothing: its events stay in the app and are never sent to
    another channel."""

    admin: Channel | None = None
    users: Mapping[str, Channel] = field(default_factory=dict)

    def of(self, username: str | None) -> Channel | None:
        """The channel for a user's events; with None, for the built-in ones."""
        return self.admin if username is None else self.users.get(username.lower())


# ---------------------------------------------------------------- text (pure)


def gold(copper: int | None) -> str:
    """Integer copper as `12g 3s 4c` (zero parts left out; `0c` for zero)."""
    if copper is None:
        return "?"
    sign = "-" if copper < 0 else ""
    c = abs(int(copper))
    g, s, cc = c // 10_000, c // 100 % 100, c % 100
    parts = [f"{g:,}g" if g else "", f"{s}s" if s else "", f"{cc}c" if cc else ""]
    return sign + (" ".join(p for p in parts if p) or "0c")


_MD = str.maketrans({ch: "\\" + ch for ch in "\\*_~`|>[]()#"})


def escape(text: str) -> str:
    return text.translate(_MD)


def item_link(p: Mapping[str, Any], app_url: str) -> str:
    name = escape(str(p.get("name") or f"item {p.get('item_id', '?')}"))
    if not app_url or p.get("sku_id") is None:
        return f"**{name}**"
    url = f"{app_url.rstrip('/')}/item/{p['sku_id']}?house={p.get('house_id', '')}"
    return f"[**{name}**](<{url}>)"


def line(ev: Event, app_url: str, houses: Mapping[int, str]) -> str:
    """One event as one line of Discord markdown."""
    p = ev.payload

    def house(key: str = "house_id") -> str:
        h = p.get(key)
        return houses.get(int(h), str(h)) if h is not None else "?"

    who = f"[{escape(ev.username)}] " if ev.username else ""
    k = ev.kind
    if k in ("price_below", "price_above"):
        what = "lowest price" if p.get("field", "min") == "min" else "market price"
        side = "at or below" if k == "price_below" else "at or above"
        text = (
            f"{item_link(p, app_url)} on {house()}: {what} {gold(p.get('price'))},"
            f" {side} your level {gold(p.get('level'))}"
        )
        if k == "price_below":
            text += f". Limit: buy at or below {gold(p.get('level'))}"
        return who + text
    if k == "z_below":
        return who + (
            f"{item_link(p, app_url)} on {house()}: z {p.get('z')} under {p.get('level')},"
            f" market {gold(p.get('price'))}"
        )
    if k == "opportunity":
        route = (
            "" if p.get("sell_house") == p.get("house_id") else f", sell on {house('sell_house')}"
        )
        buy = f"buy up to {p.get('qty')} at or below {gold(p.get('limit'))}"
        sell = f"list at {gold(p.get('sell_price'))}{route}"
        if p.get("strategy") == "vendor":  # sold to a vendor, never listed (P15, l-3)
            sell = f"sell to a vendor for {gold(p.get('sell_price'))} each"
        elif p.get("strategy") == "craft":  # qty products; limit is one reagent's
            cost = p.get("buy_cost")
            buy = f"craft {p.get('qty')}"
            buy += "" if cost is None else f", reagents up to {gold(cost)} in all"
        return who + (
            f"New {p.get('strategy')}: {item_link(p, app_url)} on {house()}: {buy}, {sell};"
            f" profit {gold(p.get('cons_profit'))} (conservative),"
            f" confidence {p.get('confidence')}"
        )
    if k == "position":
        trigger = p.get("what")
        head = f"Your {p.get('qty')} {item_link(p, app_url)} on {house()}"
        if trigger == "falling":
            text = f"{head}: the price trend turned falling"
        else:
            mark = "take profit" if trigger == "gain" else "stop loss"
            text = f"{head}: {p.get('gain_pct'):+}% ({mark} at {p.get('level')}%)"
        text += f", worth {gold(p.get('liquidation'))} now (cost {gold(p.get('cost_basis'))})"
        if p.get("limit"):
            text += f". List at {gold(p.get('limit'))}"
        return who + text
    if k == "collector_stale":
        age = p.get("age_min")
        since = "no snapshot yet" if age is None else f"no new snapshot for {age} min"
        return f"**Collector stale**: {p.get('stream')}: {since}"
    if k == "disk":
        return f"**Disk**: {p.get('used_pct')}% of the data volume used (over {p.get('level')}%)"
    if k == "schema_drift":
        error = escape(str(p.get("error")))
        return f"**Schema drift**: {p.get('stream')}: snapshot rejected: {error}"
    if k == "job_failed":
        error = escape(str(p.get("error")))
        return f"**Job failed**: {p.get('job')} failed twice in a row: {error}"
    if k == "retention_refused":
        piece, why = escape(str(p.get("piece"))), escape(str(p.get("why")))
        return (
            f"**Retention refused**: the daily maintenance did not drop {piece}: {why}."
            " No newer piece is dropped before it"
        )
    if k == "digest":
        items = p.get("items") or []
        rows = [line(Event(0, "opportunity", x), app_url, houses) for x in items]
        more = int(p.get("n", len(items))) - len(items)
        rows += [f"and {more} more"] if more > 0 else []
        return (
            who
            + f"**New opportunities** ({p.get('n', len(items))})"
            + "".join(f"\n- {x}" for x in rows)
        )
    if k == "briefing":  # names the user itself
        return str(p.get("text", ""))
    return who + str(p.get("text", k))  # briefing, digest, test


@dataclass(frozen=True, slots=True)
class Message:
    """One Discord message and the events whose text ends in it."""

    text: str
    event_ids: tuple[int, ...]


def _fits(rows: Sequence[str]) -> bool:
    return sum(len(x) for x in rows) + len(rows) - 1 <= MAX_CHARS


def plan(events: Sequence[Event], app_url: str, houses: Mapping[int, str]) -> list[Message]:
    """Up to five events: one message each. More: one message listing them all.

    Text over Discord's 2,000 characters is split, never cut: between two events, and
    inside an event (a digest, a briefing) only when it is too long by itself, and then
    between two of its rows. Only a single row over the limit is shortened."""
    batch = len(events) > BATCH_OVER
    out: list[Message] = []
    cur: list[str] = []
    done: list[int] = []

    def flush() -> None:
        nonlocal cur, done
        if cur:
            out.append(Message("\n".join(cur), tuple(done)))
        cur, done = [], []

    for n, e in enumerate(events):
        rows = line(e, app_url, houses).split("\n")
        rows = [x if len(x) <= MAX_CHARS - 50 else x[: MAX_CHARS - 51] + "…" for x in rows]
        if batch:
            rows[0] = "- " + rows[0]
            if n == 0:
                rows.insert(0, f"**{len(events)} alerts**")
        if not _fits(cur + rows) and _fits(rows):
            flush()  # the event goes whole into the next message
        for row in rows:
            if not _fits([*cur, row]):
                flush()
            cur.append(row)
        done.append(e.event_id)
        if not batch:
            flush()
    flush()
    return out


def messages(events: Sequence[Event], app_url: str, houses: Mapping[int, str]) -> list[str]:
    """The texts of `plan`."""
    return [m.text for m in plan(events, app_url, houses)]


# ---------------------------------------------------------------- senders


_shared: httpx.Client | None = None
_shared_lock = threading.Lock()


def _shared_client() -> httpx.Client:
    """One HTTP client for every webhook of the process, made at the first send."""
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = httpx.Client(timeout=10.0)
        return _shared


def _retry_after(r: httpx.Response, default: float) -> float:
    """How long to wait after a 429: Discord's `retry_after` in seconds, held between 0
    and 30. `default` when the body is no JSON object or has no finite number there."""
    try:
        seconds = float(r.json().get("retry_after"))
    except (ValueError, TypeError, AttributeError):
        return default
    return min(max(seconds, 0.0), 30.0) if math.isfinite(seconds) else default


class DiscordChannel:
    """POST to a Discord webhook with retries (429 honours `retry_after`; 5xx and
    transport errors back off 1, 2 s). Logs status codes only, never the URL."""

    def __init__(
        self,
        url: Secret,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._url = url
        self._client = client
        self._sleep = sleep

    def send(self, text: str) -> bool:
        body = {"content": text, "username": "Forever AH", "allowed_mentions": {"parse": []}}
        client = self._client or _shared_client()
        for attempt in range(TRIES):
            wait = float(2**attempt)
            try:
                r = client.post(self._url.get(), json=body)
            except httpx.HTTPError as exc:
                log.warning("discord: %s (try %d of %d)", type(exc).__name__, attempt + 1, TRIES)
            else:
                if r.status_code < 300:
                    return True
                if r.status_code == 429:
                    wait = _retry_after(r, wait)
                elif r.status_code < 500:
                    log.warning("discord: refused with %d; not retried", r.status_code)
                    return False
                log.warning("discord: %d (try %d of %d)", r.status_code, attempt + 1, TRIES)
            if attempt + 1 < TRIES:
                self._sleep(wait)
        return False


@dataclass
class FakeChannel:
    """Records messages instead of sending them (tests). `fail` makes sends fail."""

    sent: list[str] = field(default_factory=list)
    fail: bool = False

    def send(self, text: str) -> bool:
        if self.fail:
            return False
        self.sent.append(text)
        return True
