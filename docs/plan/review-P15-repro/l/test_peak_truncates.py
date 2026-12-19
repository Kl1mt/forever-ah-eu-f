"""L-known: advisor.peak_candidates truncates a forecast price instead of rounding half up.

Run from the worktree's backend directory:
  uv run pytest /tmp/claude-0/s/086641157894/scratchpad/l/repro/test_peak_truncates.py -q
"""

from fah.strategy import advisor, fees


def test_fractional_p25_is_rounded_half_up() -> None:
    # 1234.5 copper must become 1235 (CLAUDE.md: round half up); int() gives 1234.
    fc = {"6": {"p25": 1234.5}}
    got = advisor.peak_candidates(fc, {"6": True}, None)
    assert got == [(6, fees.round_half_up(1234.5), 6 / 24)], got


def test_p25_just_under_a_copper_is_not_dropped_to_zero() -> None:
    # 0.9 copper: int() gives 0, which is then listed as a price of 0 copper.
    fc = {"6": {"p25": 0.9}}
    got = advisor.peak_candidates(fc, {"6": True}, None)
    assert got and got[0][1] >= 1, got
