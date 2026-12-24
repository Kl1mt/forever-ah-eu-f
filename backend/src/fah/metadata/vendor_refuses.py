"""Items no vendor takes although their data has a sell price (spec 01 section 6).

The price stays in `item.vendor_sell`, where the deposit is computed from it; nothing may
be bought or kept to be sold to a vendor. Neither the API nor Wowhead shows the state, so
an entry is added, and removed, on what a player sees in the game."""

from __future__ import annotations

VENDOR_REFUSES: dict[int, str] = {
    5530: "Blinding Powder",  # switched off after a bug, not back yet (user, 2026-12-24)
}
