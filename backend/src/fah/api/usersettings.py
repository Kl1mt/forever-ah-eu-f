"""User settings kept in the `setting` table (spec 02 section 5, spec 09 Settings page).

Pure validation here; the routes read and write the table. Later phases add keys
(professions in P09, Discord webhook in P11) by extending `DEFAULTS` and `validate_value`.
"""

from __future__ import annotations

import contextlib
from datetime import date
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError, available_timezones

RISK_PROFILES = ("conservative", "balanced", "aggressive")
MAX_BUDGET = 10**15  # copper; far above the gold cap, guards against nonsense input

DEFAULTS: dict[str, Any] = {
    "home_house": 111,
    "budget": 0,
    "risk_profile": "balanced",
    "trade_blackwater": False,  # plans that buy or sell on Blackwater (spec 07 section 4)
    "time_zone": "Europe/Berlin",
    # [{"name", "house_id", "professions": [{"id": profession_id, "skill": 1..300 or null}]}]
    # (P09); crafting on a house uses the union of the professions (`professions_of`) of those
    # who can trade there (`crafters`)
    "characters": [],
    "allow_subcraft": True,  # make reagents from sub-recipes when cheaper (spec 08)
    "cooldowns_ready": False,  # also sub-craft through cooldown recipes, up to their cap
    # P11 alerts (spec 09 section 4); times are in the user's `time_zone`
    "quiet_hours": None,  # {"start": "HH:MM", "end": "HH:MM"}: user rules wait
    "briefing_times": ["18:00"],  # the daily plan message
    "digest": False,  # one message of new opportunities after each home-house snapshot
    "digest_min_profit": 10_000,  # copper (conservative profit)
    "digest_min_confidence": 0.6,
    "discord": True,  # my alerts also go to my Discord channel (if the admin set one up)
    # P12: the setup wizard and the "getting started" card (fah.api.onboarding)
    "onboarding": {"wizard_done": False, "dismissed": False, "confirmed": [], "seen_news": None},
    # P14 saved views of the Market and Flips pages: per page a list of
    # {"name", "query": the page's URL query (filters and sort), "hidden": [column ids]}
    "views": {"market": [], "flips": []},
}
ALERT_KEYS = (
    "quiet_hours",
    "briefing_times",
    "digest",
    "digest_min_profit",
    "digest_min_confidence",
    "discord",
)
# Steps of the "getting started" list a user can confirm by hand: those whose setting has
# a default (the house, the profile) or that leave no trace in the data (reading the plan).
CONFIRMABLE_STEPS = ("house", "risk_profile", "notifications", "plan")
MAX_BRIEFINGS = 4
MAX_SKILL = 300
MAX_CHARACTERS = 50
MAX_NAME = 40
VIEW_PAGES = ("market", "flips")
MAX_VIEWS = 12  # per page
MAX_VIEW_QUERY = 400
MAX_VIEW_COLUMNS = 40


class SettingError(ValueError):
    pass


def validate_value(key: str, value: Any, houses: tuple[int, ...]) -> Any:
    """Return the value to store, or raise `SettingError` with a message for the user."""
    if key not in DEFAULTS:
        raise SettingError(f"unknown setting {key!r}")
    if key == "home_house":
        if not isinstance(value, int) or isinstance(value, bool) or value not in houses:
            raise SettingError(f"home_house must be one of {', '.join(map(str, houses))}")
        return value
    if key == "budget":
        if not isinstance(value, int) or isinstance(value, bool):
            raise SettingError("budget must be an integer number of copper")
        if not 0 <= value <= MAX_BUDGET:
            raise SettingError("budget must be between 0 and 10^15 copper")
        return value
    if key == "risk_profile":
        if value not in RISK_PROFILES:
            raise SettingError(f"risk_profile must be one of {', '.join(RISK_PROFILES)}")
        return value
    if key == "characters":
        return _characters(value, houses)
    if key in ALERT_KEYS:
        return _alert_value(key, value)
    if key == "onboarding":
        return _onboarding(value)
    if key == "views":
        return _views(value)
    if key in ("allow_subcraft", "cooldowns_ready", "trade_blackwater"):
        if not isinstance(value, bool):
            raise SettingError(f"{key} must be true or false")
        return value
    if key == "time_zone":
        if not isinstance(value, str) or value not in _zones():
            raise SettingError("time_zone must be an IANA time zone name, e.g. Europe/Berlin")
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:  # pragma: no cover - listed zones load
            raise SettingError(f"unknown time zone {value!r}") from exc
        return value
    raise SettingError(f"unknown setting {key!r}")  # pragma: no cover


