"""P18: which characters the tool can take (spec 13 section 2, "Character and market")."""

from __future__ import annotations

from typing import Any

import pytest

from fah.addon.market import market

OFF = {"pvp": 0, "rp": 0, "hc": 0}
UNREADABLE: dict[str, int] = {}


@pytest.mark.parametrize(
    ("region", "flags", "mode", "verdict"),
    [
        ("EU", OFF, 15, "accepted"),
        ("EU", OFF, None, "accepted"),
        ("EU", UNREADABLE, 15, "accepted"),
        ("EU", OFF | {"pvp": 1}, 14, "ruleset"),
        ("EU", OFF | {"hc": 1}, 15, "ruleset"),
        ("US", OFF, 15, "region"),
        ("EU", UNREADABLE, None, "off"),
        (None, OFF, 15, "off"),
    ],
)
def test_the_table_of_the_spec(
    region: str | None, flags: dict[str, int], mode: int | None, verdict: str
) -> None:
    given: dict[str, Any] = {"region": region, "mode": mode} | flags
    assert market({name: value for name, value in given.items() if value is not None}) == verdict


@pytest.mark.parametrize(
    ("header", "verdict"),
    [
        (OFF | {"mode": 14}, "accepted"),  # all off: whatever `mode` says
        (OFF | {"rp": 1}, "ruleset"),
        ({"mode": 14}, "ruleset"),
        # one flag that is not readable is enough for `mode` to decide, ...
        ({"pvp": 0, "rp": 0, "mode": 14}, "ruleset"),
        ({"pvp": 0, "rp": 0}, "off"),
        # ... but not against one that is on
        ({"hc": 1, "mode": 15}, "ruleset"),
    ],
)
def test_the_flags_decide_and_the_mode_only_without_them(
    header: dict[str, int], verdict: str
) -> None:
    assert market({"region": "EU", **header}) == verdict


def test_a_client_that_does_not_tell_the_region_is_never_refused() -> None:
    assert market({"pvp": 1, "mode": 14}) == "off"
    assert market({}) == "off"
