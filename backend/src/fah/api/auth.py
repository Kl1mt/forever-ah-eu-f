"""Login and sessions (spec 09 section 1; per user since P09B).

- Accounts live in `app_user` (fah.db.users); passwords are argon2 hashes.
- The session cookie is a value signed with `SESSION_SECRET` (itsdangerous, with the
  issue time inside), HTTP-only, Secure, SameSite=Lax, valid 30 days. It carries the user
  id and a fingerprint of the user's password hash and session counter: a new password
  ends every old session of that user, and so do a logout and disabling the account,
  which count the counter up (P15, the user's answer Q5). Disabled users are refused on
  every request.
- Five failed logins within 15 minutes from one address, or for one username, lock that
  address or that username out: 15 minutes, then 1 hour, 6 hours and 24 hours for each
  further lockout within 24 hours of the end of the previous one. The twentieth failure
  within 24 hours locks for 24 hours whatever the pace (P15 h1-1). Both together leave
  about 20 guesses a day per username.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Request
from itsdangerous import BadSignature, SignatureExpired, TimestampSigner

COOKIE_NAME = "fah_session"
SESSION_DAYS = 30
SESSION_SECONDS = SESSION_DAYS * 24 * 3600
MAX_FAILURES = 5
LOCKOUT_SECONDS = 15 * 60  # the first lockout, and the window failures are counted in
LOCKOUT_STEPS = (LOCKOUT_SECONDS, 3600, 6 * 3600, 24 * 3600)  # 1st, 2nd, 3rd, later
STRIKE_MEMORY = 24 * 3600  # a lockout this long after the previous one ended starts over
DAY_SECONDS = 24 * 3600
DAY_FAILURES = 20  # failures within DAY_SECONDS that lock a key for DAY_SECONDS
PRUNE_ABOVE = 10_000  # entries; above it the stale ones are dropped
ENTRY_CAP = 100_000  # entries; above it only locked and struck keys are kept
MAX_PASSWORD_BYTES = 1024
RATE_PER_MINUTE = 600  # API requests per user and minute (a page makes about ten)
WRITE_RATE_PER_MINUTE = 60  # of which state-changing

_hasher = PasswordHasher()
# Argon2 computations at one time. Handlers run in worker threads (P15 h1-2), up to forty
# of them, and one computation takes 64 MiB: without a bound, forty logins at once would
# take 2.5 GiB on the 4 GB server. Two is the number of its cores.
_ARGON2_SLOTS = threading.BoundedSemaphore(2)


def hash_password(password: str) -> str:
    with _ARGON2_SLOTS:
        return _hasher.hash(password)


# Verified against for unknown usernames, so they take as long as known ones.
_DUMMY_HASH = _hasher.hash("not a password of anyone")


def verify_password(stored_hash: str, password: str) -> bool:
    if len(password.encode()) > MAX_PASSWORD_BYTES:
        return False
    with _ARGON2_SLOTS:
        if not stored_hash:
            with contextlib.suppress(VerificationError, InvalidHashError):
                _hasher.verify(_DUMMY_HASH, password)
            return False
        try:
            return _hasher.verify(stored_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False


def new_session_secret() -> str:
    return secrets.token_urlsafe(48)


class _Signer(TimestampSigner):
    def __init__(self, secret: str, salt: str, now: Callable[[], float]) -> None:
        super().__init__(secret, salt=salt)
        self._now = now

    def get_timestamp(self) -> int:
        return int(self._now())


def fingerprint(password_hash: str, epoch: int = 0) -> str:
    """What a session cookie carries of the account: it changes with the password and
    with the session counter (`app_user.session_epoch`). Counter 0 gives the value of the
    cookies issued before the counter existed, so the upgrade logs nobody out."""
    text = f"{password_hash}:{epoch}" if epoch else password_hash
    return hashlib.sha256(text.encode()).hexdigest()[:16]


class SessionCodec:
    """Issue and read session cookie values: `<user_id>:<fingerprint>:<random>`, signed."""

    def __init__(self, secret: str, now: Callable[[], float] = time.time):
        self._signer = _Signer(secret, "fah-session-v2", now)

    def issue(self, user_id: int, password_hash: str, epoch: int = 0) -> str:
        # A random part makes every cookie distinct; no session is stored server side.
        payload = f"{user_id}:{fingerprint(password_hash, epoch)}:{secrets.token_urlsafe(12)}"
        return self._signer.sign(payload).decode()

    def read(self, value: str | None) -> tuple[int, str] | None:
        """(user id, fingerprint) of a valid, unexpired cookie, else None."""
        if not value:
            return None
        try:
            payload = self._signer.unsign(value, max_age=SESSION_SECONDS).decode()
        except (SignatureExpired, BadSignature, UnicodeDecodeError):
            return None
        parts = payload.split(":")
        if len(parts) != 3 or not parts[0].isdigit():
            return None
        return int(parts[0]), parts[1]

    @staticmethod
    def matches(fp: str, password_hash: str, epoch: int = 0) -> bool:
        return bool(password_hash) and hmac.compare_digest(fp, fingerprint(password_hash, epoch))


@dataclass
class _Entry:
    failures: list[float] = field(default_factory=list)  # in the 15-minute window
    day: list[float] = field(default_factory=list)  # within DAY_SECONDS
    locked_until: float = 0.0
    # the keys counted together with this one (the addresses of a username's failures)
    peers: dict[str, float] = field(default_factory=dict)
    strikes: int = 0  # lockouts in a row, each within STRIKE_MEMORY of the last one's end


class Lockout:
    """Failed-login counter per key (client address, or username), in memory (the API
    runs one process).

    The fifth failure inside the 15-minute window locks the key, for
    `LOCKOUT_STEPS[n]` on its n-th lockout in a row (a lockout `STRIKE_MEMORY` or more
    after the previous one ended counts as the first again). Failures are also counted
    over a day: the `DAY_FAILURES`-th within `DAY_SECONDS` locks the key for
    `DAY_SECONDS`, so that stopping at four failures per window does not avoid the
    lock (P15 h1-1). A success clears the key's record.

    Worked example (a unit test): four wrong passwords every 15 minutes and 1 second.
    Failures 1 to 19 lock nothing; failure 20, 60 min 4 s after the first, locks the key
    for 24 hours."""

    def __init__(self, now: Callable[[], float] = time.monotonic) -> None:
        self._now = now
        self._lock = threading.Lock()
        self._entries: dict[str, _Entry] = {}
        self._prune_above = PRUNE_ABOVE

    def retry_after(self, addr: str) -> int:
        """Seconds until `addr` may try again; 0 if it is not locked."""
        with self._lock:
            return self._left(addr, self._now())

    def _left(self, key: str, now: float) -> int:
        entry = self._entries.get(key)
        if entry is None:
            return 0
        return max(0, int(entry.locked_until - now + 0.999))

    def fail(self, addr: str) -> int:
        """Record a failure; returns the new retry-after (0 unless now locked)."""
        with self._lock:
            return self._fail(addr, self._now())

    def attempt(self, *keys: str) -> tuple[int, tuple[int, ...]]:
        """One try of a password, counted on every key (the username's and the
        address's) before the password is checked: handlers run in threads (P15 h1-2),
        and tries that arrive together must not each get a guess in before the fifth
        failure is counted.

        Returns `(wait, started)`. `wait` is the longest lock among the keys: when it
        is not 0 nothing was counted and the password must not be checked. Otherwise
        `started[i]` is the length of the lockout this try started on `keys[i]` (0: none).
        The try counts as a failure until `succeed` is called for the key."""
        with self._lock:
            now = self._now()
            wait = max(self._left(key, now) for key in keys)
            if wait:
                return wait, (0,) * len(keys)
            started = tuple(self._fail(key, now) for key in keys)
            first = self._entries.get(keys[0])
            if first is not None:  # for `lift`
                first.peers = {k: t for k, t in first.peers.items() if now - t < DAY_SECONDS}
                first.peers.update(dict.fromkeys(keys[1:], now))
            return 0, started

    def lift(self, key: str) -> bool:
        """Forget `key` and the keys counted together with it in `attempt` during the
        last day: for a username, the addresses its failed logins came from, which are
        locked for the same failures. True if one of them was locked. The admin's
        `fah users unlock` ends here (P15, the user's answer Q4)."""
        with self._lock:
            now = self._now()
            entry = self._entries.pop(key, None)
            if entry is None:
                return False
            locked = entry.locked_until > now
            for peer in entry.peers:
                other = self._entries.pop(peer, None)
                locked = locked or (other is not None and other.locked_until > now)
            return locked

    def _fail(self, addr: str, now: float) -> int:
        entry = self._entries.setdefault(addr, _Entry())
        entry.failures = [t for t in entry.failures if now - t < LOCKOUT_SECONDS]
        entry.failures.append(now)
        entry.day = [t for t in entry.day if now - t < DAY_SECONDS]
        entry.day.append(now)
        day_full = len(entry.day) >= DAY_FAILURES
        if day_full or len(entry.failures) >= MAX_FAILURES:
            if entry.strikes and now - entry.locked_until >= STRIKE_MEMORY:
                entry.strikes = 0
            seconds = LOCKOUT_STEPS[min(entry.strikes, len(LOCKOUT_STEPS) - 1)]
            if day_full:
                seconds = max(seconds, DAY_SECONDS)
            entry.strikes += 1
            entry.locked_until = now + seconds
            entry.failures.clear()
            return seconds
        if len(self._entries) > self._prune_above:  # bound memory against address churn
            self._prune(now)
        return 0

    def strikes(self, addr: str) -> int:
        """Lockouts of `addr` in a row (0 if none)."""
        with self._lock:
            entry = self._entries.get(addr)
            return entry.strikes if entry else 0

    def succeed(self, addr: str) -> None:
        with self._lock:
            self._entries.pop(addr, None)

    def _prune(self, now: float) -> None:
        """Drop the entries that no longer count. A key lives up to a day after its last
        failure, so a flood of one-off names or addresses could fill the memory: above
        `ENTRY_CAP` only locked keys and keys with a lockout behind them are kept."""
        stale = [
            a
            for a, e in self._entries.items()
            if e.locked_until <= now
            and all(now - t >= DAY_SECONDS for t in e.day)
            and now - e.locked_until >= STRIKE_MEMORY
        ]
        for a in stale:
            del self._entries[a]
        if len(self._entries) > ENTRY_CAP:
            self._entries = {
                a: e for a, e in self._entries.items() if e.locked_until > now or e.strikes
            }
        # the next look is worth it only when the table has doubled
        self._prune_above = max(PRUNE_ABOVE, 2 * len(self._entries))


class RateLimit:
    """Requests per key (a user id) in a fixed one-minute window, in memory (P09B task 8:
    one user cannot flood the API). `hit` returns the seconds to wait, 0 when allowed."""

    def __init__(self, per_minute: int, now: Callable[[], float] = time.monotonic) -> None:
        self.per_minute = per_minute
        self._now = now
        self._lock = threading.Lock()
        self._windows: dict[object, tuple[float, int]] = {}

    def hit(self, key: object) -> int:
        with self._lock:
            now = self._now()
            start, n = self._windows.get(key, (now, 0))
            if now - start >= 60:
                start, n = now, 0
            if n >= self.per_minute:
                return max(1, int(start + 60 - now + 0.999))
            self._windows[key] = (start, n + 1)
            if len(self._windows) > 10_000:
                self._windows = {k: v for k, v in self._windows.items() if now - v[0] < 60}
            return 0


# State-changing requests must carry this header (P09B task 8). A cross-site form or
# image cannot set it, and a cross-site script cannot send it without a CORS preflight,
# which the API never answers.
CSRF_HEADER = "x-requested-with"
CSRF_VALUE = "fah"
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def csrf_problem(request: Request) -> str | None:
    """Why a state-changing API request is refused as a possible cross-site request
    forgery, or None. Needs the header above; an `Origin` header, when sent, must name
    the host the request went to."""
    if request.method not in UNSAFE_METHODS:
        return None
    if request.headers.get(CSRF_HEADER, "").lower() != CSRF_VALUE:
        return "missing X-Requested-With header"
    origin = request.headers.get("origin")
    if origin is not None:
        host = request.headers.get("host", "")
        netloc = origin.split("://", 1)[-1].rstrip("/")
        if origin == "null" or netloc.lower() != host.lower():
            return "cross-origin request"
    return None


def client_addr(request: Request) -> str:
    """The caller's address. Only Caddy reaches the API (its port is not published), and
    Caddy sets `X-Real-IP` to the client address it saw; without that header (tests, a
    direct local run) the socket peer is used."""
    real = request.headers.get("x-real-ip", "").strip()
    if real:
        return real[:64]
    return request.client.host if request.client else "unknown"
