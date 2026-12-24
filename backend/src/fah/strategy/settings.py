"""Strategy settings (spec 07 section 1). Rows in the `setting` table override defaults."""

from __future__ import annotations

import math
from dataclasses import dataclass, fields, replace
from typing import Any

from fah.strategy import fees

PROFILES: dict[str, dict[str, Any]] = {
    "conservative": {"min_roi": 0.25, "tiers": ("A",), "max_position_pct": 0.10},
    "balanced": {"min_roi": 0.15, "tiers": ("A", "B"), "max_position_pct": 0.20},
    "aggressive": {"min_roi": 0.08, "tiers": ("A", "B", "C"), "max_position_pct": 0.35},
}

TRACK_SETTING = "track_record"  # the `setting` row `fah track-record --apply` writes


def track_key(strategy: str, tier: str | None) -> str:
    return f"{strategy}:{tier or '-'}"


def track_of(value: Any, home: int, profile: str) -> tuple[tuple[str, float], ...]:
    """The factors of one home house and profile in the setting `track_record`: a factor
    per `strategy:tier`, 0 where the backtest switched it off. Anything unreadable counts
    as absent."""
    for name in (str(home), profile, "factors"):
        value = value.get(name) if isinstance(value, dict) else None
    if not isinstance(value, dict):
        return ()
    out = []
    for key, v in value.items():
        if isinstance(v, dict) and isinstance(v.get("factor"), int | float):
            out.append((str(key), 0.0 if v.get("off") else float(v["factor"])))
    return tuple(sorted(out))


@dataclass(frozen=True, slots=True)
class StrategySettings:
    profile: str = "balanced"
    min_roi: float = 0.15
    tiers: tuple[str, ...] = ("A", "B")
    max_position_pct: float = 0.20
    min_profit: int = 10_000
    vendor_min_profit: int = 2_000
    market_share: float = 0.2
    horizon_days: float = 2.0
    stale_fill: float = 0.6
    max_days_to_sell: float = 7.0
    falling_knife: float = -0.06
    undercut: int = 1
    hold_rate: float = fees.HOLD_RATE
    competition: float = fees.COMPETITION
    budget: int | None = None  # copper; None = no budget limit
    home_house: int = 111
    trade_blackwater: bool = False  # routes over, and vendor flips on, the neutral house
    track: tuple[tuple[str, float], ...] = ()  # track record per `strategy:tier` (`track_of`)

    def track_factor(self, strategy: str, tier: str) -> float:
        """The track-record factor of the confidence (spec 11 section 5); 0: the backtest
        switched this strategy and tier off."""
        return dict(self.track).get(track_key(strategy, tier), 1.0)

    @property
    def roi_bps(self) -> int:
        return math.floor(self.min_roi * 10000 + 0.5)

    @classmethod
    def for_profile(cls, profile: str, **overrides: Any) -> StrategySettings:
        return replace(cls(profile=profile, **PROFILES[profile]), **overrides)

    @classmethod
    def from_rows(cls, rows: dict[str, Any]) -> StrategySettings:
        """Build from `setting` rows: `profile` picks the defaults; any field name (lower
        or upper case) overrides one value."""
        rows = dict(rows)
        if "risk_profile" in rows:  # the Settings page's key (fah.api.usersettings)
            rows.setdefault("profile", rows.pop("risk_profile"))
        if rows.get("budget") == 0:  # 0 = not set: no budget limit
            rows["budget"] = None
        profile = str(rows.get("profile", "balanced"))
        if profile not in PROFILES:
            profile = "balanced"
        names = {f.name for f in fields(cls)} - {"profile", "track"}
        over: dict[str, Any] = {}
        for key, value in rows.items():
            k = key.lower()
            if k not in names or (value is None and k != "budget"):
                continue
            if k == "tiers":
                value = tuple(str(t) for t in value)
            elif k in {"min_profit", "vendor_min_profit", "undercut", "home_house"}:
                value = int(value)
            elif k == "trade_blackwater":
                value = value is True
            elif k == "budget":
                value = None if value is None else int(value)
            else:
                value = float(value)
            over[k] = value
        home = over.get("home_house", cls().home_house)
        track = track_of(rows.get(TRACK_SETTING), home, profile)
        return cls.for_profile(profile, track=track, **over)
