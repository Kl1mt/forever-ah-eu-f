"""`fah backtest`: replays the recorded window for one or more settings and stores the
runs (spec 11). One pass over the market serves every run, so three profiles cost little
more than one.

Resumable: the state of all runs is saved at every realm day under
`data/state/backtest/`; the same command continues from there. Between snapshots it waits
while the worker processes a snapshot, so the collector always comes first."""

from __future__ import annotations

import logging
import pickle
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb
from psycopg.types.range import Range

from fah.analytics.series import realm_day
from fah.backtest import metrics
from fah.backtest.decide import STRATEGIES, Advisor
from fah.backtest.market import RecordedMarket
from fah.backtest.sim import SimConfig, SimState, Simulator
from fah.backtest.track import SIM_VERSION
from fah.collector import archive
from fah.collector.archive import atomic_write
from fah.pipeline.run import PIPELINE_VERSION
from fah.strategy.craft_job import CraftSettings, load_craft_settings
from fah.strategy.generate import profile_settings
from fah.strategy.settings import PROFILES, StrategySettings

log = logging.getLogger(__name__)

LOCK = 0x62746573  # advisory lock: one backtest at a time
STATE_VERSION = 4  # raise when the saved state's classes change
DEFAULT_BUDGET = 1_000_000  # 100 g
# The worker's jobs a backtest makes room for; an older 'running' row is a crashed job.
BUSY_JOBS = (
    "poll", "pipeline", "stats", "opportunities", "crafting", "rates", "rollup", "alerts",
    "maintenance", "backup", "model_quality",
)  # fmt: skip
BUSY_MAX_AGE = timedelta(minutes=30)
WAIT_SECONDS = 3.0


@dataclass(frozen=True)
class RunSpec:
    """One simulated user: a risk profile, and settings that differ from it (tuning)."""

    profile: str
    changed: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Request:
    """What was asked for. `start`, `end` None: as far as the archive reaches."""

    specs: tuple[RunSpec, ...]
    strategies: tuple[str, ...] = STRATEGIES
    home: int = 111
    budget: int = DEFAULT_BUDGET
    start: datetime | None = None
    end: datetime | None = None
    certain_only: bool = False  # postings sell only from certain sales
    crafting: CraftSettings | None = None  # a user's professions; None: every recipe
    blackwater: bool = False  # as the setting `trade_blackwater`

    def key(self) -> dict[str, Any]:
        return {**asdict(self), "pipeline": PIPELINE_VERSION, "state": STATE_VERSION}


@dataclass
class Checkpoint:
    key: dict[str, Any]
    window: tuple[datetime, datetime]
    run_ids: list[int]
    done: datetime  # the last snapshot simulated
    states: list[SimState]


def checkpoint_path(data_dir: Path) -> Path:
    return data_dir / "state" / "backtest" / "checkpoint.pickle"


def save_checkpoint(path: Path, c: Checkpoint) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    def write(tmp: Path) -> None:
        tmp.write_bytes(pickle.dumps(c))

    atomic_write(path, write)


def load_checkpoint(path: Path, key: dict[str, Any]) -> Checkpoint | None:
    """The saved state of the same request, else None."""
    if not path.is_file():
        return None
    try:
        c = pickle.loads(path.read_bytes())  # noqa: S301  (our own file)
    except Exception:
        log.exception("the saved state %s is unreadable; starting again", path)
        return None
    return c if isinstance(c, Checkpoint) and c.key == key else None


def wait_for_worker(conn: psycopg.Connection, sleep: Callable[[float], None] = time.sleep) -> float:
    """Wait while one of the worker's jobs runs; returns the seconds waited."""
    waited = 0.0
    while conn.execute(
        "SELECT 1 FROM job_run WHERE status = 'running' AND job = ANY(%s)"
        " AND started_at > now() - %s LIMIT 1",
        (list(BUSY_JOBS), BUSY_MAX_AGE),
    ).fetchone():
        sleep(WAIT_SECONDS)
        waited += WAIT_SECONDS
    return waited


def archive_window(data_dir: Path, home: int) -> tuple[datetime, datetime]:
    snaps = archive.list_snapshots(archive.archive_root(data_dir), "norm", home, "commodities")
    if not snaps:
        raise ValueError(f"no archived snapshots of house {home}")
    return snaps[0].ts, snaps[-1].ts


def user_crafting(conn: psycopg.Connection, username: str | None, home: int) -> CraftSettings:
    """The professions of a user's characters who craft for the house `home`; no name: of the
    only user who entered any.
    Sub-crafts through cooldown recipes stay off: their cooldowns are not simulated."""
    rows = conn.execute(
        "SELECT DISTINCT u.user_id FROM app_user u JOIN character c USING (user_id)"
        " JOIN character_profession p USING (character_id)"
        " WHERE %s::text IS NULL OR lower(u.username) = lower(%s)",
        (username, username),
    ).fetchall()
    if len(rows) != 1:
        raise ValueError(
            "several users entered professions; name one: --user NAME"
            if rows
            else "no such user with professions entered"
        )
    return replace(load_craft_settings(conn, int(rows[0][0]), home), cooldowns_ready=False)