def _characters(value: Any, houses: tuple[int, ...]) -> list[dict[str, Any]]:
    msg = (
        "characters must be a list of {name, house_id, professions} with a name of 1 to"
        f" {MAX_NAME} characters, unique, and house_id one of {', '.join(map(str, houses))}"
    )
    if not isinstance(value, list) or len(value) > MAX_CHARACTERS:
        raise SettingError(msg)
    out: list[dict[str, Any]] = []
    names: set[str] = set()
    for c in value:
        if not isinstance(c, dict) or set(c) - {"name", "house_id", "professions"}:
            raise SettingError(msg)
        name, house = c.get("name"), c.get("house_id")
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= MAX_NAME:
            raise SettingError(msg)
        name = name.strip()
        if name.casefold() in names:
            raise SettingError(msg)
        names.add(name.casefold())
        if not isinstance(house, int) or isinstance(house, bool) or house not in houses:
            raise SettingError(msg)
        out.append(
            {"name": name, "house_id": house, "professions": _professions(c.get("professions", []))}
        )
    return out


def _views(value: Any) -> dict[str, list[dict[str, Any]]]:
    """`{market: [...], flips: [...]}`; each view is `{name, query, hidden}`: a name of 1
    to 40 characters (unique per page, case ignored), the page's URL query string and the
    ids of the hidden columns. The query is stored as text and only ever read back by the
    page that wrote it."""
    msg = (
        f"views must be an object with {' and '.join(VIEW_PAGES)}, each a list of up to"
        f" {MAX_VIEWS} {{name, query, hidden}} with a unique name of 1 to {MAX_NAME} characters"
    )
    if not isinstance(value, dict) or set(value) - set(VIEW_PAGES):
        raise SettingError(msg)
    out: dict[str, list[dict[str, Any]]] = {}
    for page in VIEW_PAGES:
        views = value.get(page, [])
        if not isinstance(views, list) or len(views) > MAX_VIEWS:
            raise SettingError(msg)
        names: set[str] = set()
        out[page] = []
        for v in views:
            if not isinstance(v, dict) or set(v) != {"name", "query", "hidden"}:
                raise SettingError(msg)
            name, query, hidden = v["name"], v["query"], v["hidden"]
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= MAX_NAME:
                raise SettingError(msg)
            name = name.strip()
            if name.casefold() in names:
                raise SettingError(msg)
            names.add(name.casefold())
            if not isinstance(query, str) or len(query) > MAX_VIEW_QUERY:
                raise SettingError(f"a view's query is text of up to {MAX_VIEW_QUERY} characters")
            if (
                not isinstance(hidden, list)
                or len(hidden) > MAX_VIEW_COLUMNS
                or any(not isinstance(c, str) or not 1 <= len(c) <= MAX_NAME for c in hidden)
            ):
                raise SettingError("a view's hidden columns are a list of column ids")
            out[page].append({"name": name, "query": query, "hidden": sorted(set(hidden))})
    return out


def _hhmm(value: Any) -> str:
    if not isinstance(value, str) or len(value) != 5 or value[2] != ":":
        raise SettingError("times must be HH:MM, e.g. 07:30")
    try:
        h, m = int(value[:2]), int(value[3:])
    except ValueError as exc:
        raise SettingError("times must be HH:MM, e.g. 07:30") from exc
    if not (0 <= h < 24 and 0 <= m < 60):
        raise SettingError("times must be HH:MM, e.g. 07:30")
    return value


def _alert_value(key: str, value: Any) -> Any:
    if key in ("digest", "discord"):
        if not isinstance(value, bool):
            raise SettingError(f"{key} must be true or false")
        return value
    if key == "quiet_hours":
        if value is None:
            return None
        if not isinstance(value, dict) or set(value) != {"start", "end"}:
            raise SettingError("quiet_hours must be null or {start, end} as HH:MM")
        return {"start": _hhmm(value["start"]), "end": _hhmm(value["end"])}
    if key == "briefing_times":
        if not isinstance(value, list) or len(value) > MAX_BRIEFINGS:
            raise SettingError(f"briefing_times must be a list of up to {MAX_BRIEFINGS} HH:MM")
        return sorted({_hhmm(v) for v in value})
    if key == "digest_min_profit":
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= MAX_BUDGET:
            raise SettingError("digest_min_profit must be an integer number of copper")
        return value
    if not isinstance(value, int | float) or isinstance(value, bool) or not 0 <= value <= 1:
        raise SettingError("digest_min_confidence must be a number from 0 to 1")
    return float(value)


