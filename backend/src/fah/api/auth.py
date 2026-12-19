"""Login and sessions (spec 09 section 1; per user since P09B).

- Accounts live in `app_user` (fah.db.users); passwords are argon2 hashes.
- The session cookie is a value signed with `SESSION_SECRET` (itsdangerous, with the
  issue time inside), HTTP-only, Secure, SameSite=Lax, valid 30 days. It carries the user
  id and a fingerprint of the user's password hash: a new password ends every old
  session of that user. Disabled users are refused on every request.
- Five failed logins from one address, or for one username, lock that address or that
  username out: 15 minutes, then 1 hour, 6 hours and 24 hours for each further lockout
  within 24 hours of the end of the previous one (P13: about 20 guesses a day per
  username).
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


def fingerprint(password_hash: str) -> str:
    return hashlib.sha256(password_hash.encode()).hexdigest()[:16]


class SessionCodec:
    """Issue and read session cookie values: `<user_id>:<fingerprint>:<random>`, signed."""

    def __init__(self, secret: str, now: Callable[[], float] = time.time):
        self._signer = _Signer(secret, "fah-session-v2", now)

    def issue(self, user_id: int, password_hash: str) -> str:
        # A random part makes every cookie distinct; nothing is stored server side.
        payload = f"{user_id}:{fingerprint(password_hash)}:{secrets.token_urlsafe(12)}"
        return self._signer.sign(payload).decode()

    def read(self, value: str | None) -> tuple[int, str] | None:
        """(user id, password fingerprint) of a valid, unexpired cookie, else None."""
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
    def matches(fp: str, password_hash: str) -> bool:
        return bool(password_hash) and hmac.compare_digest(fp, fingerprint(password_hash))


@dataclass
class _Entry:
    failures: list[float] = field(default_factory=list)
    locked_until: float = 0.0
    strikes: int = 0  # lockouts in a row, each within STRIKE_MEMORY of the last one's end


class Lockout:
    """Failed-login counter per key (client address, or username), in memory (the API
    runs one process).

    Failures older than the lockout window do not count. The fifth failure inside the
    window locks the key, for `LOCKOUT_STEPS[n]` on its n-th lockout in a row (a
    lockout `STRIKE_MEMORY` or more after the previous one ended counts as the
    first again); a success clears its record."""

    def __init__(self, now: Callable[[], float] = time.monotonic) -> None:
        self._now = now
        self._lock = threading.Lock()
        self._entries: dict[str, _Entry] = {}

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
            return 0, tuple(self._fail(key, now) for key in keys)

    def _fail(self, addr: str, now: float) -> int:
        entry = self._entries.setdefault(addr, _Entry())
        entry.failures = [t for t in entry.failures if now - t < LOCKOUT_SECONDS]
        entry.failures.append(now)
        if len(entry.failures) >= MAX_FAILURES:
            if entry.strikes and now - entry.locked_until >= STRIKE_MEMORY:
                entry.strikes = 0
            seconds = LOCKOUT_STEPS[min(entry.strikes, len(LOCKOUT_STEPS) - 1)]
            entry.strikes += 1
            entry.locked_until = now + seconds
            entry.failures.clear()
            return seconds
        if len(self._entries) > 10_000:  # bound memory against address churn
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
        stale = [
            a
            for a, e in self._entries.items()
            if e.locked_until <= now
            and all(now - t >= LOCKOUT_SECONDS for t in e.failures)
            and now - e.locked_until >= STRIKE_MEMORY
        ]
        for a in stale:
            del self._entries[a]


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
