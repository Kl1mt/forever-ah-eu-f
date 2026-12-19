"""Accounts, per-user settings and characters (P09B; spec 02 section 5, spec 09 section 1).

Thin database layer: validation of setting values stays in `fah.api.usersettings`.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from fah.api import usersettings

log = logging.getLogger(__name__)

# `\Z`, not `$`: `$` also matches before a newline at the end ("eve\n", P15 h1-4).
USERNAME_RE = re.compile(r"\A[A-Za-z0-9_.-]{1,32}\Z")
MIN_PASSWORD = 12
# Keys of `user_setting`; `characters` lives in its own tables.
USER_KEYS = tuple(k for k in usersettings.DEFAULTS if k != "characters")


class UserError(ValueError):
    pass


class UsernameTakenError(UserError):
    """Another account has the name (ignoring case)."""


@dataclass(frozen=True, slots=True)
class User:
    user_id: int
    username: str
    password_hash: str
    is_admin: bool
    disabled: bool
    created_at: datetime | None = None
    last_login_at: datetime | None = None
    must_change_password: bool = False
    unlock_requested: bool = False  # `fah users unlock`: lift the login lock (P15)
    session_epoch: int = 0  # in the session cookie's fingerprint (P15)

    def public(self) -> dict[str, Any]:
        return {
            "user_id": self.user_id,
            "username": self.username,
            "is_admin": self.is_admin,
            "disabled": self.disabled,
            "created_at": self.created_at,
            "last_login_at": self.last_login_at,
            "must_change_password": self.must_change_password,
        }


_COLS = (
    "user_id, username, password_hash, is_admin, disabled, created_at, last_login_at,"
    " must_change_password, unlock_requested, session_epoch"
)


def _user(row: Any) -> User | None:
    return None if row is None else User(*row)


def get_user(conn: psycopg.Connection, user_id: int) -> User | None:
    return _user(
        conn.execute(
            f"SELECT {_COLS} FROM app_user WHERE user_id = %s",  # noqa: S608
            (user_id,),
        ).fetchone()
    )


def find_user(conn: psycopg.Connection, username: str) -> User | None:
    return _user(
        conn.execute(
            f"SELECT {_COLS} FROM app_user WHERE lower(username) = lower(%s)",  # noqa: S608
            (username,),
        ).fetchone()
    )


def list_users(conn: psycopg.Connection) -> list[User]:
    rows = conn.execute(f"SELECT {_COLS} FROM app_user ORDER BY user_id").fetchall()  # noqa: S608
    return [User(*r) for r in rows]


def check_username(username: Any) -> str:
    if not isinstance(username, str) or not USERNAME_RE.match(username):
        raise UserError("username must be 1 to 32 letters, digits, '.', '_' or '-'")
    return username


def check_password(password: Any) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        raise UserError(f"password must have at least {MIN_PASSWORD} characters")
    if len(password.encode()) > 1024:
        raise UserError("password is too long")
    return password


def create_user(
    conn: psycopg.Connection,
    username: str,
    password_hash: str,
    *,
    is_admin: bool = False,
    must_change_password: bool = False,
) -> User:
    """A new account. The admin API and `fah users add` pass `must_change_password`
    (P12): a password someone else chose must be replaced at the first login."""
    check_username(username)
    if find_user(conn, username) is not None:
        raise UsernameTakenError(f"username {username!r} is taken")
    try:
        with conn.transaction():
            row = conn.execute(
                "INSERT INTO app_user (username, password_hash, is_admin, must_change_password)"  # noqa: S608
                f" VALUES (%s, %s, %s, %s) RETURNING {_COLS}",
                (username, password_hash, is_admin, must_change_password),
            ).fetchone()
    except psycopg.errors.UniqueViolation as exc:
        # Created between the check above and the insert, by another request or by
        # `fah users add` (P15 h1-2: requests run in threads).
        raise UsernameTakenError(f"username {username!r} is taken") from exc
    user = _user(row)
    assert user is not None
    return user


def set_password_hash(
    conn: psycopg.Connection,
    user_id: int,
    password_hash: str,
    *,
    must_change_password: bool = False,
) -> None:
    """Store a new password. `must_change_password` is true when someone other than the
    user chose it (an admin reset, `fah users reset`) and false on the user's own change,
    which clears the flag (P12)."""
    conn.execute(
        "UPDATE app_user SET password_hash = %s, password_changed_at = now(),"
        " must_change_password = %s WHERE user_id = %s",
        (password_hash, must_change_password, user_id),
    )


def _active_admins(conn: psycopg.Connection) -> int:
    row = conn.execute("SELECT count(*) FROM app_user WHERE is_admin AND NOT disabled").fetchone()
    return int(row[0]) if row else 0


def update_flags(
    conn: psycopg.Connection,
    user_id: int,
    *,
    disabled: bool | None = None,
    is_admin: bool | None = None,
) -> User:
    """Change `disabled` or `is_admin`. Refuses to leave no enabled admin. Disabling an
    enabled account ends its sessions for good (`end_sessions`): the old cookies stay
    refused when it is enabled again."""
    with conn.transaction():
        conn.execute("LOCK TABLE app_user IN SHARE ROW EXCLUSIVE MODE")
        user = get_user(conn, user_id)
        if user is None:
            raise UserError(f"no user {user_id}")
        new_admin = user.is_admin if is_admin is None else is_admin
        new_disabled = user.disabled if disabled is None else disabled
        was_active_admin = user.is_admin and not user.disabled
        if was_active_admin and (not new_admin or new_disabled) and _active_admins(conn) <= 1:
            raise UserError("the last admin cannot be disabled or lose admin rights")
        conn.execute(
            "UPDATE app_user SET disabled = %s, is_admin = %s,"
            " session_epoch = session_epoch + %s WHERE user_id = %s",
            (new_disabled, new_admin, int(new_disabled and not user.disabled), user_id),
        )
    out = get_user(conn, user_id)
    assert out is not None
    return out


def end_sessions(conn: psycopg.Connection, user_id: int) -> None:
    """Make every session cookie issued to the user so far invalid (logout; P15, the
    user's answer Q5): the counter is part of the cookie's fingerprint."""
    conn.execute(
        "UPDATE app_user SET session_epoch = session_epoch + 1 WHERE user_id = %s", (user_id,)
    )


def request_unlock(conn: psycopg.Connection, user_id: int) -> None:
    """Ask the api to lift the login lock of this account (`fah users unlock`). The lock
    is in the api's memory; the api takes the request at the next login for the name."""
    conn.execute("UPDATE app_user SET unlock_requested = true WHERE user_id = %s", (user_id,))


def take_unlock(conn: psycopg.Connection, user_id: int) -> bool:
    """Clear the request; True for the one caller that cleared it."""
    row = conn.execute(
        "UPDATE app_user SET unlock_requested = false WHERE user_id = %s AND unlock_requested"
        " RETURNING user_id",
        (user_id,),
    ).fetchone()
    return row is not None


def touch_login(conn: psycopg.Connection, user_id: int) -> None:
    conn.execute(
        "UPDATE app_user SET last_login_at = now(), last_seen_at = now() WHERE user_id = %s",
        (user_id,),
    )


def touch_seen(conn: psycopg.Connection, user_id: int) -> None:
    """Record that the user used the app (at most one write per hour): "active" users
    are counted in other users' plans (spec 09)."""
    conn.execute(
        "UPDATE app_user SET last_seen_at = now() WHERE user_id = %s"
        " AND (last_seen_at IS NULL OR last_seen_at < now() - interval '1 hour')",
        (user_id,),
    )


def bootstrap_admin(conn: psycopg.Connection, password_hash: str, username: str) -> bool:
    """Give an admin without a password the one from `APP_PASSWORD_HASH`, and the name
    from `ADMIN_USERNAME` while it still has the migration's placeholder name. Only fills
    an empty hash: once set, `APP_PASSWORD_HASH` is not read again. True if it changed."""
    if not password_hash:
        return False
    with conn.transaction():
        row = conn.execute(
            "SELECT user_id, username FROM app_user WHERE is_admin AND password_hash = ''"
            " ORDER BY user_id LIMIT 1 FOR UPDATE"
        ).fetchone()
        if row is None:
            return False
        uid, name = int(row[0]), str(row[1])
        if username and name == "admin" and USERNAME_RE.match(username):
            other = find_user(conn, username)
            if other is None or other.user_id == uid:
                conn.execute(
                    "UPDATE app_user SET username = %s WHERE user_id = %s", (username, uid)
                )
        set_password_hash(conn, uid, password_hash)
    log.info("admin account %d bootstrapped from APP_PASSWORD_HASH", uid)
    return True


# ---------------------------------------------------------------- settings, characters


def read_characters(conn: psycopg.Connection, user_id: int) -> list[dict[str, Any]]:
    """The user's characters in the settings shape: [{name, house_id, professions}]."""
    chars = conn.execute(
        "SELECT character_id, name, house_id FROM character WHERE user_id = %s"
        " ORDER BY position, character_id",
        (user_id,),
    ).fetchall()
    profs: dict[int, list[dict[str, Any]]] = {}
    for cid, pid, skill in conn.execute(
        "SELECT p.character_id, p.profession_id, p.skill FROM character_profession p"
        " JOIN character c USING (character_id) WHERE c.user_id = %s"
        " ORDER BY p.character_id, p.profession_id",
        (user_id,),
    ).fetchall():
        profs.setdefault(int(cid), []).append({"id": int(pid), "skill": skill})
    return [
        {"name": n, "house_id": int(h), "professions": profs.get(int(cid), [])}
        for cid, n, h in chars
    ]


def write_characters(
    conn: psycopg.Connection, user_id: int, characters: list[dict[str, Any]]
) -> None:
    """Replace the user's characters (already validated)."""
    conn.execute("DELETE FROM character WHERE user_id = %s", (user_id,))
    for pos, c in enumerate(characters):
        row = conn.execute(
            "INSERT INTO character (user_id, name, house_id, position) VALUES (%s, %s, %s, %s)"
            " RETURNING character_id",
            (user_id, c["name"], c["house_id"], pos),
        ).fetchone()
        assert row is not None
        for p in c.get("professions") or []:
            conn.execute(
                "INSERT INTO character_profession (character_id, profession_id, skill)"
                " VALUES (%s, %s, %s)",
                (row[0], p["id"], p.get("skill")),
            )


def stored_settings(conn: psycopg.Connection, user_id: int) -> dict[str, Any]:
    """The user's stored values (no defaults), characters included."""
    stored: dict[str, Any] = dict(
        conn.execute(
            "SELECT key, value FROM user_setting WHERE user_id = %s AND key = ANY(%s)",
            (user_id, list(USER_KEYS)),
        ).fetchall()
    )
    stored["characters"] = read_characters(conn, user_id)
    return stored


def read_settings(
    conn: psycopg.Connection, user_id: int, houses: tuple[int, ...]
) -> dict[str, Any]:
    """Defaults overlaid by the user's values (spec 09 Settings keys)."""
    return usersettings.merged(stored_settings(conn, user_id), houses)


def write_settings(conn: psycopg.Connection, user_id: int, values: dict[str, Any]) -> None:
    """Store validated values, all or nothing."""
    with conn.transaction():
        for key, value in values.items():
            if key == "characters":
                write_characters(conn, user_id, value)
                continue
            conn.execute(
                "INSERT INTO user_setting (user_id, key, value, updated_at)"
                " VALUES (%s, %s, %s, now()) ON CONFLICT (user_id, key)"
                " DO UPDATE SET value = EXCLUDED.value, updated_at = now()",
                (user_id, key, Jsonb(value)),
            )
