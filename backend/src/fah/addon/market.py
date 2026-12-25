"""Which characters the tool can take (spec 13 section 2, "Character and market"): it knows the
EU houses of the Normal ruleset only."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

# "off": stored, but switched off until the user says that it plays there.
Market = Literal["accepted", "off", "region", "ruleset"]

NORMAL = 15  # `mode` of the Normal ruleset, as the client names it


def market(header: Mapping[str, Any]) -> Market:
    """The verdict on a session's header. The three flags decide, `mode` only without them."""
    region = header.get("region")
    if region is None:
        return "off"
    if region != "EU":
        return "region"
    flags = [header.get(flag) for flag in ("pvp", "rp", "hc")]
    if 1 in flags:
        return "ruleset"
    if None not in flags:
        return "accepted"
    mode = header.get("mode")
    if mode is None:
        return "off"
    return "accepted" if mode == NORMAL else "ruleset"