def run_settings(
    conn: psycopg.Connection, home: int, budget: int, spec: RunSpec
) -> StrategySettings:
    if spec.profile not in PROFILES:
        raise ValueError(f"unknown profile {spec.profile}")
    # no track record: a run measures every strategy, the ones switched off included, and
    # its result must not depend on the results of runs before it
    s = replace(profile_settings(conn, home)[spec.profile], budget=budget, track=())
    unknown = [k for k in spec.changed if type(getattr(s, k, None)) not in (int, float)]
    if unknown:
        raise ValueError(f"unknown setting {', '.join(unknown)}")
    return replace(s, **spec.changed)  # type: ignore[arg-type]


def run(
    conn: psycopg.Connection,
    data_dir: Path,
    req: Request,
    *,
    fresh: bool = False,
    say: Callable[[str], None] = lambda _m: None,
) -> list[int]:
    """Simulate every spec of the request; returns the run ids. `fresh` drops the saved
    state of an interrupted run."""
    if not req.specs:
        raise ValueError("no profile given")
    row = conn.execute("SELECT pg_try_advisory_lock(%s)", (LOCK,)).fetchone()
    if not row or not row[0]:
        raise RuntimeError("another backtest is running")
    try:
        return _run(conn, data_dir, req, fresh, say)
    finally:
        conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))


def _run(
    conn: psycopg.Connection,
    data_dir: Path,
    req: Request,
    fresh: bool,
    say: Callable[[str], None],
) -> list[int]:
    t0 = time.monotonic()
    path = checkpoint_path(data_dir)
    saved = None if fresh else load_checkpoint(path, req.key())
    if saved is not None:
        found = conn.execute(
            "SELECT count(*) FROM backtest_run WHERE run_id = ANY(%s) AND status = 'running'",
            (saved.run_ids,),
        ).fetchone()
        if not found or found[0] != len(saved.run_ids):
            saved = None
    settings = [run_settings(conn, req.home, req.budget, s) for s in req.specs]
    if saved is not None:
        start, end = saved.window
        say(f"continuing after {saved.done:%Y-%m-%d %H:%M} UTC")
    else:
        first, last = archive_window(data_dir, req.home)
        start, end = max(req.start or first, first), min(req.end or last, last)
        if start >= end:
            raise ValueError("the window holds no recorded snapshots")
    # rows of runs that died and will not be continued
    conn.execute(
        "UPDATE backtest_run SET status = 'failed', finished_at = now()"
        " WHERE status = 'running' AND NOT run_id = ANY(%s)",
        (saved.run_ids if saved else [],),
    )
    waited = wait_for_worker(conn)
    market = RecordedMarket(
        conn,
        data_dir,
        home=req.home,
        start=start,
        end=end,
        crafting="craft" in req.strategies,
        certain_only=req.certain_only,
        craft_settings=req.crafting,
        trade_blackwater=req.blackwater,
    )
    say(
        f"{len(market.clock)} snapshots, {market.clock[0]:%Y-%m-%d %H:%M} to"
        f" {market.clock[-1]:%Y-%m-%d %H:%M} UTC, {len(market.universe)} items,"
        f" {len(req.specs)} runs"
    )
    config = SimConfig(
        budget=req.budget,
        houses=market.houses,
        vendor_sell={s: i.vendor_sell for s, i in market.items.items()},
        commodity=market.commodity,
    )
    advisors = [
        Advisor(
            s, bw=market.bw, items=market.items, strategies=req.strategies,
            base_sku=market.base_sku,
        )
        for s in settings
    ]  # fmt: skip
    states: Sequence[SimState | None] = saved.states if saved else [None] * len(settings)
    sims = [
        Simulator(config, a.decide, a.reprice, st) for a, st in zip(advisors, states, strict=True)
    ]
    run_ids = saved.run_ids if saved else _start_runs(conn, req, start, end)
    day: date | None = None
    done = saved.done if saved else None
    for step in market.steps(after=done):
        today = realm_day(step.view.ts)
        if today != day:
            if day is not None and done is not None:
                save_checkpoint(
                    path,
                    Checkpoint(req.key(), (start, end), run_ids, done, [s.state for s in sims]),
                )
            say(f"{today}  {time.monotonic() - t0:.0f} s, {waited:.0f} s of it waiting")
            day = today
        waited += wait_for_worker(conn)
        for a, sim in zip(advisors, sims, strict=True):
            a.market = step
            sim.step(step.view)
        done = step.view.ts
    seconds = time.monotonic() - t0
    for run_id, sim in zip(run_ids, sims, strict=True):
        _finish(conn, run_id, sim, start, end, req.budget, seconds, len(market.universe))
    path.unlink(missing_ok=True)
    return run_ids