def _onboarding(value: Any) -> dict[str, Any]:
    """`{wizard_done, dismissed, confirmed, seen_news}`: two booleans, a list of
    `CONFIRMABLE_STEPS`, and the date (YYYY-MM-DD) of the newest "what's new" entry the
    user has opened, or null."""
    keys = set(DEFAULTS["onboarding"])
    if not isinstance(value, dict) or set(value) != keys:
        raise SettingError(f"onboarding must be an object with {', '.join(sorted(keys))}")
    for key in ("wizard_done", "dismissed"):
        if not isinstance(value[key], bool):
            raise SettingError(f"onboarding.{key} must be true or false")
    confirmed = value["confirmed"]
    if not isinstance(confirmed, list) or any(c not in CONFIRMABLE_STEPS for c in confirmed):
        raise SettingError(f"onboarding.confirmed takes: {', '.join(CONFIRMABLE_STEPS)}")
    seen = value["seen_news"]
    if seen is not None:
        try:
            ok = isinstance(seen, str) and len(seen) == 10 and bool(date.fromisoformat(seen))
        except ValueError:
            ok = False
        if not ok:
            raise SettingError("onboarding.seen_news must be null or a date YYYY-MM-DD")
    return {
        "wizard_done": value["wizard_done"],
        "dismissed": value["dismissed"],
        "confirmed": [c for c in CONFIRMABLE_STEPS if c in confirmed],
        "seen_news": seen,
    }


def crafters(characters: Any, house: int, neutral: int | None) -> list[dict[str, Any]]:
    """The characters whose goods reach the auction house `house` (spec 08 section 2): those
    entered for it or for the `neutral` one, where both factions trade; on that one all."""
    return [
        c
        for c in (characters if isinstance(characters, list) else [])
        if isinstance(c, dict) and (house == neutral or c.get("house_id") in (house, neutral))
    ]


def professions_of(characters: Any) -> list[dict[str, Any]]:
    """The union of the characters' professions, the highest skill per profession (a
    skill beats none)."""
    best: dict[int, int | None] = {}
    for c in characters if isinstance(characters, list) else []:
        for p in c.get("professions") or [] if isinstance(c, dict) else []:
            if not isinstance(p, dict) or not isinstance(p.get("id"), int):
                continue
            pid, skill = int(p["id"]), p.get("skill")
            skill = skill if isinstance(skill, int) and not isinstance(skill, bool) else None
            old = best.get(pid)
            best[pid] = skill if old is None or (skill is not None and skill > old) else old
    return [{"id": k, "skill": best[k]} for k in sorted(best)]


def _professions(value: Any) -> list[dict[str, Any]]:
    msg = "professions must be a list of {id, skill} with skill 1 to 300 or null"
    if not isinstance(value, list) or len(value) > 20:
        raise SettingError(msg)
    out: dict[int, dict[str, Any]] = {}
    for p in value:
        if not isinstance(p, dict) or set(p) - {"id", "skill"}:
            raise SettingError(msg)
        pid, skill = p.get("id"), p.get("skill")
        if not isinstance(pid, int) or isinstance(pid, bool) or not 0 < pid < 2**31:
            raise SettingError(msg)  # the column is an INT (P15 h1-4)
        if skill is not None and (
            not isinstance(skill, int) or isinstance(skill, bool) or not 1 <= skill <= MAX_SKILL
        ):
            raise SettingError(msg)
        out[pid] = {"id": pid, "skill": skill}
    return [out[k] for k in sorted(out)]


def validate_update(body: Any, houses: tuple[int, ...]) -> dict[str, Any]:
    if not isinstance(body, dict) or not body:
        raise SettingError("body must be a JSON object with at least one setting")
    return {k: validate_value(k, v, houses) for k, v in body.items()}


def merged(stored: dict[str, Any], houses: tuple[int, ...]) -> dict[str, Any]:
    """Defaults overlaid by stored values. A stored value that no longer validates (for
    example a house removed from FAH_HOUSES) falls back to the default."""
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in DEFAULTS.items()}
    for key, value in stored.items():
        if key in DEFAULTS:
            with contextlib.suppress(SettingError):
                out[key] = validate_value(key, value, houses)
    return out


_ZONES: frozenset[str] | None = None


def _zones() -> frozenset[str]:
    global _ZONES
    if _ZONES is None:
        _ZONES = frozenset(available_timezones())
    return _ZONES
