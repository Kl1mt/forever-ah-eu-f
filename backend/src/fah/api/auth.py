"""Single-user login (spec 09 section 1).

- The password is checked against the argon2 hash in `APP_PASSWORD_HASH`.
- The session cookie is a value signed with `SESSION_SECRET` (itsdangerous, with the
  issue time inside), HTTP-only, Secure, SameSite=Lax, valid 30 days. The signing salt
  includes the password hash, so setting a new password ends every old session.
- Five failed logins from one address lock that address out for 15 minutes.
"""

from __future__ import annotations

import hashlib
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
LOCKOUT_SECONDS = 15 * 60
MAX_PASSWORD_BYTES = 1024

_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored_hash: str, password: str) -> bool:
    if not stored_hash or len(password.encode()) > MAX_PASSWORD_BYTES:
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


class SessionCodec:
    """Issue and check session cookie values."""

    def __init__(self, secret: str, password_hash: str, now: Callable[[], float] = time.time):
        salt = "fah-session-" + hashlib.sha256(password_hash.encode()).hexdigest()[:16]
        self._signer = _Signer(secret, salt, now)

    def issue(self) -> str:
        # A random id makes every cookie distinct; nothing is stored server side.
        return self._signer.sign(secrets.token_urlsafe(12)).decode()

    def valid(self, value: str | None) -> bool:
        if not value:
            return False
        try:
            self._signer.unsign(value, max_age=SESSION_SECONDS)
        except (SignatureExpired, BadSignature):
            return False
        return True


@dataclass
class _Entry:
    failures: list[float] = field(default_factory=list)
    locked_until: float = 0.0


class Lockout:
    """Failed-login counter per client address, in memory (the API runs one process).

    Failures older than the lockout window do not count. The fifth failure inside the
    window locks the address for `LOCKOUT_SECONDS`; a success clears its record."""

    def __init__(self, now: Callable[[], float] = time.monotonic) -> None:
        self._now = now
        self._lock = threading.Lock()
        self._entries: dict[str, _Entry] = {}

    def retry_after(self, addr: str) -> int:
        """Seconds until `addr` may try again; 0 if it is not locked."""
        with self._lock:
            entry = self._entries.get(addr)
            if entry is None:
                return 0
            left = entry.locked_until - self._now()
            return max(0, int(left + 0.999))

    def fail(self, addr: str) -> int:
        """Record a failure; returns the new retry-after (0 unless now locked)."""
        with self._lock:
            now = self._now()
            entry = self._entries.setdefault(addr, _Entry())
            entry.failures = [t for t in entry.failures if now - t < LOCKOUT_SECONDS]
            entry.failures.append(now)
            if len(entry.failures) >= MAX_FAILURES:
                entry.locked_until = now + LOCKOUT_SECONDS
                entry.failures.clear()
                return LOCKOUT_SECONDS
            if len(self._entries) > 10_000:  # bound memory against address churn
                self._prune(now)
            return 0

    def succeed(self, addr: str) -> None:
        with self._lock:
            self._entries.pop(addr, None)

    def _prune(self, now: float) -> None:
        stale = [
            a
            for a, e in self._entries.items()
            if e.locked_until <= now and all(now - t >= LOCKOUT_SECONDS for t in e.failures)
        ]
        for a in stale:
            del self._entries[a]


def client_addr(request: Request) -> str:
    """The caller's address. Only Caddy reaches the API (its port is not published), and
    Caddy sets `X-Real-IP` to the client address it saw; without that header (tests, a
    direct local run) the socket peer is used."""
    real = request.headers.get("x-real-ip", "").strip()
    if real:
        return real[:64]
    return request.client.host if request.client else "unknown"
