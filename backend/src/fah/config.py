"""Typed settings from the environment and an optional `.env` file.

Environment variables win over `.env`. Every variable is documented in
`deploy/env.example`; keep both in step.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

# The in-game addon beside `backend/` in the repository. The backend image installs this
# package somewhere else and sets ADDON_DIR (deploy/Dockerfile.backend).
ADDON_DIR = Path(__file__).resolve().parents[3] / "addon"


class ConfigError(ValueError):
    """A setting is missing or malformed."""


class Secret:
    """A string that never shows its value in repr, str or logs."""

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        self._value = value

    def get(self) -> str:
        return self._value

    def __bool__(self) -> bool:
        return bool(self._value)

    def __repr__(self) -> str:
        return "Secret('**********')" if self._value else "Secret('')"

    __str__ = __repr__

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Secret) and other._value == self._value

    def __hash__(self) -> int:
        return hash(self._value)


def parse_env_file(path: Path) -> dict[str, str]:
    """Parse KEY=VALUE lines. Blank lines and `#` comments are skipped; one pair of
    surrounding single or double quotes is removed from the value."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not key.isidentifier():
            raise ConfigError(f"{path}:{lineno}: expected KEY=VALUE")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key] = value
    return values


def database_url_problem(url: str) -> str | None:
    """Why libpq cannot parse `url`, or None when it can. Only the fixed text before
    the first quote of libpq's message is returned: the quoted part is the piece of
    the URL it could not read, often the password, and must not reach a log."""
    from psycopg import ProgrammingError, conninfo

    try:
        conninfo.conninfo_to_dict(url)
    except ProgrammingError as exc:
        reason = str(exc).split('"', 1)[0].strip(" :\n").removesuffix(" in")
        return reason or "not a connection string"
    return None


def _int(env: dict[str, str], key: str, default: int, minimum: int = 0) -> int:
    raw = env.get(key, "")
    if raw == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{key} must be an integer, got {raw!r}") from exc
    if value < minimum:
        raise ConfigError(f"{key} must be >= {minimum}, got {value}")
    return value


def _int_list(env: dict[str, str], key: str, default: tuple[int, ...]) -> tuple[int, ...]:
    raw = env.get(key, "")
    if raw.strip() == "":
        return default
    try:
        values = tuple(int(part) for part in raw.split(",") if part.strip())
    except ValueError as exc:
        raise ConfigError(f"{key} must be a comma-separated list of integers") from exc
    if not values or min(values) < 1 or len(set(values)) != len(values):
        raise ConfigError(f"{key} must name at least one id, each positive and once, got {raw!r}")
    return values


def _bool(env: dict[str, str], key: str, default: bool) -> bool:
    raw = env.get(key, "").strip().lower()
    if raw == "":
        return default
    if raw in {"1", "true", "yes", "on"}:
        return True
    if raw in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{key} must be true or false, got {raw!r}")


@dataclass(frozen=True)
class Settings:
    blizzard_client_id: str = ""
    blizzard_client_secret: Secret = field(default_factory=lambda: Secret(""))
    blizzard_region: str = "eu"
    ruleset_id: int = 2
    houses: tuple[int, ...] = (111, 114, 117)
    database_url: Secret = field(default_factory=lambda: Secret(""))
    data_dir: Path = Path("data")
    addon_dir: Path = ADDON_DIR  # holds ForeverAHTrader/, offered as a download (spec 12)
    hourly_retention_days: int = 70
    raw_retention_days: int = 14
    log_level: str = "INFO"
    app_password_hash: Secret = field(default_factory=lambda: Secret(""))
    session_secret: Secret = field(default_factory=lambda: Secret(""))
    admin_username: str = "admin"
    cookie_secure: bool = True
    serve_icons: bool = False
    # Discord (spec 09 section 4): the admins' channel for the built-in alerts, and one
    # channel per user, keyed by the login name in lower case. All optional.
    discord_admin_webhook_url: Secret = field(default_factory=lambda: Secret(""))
    discord_user_webhooks: Mapping[str, Secret] = field(default_factory=dict)
    discord_legacy_webhook: bool = False  # DISCORD_WEBHOOK_URL is still set (not used)
    app_url: str = ""  # P11: the app's address for links in Discord messages
    alert_timer: bool = True  # P11: the api's five-minute built-in alert timer

    def require_blizzard(self) -> None:
        if not self.blizzard_client_id or not self.blizzard_client_secret:
            raise ConfigError("BLIZZARD_CLIENT_ID and BLIZZARD_CLIENT_SECRET must be set")

    def require_database(self) -> None:
        if not self.database_url:
            raise ConfigError("DATABASE_URL must be set")
        problem = database_url_problem(self.database_url.get())
        if problem is not None:
            raise ConfigError(
                f"DATABASE_URL cannot be parsed: {problem}. The value is not shown;"
                " percent-encode special characters in its password (% as %25, a space as %20)"
            )

    def user_webhook(self, username: str) -> Secret | None:
        """The Discord webhook of an account, found the way the login finds the account
        (the case of the name does not matter); None: no channel for it."""
        return self.discord_user_webhooks.get(username.lower())

    def discord_notice(self) -> str | None:
        """What to tell the admin at start about the Discord settings, or None.
        `DISCORD_WEBHOOK_URL` (one channel for everything, until P15) is no longer
        used: when it is the only one set, nothing reaches Discord any more."""
        if not self.discord_legacy_webhook:
            return None
        if self.discord_admin_webhook_url or self.discord_user_webhooks:
            return None
        return (
            "DISCORD_WEBHOOK_URL is set but no longer used: no message goes to it. Set"
            " DISCORD_ADMIN_WEBHOOK_URL (the admins' channel for system alerts) and"
            " DISCORD_USER_WEBHOOKS (one channel per user: login=webhook, comma-separated)"
            " in .env, then remove DISCORD_WEBHOOK_URL. Until then alerts show in the app"
            " only."
        )

    def require_api(self) -> None:
        # APP_PASSWORD_HASH is optional since P09B: it only bootstraps the admin account.
        if not self.session_secret:
            raise ConfigError("SESSION_SECRET must be set (fah set-password --session-secret)")
        if len(self.session_secret.get()) < 32:
            raise ConfigError("SESSION_SECRET must be at least 32 characters")