def _start_runs(
    conn: psycopg.Connection, req: Request, start: datetime, end: datetime
) -> list[int]:
    ids = []
    for spec in req.specs:
        params = {
            "profile": spec.profile,
            "changed": spec.changed,
            "strategies": list(req.strategies),
            "home": req.home,
            "budget": req.budget,
            "certain_only": req.certain_only,
            "own_recipes": req.crafting is not None,
            "blackwater": req.blackwater,
            "simulator": SIM_VERSION,
        }
        row = conn.execute(
            "INSERT INTO backtest_run (params, span, pipeline_version) VALUES (%s, %s, %s)"
            " RETURNING run_id",
            (Jsonb(params), Range(start, end, "[]"), PIPELINE_VERSION),
        ).fetchone()
        assert row is not None
        ids.append(int(row[0]))
    return ids


TRADE_COLUMNS = (
    "run_id", "trade_no", "strategy", "tier", "sku_id", "buy_house", "house_id", "decided",
    "opened", "closed", "planned_qty", "qty", "sold_qty", "cost", "proceeds", "fees", "profit",
    "left_value", "n_postings", "n_expired", "first_share", "pred_cost", "pred_profit",
    "pred_cons", "pred_days", "pred_q", "after_pause", "unmade",
)  # fmt: skip


def _finish(
    conn: psycopg.Connection,
    run_id: int,
    sim: Simulator,
    start: datetime,
    end: datetime,
    budget: int,
    seconds: float,
    items: int,
) -> None:
    st = sim.state
    result = metrics.report(st, start=start, end=end, budget=budget, value=sim.left_value)
    result["seconds"] = round(seconds)
    result["items"] = items
    trades = sorted(st.closed + st.open, key=lambda t: (t.opened, t.strategy, t.sku, t.sell_house))
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("DELETE FROM backtest_trade WHERE run_id = %s", (run_id,))
        with cur.copy(f"COPY backtest_trade ({', '.join(TRADE_COLUMNS)}) FROM STDIN") as cp:
            for n, t in enumerate(trades, 1):
                p = t.predicted
                share = t.first_sold / t.first_qty if t.first_sold is not None else None
                cp.write_row(
                    (
                        run_id,
                        n,
                        t.strategy,
                        t.tier,
                        t.sku,
                        t.buy_house,
                        t.sell_house,
                        t.decided,
                        t.opened,
                        t.closed,
                        t.planned_qty,
                        t.qty,
                        t.qty - t.left,
                        t.cost,
                        t.gross,
                        t.fees,
                        t.profit,
                        sim.left_value(t),
                        t.n_postings,
                        t.n_expired,
                        share,
                        p.buy_cost,
                        p.exp_profit,
                        p.cons_profit,
                        p.days_to_sell,
                        p.q,
                        t.after_pause,
                        t.unmade,
                    )
                )
        cur.execute(
            "UPDATE backtest_run SET status = 'ok', finished_at = %s, metrics = %s"
            " WHERE run_id = %s",
            (datetime.now(UTC), Jsonb(result), run_id),
        )


# -- the text the command prints --------------------------------------------------------


def _pct(x: float | None) -> str:
    return "-" if x is None else f"{x * 100:.0f}%"


def _gold(x: int) -> str:
    return f"{x / 10000:,.2f}"


def table(conn: psycopg.Connection, run_id: int, part: str = "all") -> str:
    """A finished run as a table: one line per strategy and tier."""
    row = conn.execute(
        "SELECT params, metrics, lower(span), upper(span) FROM backtest_run WHERE run_id = %s",
        (run_id,),
    ).fetchone()
    if row is None or row[1] is None:
        return f"run {run_id}: not finished"
    params, m, lo, hi = row
    changed = "".join(f", {k} {v}" for k, v in params["changed"].items())
    changed += ", with Blackwater" if params.get("blackwater", True) else ""
    changed += ", certain sales only" if params["certain_only"] else ""
    head = (
        f"run {run_id}: {params['profile']}{changed}, {lo:%Y-%m-%d %H:%M} to {hi:%Y-%m-%d %H:%M}"
        f" UTC ({m['days']:.1f} days){', PRELIMINARY' if m['preliminary'] else ''}, part {part}\n"
        f"budget {_gold(m['budget'])} g, at the end {_gold(m['cash'])} g and stock worth"
        f" {_gold(m['stock'])} g"
    )
    cols = (
        f"{'strategy':<10}{'tier':<5}{'trades':>7}{'open':>6}{'overdue':>8}"
        f"{'made money':>11}{'profit g':>11}{'return':>8}{'days':>7}"
        f"{'buys filled':>12}{'expired':>9}{'open gain g':>13}"
    )
    lines = [head, cols]
    p = m["parts"][part]
    for g in [*p["groups"], {"strategy": "all", "tier": None, **p["total"]}]:
        days = "-" if g["median_days"] is None else f"{g['median_days']:.2f}"
        lines.append(
            f"{g['strategy']:<10}{g['tier'] or '-':<5}{g['trades']:>7}{g['open']:>6}"
            f"{g['overdue']:>8}{_pct(g['hit_rate']):>11}{_gold(g['profit']):>11}{_pct(g['roi']):>8}{days:>7}"
            f"{_pct(g['fill_share']):>12}{_pct(g['expired']):>9}{_gold(g['unrealized']):>13}"
        )
    return "\n".join(lines)
