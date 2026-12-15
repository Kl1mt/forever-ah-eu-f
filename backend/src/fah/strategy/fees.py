"""Auction house cut (spec 05 section 1). P08 adds deposits and break-even prices."""

from __future__ import annotations


def cut(total: int, cut_bps: int) -> int:
    """The house's cut of one sale's total, floored."""
    return total * cut_bps // 10000


def proceeds(total: int, cut_bps: int) -> int:
    """What the seller receives for one sale's total."""
    return total - cut(total, cut_bps)