def load_settings(environ: dict[str, str] | None = None, env_file: Path | None = None) -> Settings:
    """Build settings from `.env` (default: `FAH_ENV_FILE` or `./.env`) overlaid by
    the process environment."""
    process_env = dict(os.environ) if environ is None else dict(environ)
    path = env_file or Path(process_env.get("FAH_ENV_FILE", ".env"))
    env = parse_env_file(path)
    env.update({k: v for k, v in process_env.items() if v != ""})

    region = env.get("BLIZZARD_REGION", "eu").strip().lower()
    if region not in {"eu", "us", "kr", "tw"}:
        raise ConfigError(f"BLIZZARD_REGION must be eu, us, kr or tw, got {region!r}")
    log_level = env.get("LOG_LEVEL", "INFO").strip().upper()
    if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
        raise ConfigError(f"LOG_LEVEL must be DEBUG, INFO, WARNING or ERROR, got {log_level!r}")

    return Settings(
        blizzard_client_id=env.get("BLIZZARD_CLIENT_ID", "").strip(),
        blizzard_client_secret=Secret(env.get("BLIZZARD_CLIENT_SECRET", "").strip()),
        blizzard_region=region,
        ruleset_id=_int(env, "FAH_RULESET_ID", 2, minimum=1),
        houses=_int_list(env, "FAH_HOUSES", (111, 114, 117)),
        database_url=Secret(env.get("DATABASE_URL", "").strip()),
        data_dir=Path(env.get("DATA_DIR", "data")),
        addon_dir=Path(env.get("ADDON_DIR") or ADDON_DIR),
        hourly_retention_days=_int(env, "HOURLY_RETENTION_DAYS", 70, minimum=1),
        raw_retention_days=_int(env, "RAW_RETENTION_DAYS", 14, minimum=1),
        log_level=log_level,
        app_password_hash=Secret(env.get("APP_PASSWORD_HASH", "").strip()),
        session_secret=Secret(env.get("SESSION_SECRET", "").strip()),
        admin_username=env.get("ADMIN_USERNAME", "admin").strip() or "admin",
        cookie_secure=_bool(env, "COOKIE_SECURE", True),
        serve_icons=_bool(env, "SERVE_ICONS", False),
        discord_admin_webhook_url=Secret(
            _webhook(env.get("DISCORD_ADMIN_WEBHOOK_URL", ""), "DISCORD_ADMIN_WEBHOOK_URL")
        ),
        discord_user_webhooks=_user_webhooks(env.get("DISCORD_USER_WEBHOOKS", "")),
        discord_legacy_webhook=bool(env.get("DISCORD_WEBHOOK_URL", "").strip()),
        app_url=env.get("APP_URL", "").strip().rstrip("/"),
        alert_timer=_bool(env, "ALERT_TIMER", True),
    )


WEBHOOK_PREFIXES = (
    "https://discord.com/api/webhooks/",
    "https://discordapp.com/api/webhooks/",
    "https://ptb.discord.com/api/webhooks/",
    "https://canary.discord.com/api/webhooks/",
)


def _webhook(value: str, what: str) -> str:
    """A Discord webhook URL, checked by its prefix only. `what` names it in the error;
    the value is never shown."""
    value = value.strip()
    if value and not value.startswith(WEBHOOK_PREFIXES):
        raise ConfigError(f"{what} must start with https://discord.com/api/webhooks/")
    return value


# What a login name may hold: the same pattern as `fah.db.users.USERNAME_RE` (a test
# holds the two together).
LOGIN_NAME = re.compile(r"\A[A-Za-z0-9_.-]{1,32}\Z")


def _user_webhooks(raw: str) -> dict[str, Secret]:
    """`DISCORD_USER_WEBHOOKS`: `login=webhook` pairs separated by commas, one channel
    per user. Keyed by the login name in lower case, as the login matches names. No
    error shows a piece of the value that could be a webhook."""
    out: dict[str, Secret] = {}
    for part in raw.split(","):
        if not part.strip():
            continue
        name, sep, url = part.partition("=")
        name = name.strip()
        if not sep or not LOGIN_NAME.match(name):
            raise ConfigError(
                "DISCORD_USER_WEBHOOKS must be login=webhook pairs separated by commas,"
                " for example alice=https://discord.com/api/webhooks/...,bob=https://..."
                " (a login name holds letters, digits, _ . and -)"
            )
        if name.lower() in out:
            raise ConfigError(f"DISCORD_USER_WEBHOOKS names {name} twice")
        url = _webhook(url, f"DISCORD_USER_WEBHOOKS: the webhook of {name}")
        if not url:
            raise ConfigError(f"DISCORD_USER_WEBHOOKS: {name} has no webhook")
        out[name.lower()] = Secret(url)
    return out
