"""The tuning procedure (spec 11 section 4): `fah tune`.

First pass: the default settings and every grid value, one setting changed at a time, over
the same snapshots. The best value of each setting on the tuning part is the candidate; it
stays one only if it also beats the default on the test part. Second pass: the candidates
together, and `STALE_FILL` as measured. Nothing is changed here: the tables are the basis
for a change in the code and the specs, recorded in STATUS.md."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import psycopg

from fah.backtest import runner
from fah.backtest.metrics import MIN_TRADES
from fah.strategy.personal import SIZED

COMPETITION_GRID = (1.0, 1.5, 2.0, 3.0)
MIN_ROI_GRID = {
    "conservative": (0.20, 0.25, 0.30),
    "balanced": (0.10, 0.15, 0.20),
    "aggressive": (0.05, 0.08, 0.12),
}
# Crafts are planned once for every run, with the default settings: a changed value would
# not reach them, and their trades would only add noise.
STRATEGIES = ("dip", "route", "vendor", "cycle")


@dataclass(frozen=True)
class Outcome:
    """One value of one setting, on both parts of the window."""

    name: str
    value: float
    default: bool
    tune: Mapping[str, Any]
    test: Mapping[str, Any]


def gain(total: Mapping[str, Any]) -> int:
    """What a part earned: the realized profit and the stock left at liquidation value
    against its cost. Realized profit alone would favour settings that leave the bad
    trades unsold."""
    return int(total["profit"]) + int(total["unrealized"])


@dataclass(frozen=True)
class Choice:
    name: str
    default: float
    value: float  # the default when nothing better was found
    why: str

    @property
    def change(self) -> bool:
        return self.value != self.default


def choose(outcomes: Sequence[Outcome], preliminary: bool) -> Choice:
    """The value of one setting under the rule of spec 11 section 4: the largest gain on
    the tuning part, kept only when it beats the default on the test part too, with enough
    closed trades on both. The default wins a tie."""
    base = next(o for o in outcomes if o.default)

    def keep(why: str) -> Choice:
        return Choice(base.name, base.value, base.value, why)

    if preliminary:
        return keep("under 21 days of history: nothing is tuned")
    best = max(outcomes, key=lambda o: (gain(o.tune), o.default))
    if best.default or gain(best.tune) == gain(base.tune):
        return keep("the default is the best on the tuning part")
    fewest = min(p["closed"] for o in (base, best) for p in (o.tune, o.test))
    if fewest < MIN_TRADES:
        return keep(f"{best.value:g} is better on the tuning part, but only {fewest} closed trades")
    if gain(best.test) <= gain(base.test):
        return keep(f"{best.value:g} is better on the tuning part and not on the test part")
    return Choice(base.name, base.value, best.value, "better on both parts")


def measured_fill(groups: Sequence[Mapping[str, Any]]) -> tuple[float | None, int]:
    """The mean share of an order that filled, over the orders of flips that are resold
    (dip, route, cycle), and their number. Vendor flips are left out: everybody can see
    that profit, so far fewer of their units are left an hour later."""
    mine = [g for g in groups if g["strategy"] in SIZED and g["orders"]]
    n = sum(g["orders"] for g in mine)
    return (sum(g["fill_share"] * g["orders"] for g in mine) / n if n else None), n


def choose_fill(default: float, tune_groups: Sequence[Mapping[str, Any]], prelim: bool) -> Choice:
    """`STALE_FILL` is measured, not searched: the share on the tuning part."""
    share, n = measured_fill(tune_groups)
    if share is None:
        return Choice("stale_fill", default, default, "no orders on the tuning part")
    text = f"measured {share:.2f} over {n} orders"
    if prelim:
        return Choice("stale_fill", default, default, f"{text}; under 21 days: nothing is tuned")
    if n < MIN_TRADES:
        return Choice("stale_fill", default, default, f"{text}, too few")
    return Choice("stale_fill", default, round(share, 2), text)


# -- the two passes ----------------------------------------------------------------------


def _load(conn: psycopg.Connection, run_id: int) -> tuple[dict[str, Any], Any, Any]:
    row = conn.execute(
        "SELECT metrics, lower(span), upper(span) FROM backtest_run WHERE run_id = %s", (run_id,)
    ).fetchone()
    assert row is not None
    return row[0], row[1], row[2]


def _g(copper: int) -> str:
    return f"{copper / 10000:,.2f}"


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:.0f}%"


def _line(label: str, m: Mapping[str, Any]) -> str:
    out = f"{label:<34}"
    for part in ("tune", "test"):
        t = m["parts"][part]["total"]
        out += (
            f"{t['closed']:>8}{t['open']:>6}{_pct(t['hit_rate']):>7}"
            f"{_g(t['profit']):>10}{_g(gain(t)):>10}"
        )
    return out


HEAD = (
    f"{'':<34}{'tuning part':>41}{'test part':>41}\n"
    f"{'':<34}" + f"{'closed':>8}{'open':>6}{'won':>7}{'profit g':>10}{'gain g':>10}" * 2
)


def tune(
    conn: psycopg.Connection,
    data_dir: Path,
    profile: str,
    *,
    home: int = 111,
    budget: int = runner.DEFAULT_BUDGET,
    blackwater: bool = False,
    say: Callable[[str], None] = lambda _m: None,
) -> list[Choice]:
    """Run both passes for one profile and print the tables; returns the choices."""
    base = runner.run_settings(conn, home, budget, runner.RunSpec(profile))
    grid: list[tuple[str, float, float]] = []  # setting, value, default
    for name, values in (("competition", COMPETITION_GRID), ("min_roi", MIN_ROI_GRID[profile])):
        default = float(getattr(base, name))
        grid += [(name, v, default) for v in sorted({*values, default})]
    specs = [runner.RunSpec(profile)]
    specs += [runner.RunSpec(profile, {n: v}) for n, v, d in grid if v != d]
    req = runner.Request(
        specs=tuple(specs), strategies=STRATEGIES, home=home, budget=budget, blackwater=blackwater
    )
    ids = runner.run(conn, data_dir, req, say=say)
    by_change = {next(iter(s.changed.items()), None): i for s, i in zip(specs, ids, strict=True)}
    before, start, end = _load(conn, by_change[None])
    prelim = bool(before["preliminary"])
    say(
        f"\n{profile}{', with Blackwater' if blackwater else ''}, home {home}, budget"
        f" {_g(budget)} g, {start:%Y-%m-%d %H:%M} to"
        f" {end:%Y-%m-%d %H:%M} UTC ({before['days']:.1f} days, tuning part up to"
        f" {before['split'][:10]}){', PRELIMINARY' if prelim else ''}\n"
        "gain: realized profit and the stock left at what it would fetch\n\n" + HEAD
    )
    choices = []
    for name in ("competition", "min_roi"):
        outcomes = []
        for n, v, d in grid:
            if n != name:
                continue
            m = before if v == d else _load(conn, by_change[(n, v)])[0]
            say(_line(f"{name} {v:g}{' (now)' if v == d else ''}", m))
            p = m["parts"]
            outcomes.append(Outcome(n, v, v == d, p["tune"]["total"], p["test"]["total"]))
        choices.append(choose(outcomes, prelim))
        say("")
    tune_groups = before["parts"]["tune"]["groups"]
    choices.append(choose_fill(base.stale_fill, tune_groups, prelim))
    for part in ("tune", "test"):
        for g in before["parts"][part]["groups"]:
            if g["orders"]:
                say(
                    f"filled an hour later, {part} part, {g['strategy']} {g['tier'] or '-'}:"
                    f" {_pct(g['fill_share'])} of an order ({g['orders']} orders)"
                )
    say("")
    for c in choices:
        what = f"{c.default:g} -> {c.value:g}" if c.change else f"stays {c.default:g}"
        say(f"{c.name}: {what} ({c.why})")
    changed = {c.name: c.value for c in choices if c.change}
    if changed:
        both = replace(req, specs=(runner.RunSpec(profile, changed),), start=start, end=end)
        [last] = runner.run(conn, data_dir, both, say=say)
        after = _load(conn, last)[0]
        say("\n" + HEAD)
        say(_line("before", before))
        say(_line("after, all changes", after))
        held = all(
            gain(after["parts"][p]["total"]) > gain(before["parts"][p]["total"])
            for p in ("tune", "test")
        )
        say(
            "together they are better on both parts"
            if held
            else "together they are NOT better on both parts: change nothing without a reason"
        )
    return choices
