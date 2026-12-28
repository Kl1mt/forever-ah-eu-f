"""Alert evaluation and delivery: the database side of `fah.alerts.rules`.

Who runs what (spec 09 section 4, spec 10 section 5):
- the worker, after each cycle that processed a new snapshot: user rules
  (`run_user_rules`) and the new-snapshot digest (`run_digests`);
- the api service, on its own five-minute timer (`fah.alerts.timer`): built-in rules
  (`run_builtin`) and the daily briefing (`run_briefings`), so a stopped worker is still
  reported;
- both deliver waiting events to Discord afterwards (`deliver_pending`), one sender at a
  time per event (row locks).

Discord has no shared channel (`channels.Channels`): a built-in event is queued for the
admins' channel, a user's event for that user's own channel, and an event whose
destination has no channel is not queued at all: it stays in the app.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from fah.alerts import channels as ch
from fah.alerts import rules as r
from fah.analytics import stats as astats
from fah.collector.maintenance import disk_use
from fah.collector.poller import newest_processed
from fah.config import Settings
from fah.db import users
from fah.db.jobs import job

log = logging.getLogger(__name__)

MAX_ATTEMPTS = 5  # Discord deliveries tried per event (each with its own retries)
RUN_BUDGET_S = 60.0  # one delivery run starts no further destination after this long
# An event that waited longer than this for Discord is not sent any more: it stays in
# the app (the same span after which a missed briefing is skipped).
MAX_DISCORD_AGE = timedelta(hours=2)
BRIEFING_LATE = timedelta(hours=2)  # a briefing missed by more than this is skipped
EVAL_KEY = "alerts_evaluated"  # `setting`: the newest snapshots the user rules last saw


# ---------------------------------------------------------------- rules and state


def load_rules(conn: psycopg.Connection, *, builtin: bool) -> list[r.Rule]:
    rows = conn.execute(
        "SELECT rule_id, user_id, kind, params, enabled FROM alert_rule"
        " WHERE (user_id IS NULL) = %s AND enabled ORDER BY rule_id",
        (builtin,),
    ).fetchall()
    return [r.Rule(int(a), b, c, d or {}, bool(e)) for a, b, c, d, e in rows]


def load_active(conn: psycopg.Connection, rule_ids: list[int]) -> dict[int, set[str]]:
    out: dict[int, set[str]] = {i: set() for i in rule_ids}
    for rid, subject in conn.execute(
        "SELECT rule_id, subject FROM alert_state WHERE rule_id = ANY(%s)", (rule_ids,)
    ):
        out[int(rid)].add(subject)
    return out


def apply(
    conn: psycopg.Connection,
    rule: r.Rule,
    fires: list[tuple[str, r.Payload]],
    active: set[str],
    *,
    discord: bool,
    now: datetime,
) -> int:
    """Store the rule's new active set and its events in one transaction."""
    with conn.transaction():
        conn.execute(
            "DELETE FROM alert_state WHERE rule_id = %s AND NOT subject = ANY(%s)",
            (rule.rule_id, sorted(active)),
        )
        for s in sorted(active):
            conn.execute(
                "INSERT INTO alert_state (rule_id, subject, since) VALUES (%s, %s, %s)"
                " ON CONFLICT DO NOTHING",
                (rule.rule_id, s, now),
            )
        for subject, payload in fires:
            add_event(
                conn,
                rule.user_id,
                rule.kind,
                payload,
                rule_id=rule.rule_id,
                subject=subject,
                discord=discord,
                now=now,
            )
    return len(fires)


def add_event(
    conn: psycopg.Connection,
    user_id: int | None,
    kind: str,
    payload: Mapping[str, Any],
    *,
    rule_id: int | None = None,
    subject: str = "",
    discord: bool,
    now: datetime | None = None,
) -> int | None:
    """Insert one event; None when a briefing or digest for the subject exists already."""
    row = conn.execute(
        "INSERT INTO alert_event (user_id, rule_id, kind, subject, fired_at, payload, delivered)"
        " VALUES (%s, %s, %s, %s, coalesce(%s, now()), %s, %s)"
        " ON CONFLICT DO NOTHING RETURNING event_id",
        (user_id, rule_id, kind, subject, now, Jsonb(dict(payload)), False if discord else None),
    ).fetchone()
    return None if row is None else int(row[0])


# ---------------------------------------------------------------- user state


@dataclass(frozen=True, slots=True)
class Prefs:
    time_zone: str
    quiet_hours: Mapping[str, str] | None
    discord: bool


def prefs(conn: psycopg.Connection, uid: int, houses: tuple[int, ...]) -> Prefs:
    s = users.read_settings(conn, uid, houses)
    return Prefs(s["time_zone"], s["quiet_hours"], bool(s["discord"]))


def _name(row: Mapping[str, Any]) -> str:
    name = str(row.get("name") or f"item {row.get('item_id')}")
    return f"{name} {row['suffix_name']}" if row.get("suffix_name") else name


def load_market(
    conn: psycopg.Connection, keys: Iterable[tuple[int, int]]
) -> dict[tuple[int, int], r.Market]:
    keys = sorted(set(keys))
    if not keys:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        rows = cur.execute(
            "SELECT k.house_id, k.sku_id, s.item_id, i.name, s.suffix_name, l.min_price,"
            " l.mkt_price, st.z, st.flags->'insufficient' AS insufficient"
            " FROM unnest(%s::int[], %s::int[]) AS k(house_id, sku_id)"
            " JOIN sku s ON s.sku_id = k.sku_id JOIN item i ON i.item_id = s.item_id"
            " LEFT JOIN sku_latest l ON l.house_id = k.house_id AND l.sku_id = k.sku_id"
            " LEFT JOIN sku_stats st ON st.house_id = k.house_id AND st.sku_id = k.sku_id",
            ([h for h, _ in keys], [s for _, s in keys]),
        ).fetchall()
    out = {}
    for x in rows:
        z = x["z"]
        if isinstance(x["insufficient"], list) and "z" in x["insufficient"]:
            z = None  # the statistic carries its own sufficiency flag
        out[(int(x["house_id"]), int(x["sku_id"]))] = r.Market(
            int(x["item_id"]),
            _name(x),
            x["min_price"],
            x["mkt_price"],
            None if z is None else float(z),
        )
    return out


def load_opportunities(conn: psycopg.Connection, uid: int) -> tuple[r.Opp, ...]:
    from fah.api.opportunities import row_key, user_advice  # late: heavy API module

    out = []
    for x in user_advice(conn, uid).rows:
        key = ":".join("" if v is None else str(v) for v in row_key(x))
        out.append(
            r.Opp(
                key,
                x["strategy"],
                int(x["item_id"]),
                _name(x),
                int(x["buy_house"]),
                int(x["sell_house"]),
                int(x["sku_id"]),
                int(x["qty"]),
                int(x["max_buy_price"]),
                int(x["sell_price"]),
                int(x["cons_profit"]),
                float(x["confidence"]),
                int(x["buy_cost"]) if x["strategy"] == "craft" else None,
            )
        )
    return tuple(out)


def load_positions(conn: psycopg.Connection, uid: int) -> tuple[r.Position, ...]:
    from fah.api.ledger import positions_body  # late: heavy API module

    items = positions_body(conn, uid)["items"]
    slopes = {
        (int(h), int(s)): sl
        for h, s, sl in conn.execute(
            "SELECT house_id, sku_id, slope_7d FROM sku_stats"
            " WHERE (house_id, sku_id) IN (SELECT * FROM unnest(%s::int[], %s::int[]))",
            ([x["house_id"] for x in items], [x["sku_id"] for x in items]),
        )
    }
    out = []
    for x in items:
        option = (x.get("advice") or {}).get("option") or {}
        out.append(
            r.Position(
                int(x["house_id"]),
                int(x["sku_id"]),
                int(x.get("item_id") or 0),
                _name(x),
                int(x["qty"]),
                int(x["cost_basis"]),
                x["liquidation"],
                astats.regime(slopes.get((x["house_id"], x["sku_id"]))),
                option.get("price"),
            )
        )
    return tuple(out)


def user_state(conn: psycopg.Connection, uid: int, rules: list[r.Rule]) -> r.UserState:
    """Only what the user's rules need: positions and opportunities are costly."""
    keys = [
        (int(x.params["house_id"]), int(x.params["sku_id"]))
        for x in rules
        if x.kind in ("price_below", "price_above", "z_below")
    ]
    kinds = {x.kind for x in rules}
    return r.UserState(
        market=load_market(conn, keys),
        opportunities=load_opportunities(conn, uid) if "opportunity" in kinds else (),
        positions=load_positions(conn, uid) if "position" in kinds else (),
    )


def newest_snapshots(conn: psycopg.Connection) -> list[str]:
    """The newest processed snapshot of every stream. One time for all of them would miss
    a stream processed in a later cycle than its house's other stream, which carries the
    same time (P15, D2-1)."""
    rows = conn.execute(
        "SELECT house_id, kind, max(ts) FROM snapshot WHERE processed_at IS NOT NULL"
        " GROUP BY house_id, kind ORDER BY house_id, kind"
    ).fetchall()
    return [f"{h}:{k}:{ts.isoformat()}" for h, k, ts in rows]


def _get_setting(conn: psycopg.Connection, key: str) -> Any:
    row = conn.execute("SELECT value FROM setting WHERE key = %s", (key,)).fetchone()
    return None if row is None else row[0]


def _put_setting(conn: psycopg.Connection, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO setting (key, value, updated_at) VALUES (%s, %s, now())"
        " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()",
        (key, Jsonb(value)),
    )


def run_user_rules(
    conn: psycopg.Connection, houses: tuple[int, ...], now: datetime, *, channels: ch.Channels
) -> dict[str, int]:
    """Evaluate every enabled user rule once (worker, after a new snapshot). An event is
    queued for Discord only when its user has a channel and has not turned Discord off."""
    rules = load_rules(conn, builtin=False)
    active = load_active(conn, [x.rule_id for x in rules])
    by_user: dict[int, list[r.Rule]] = {}
    for x in rules:
        by_user.setdefault(int(x.user_id or 0), []).append(x)
    accounts = {
        int(u): (str(n), bool(d))
        for u, n, d in conn.execute("SELECT user_id, username, disabled FROM app_user")
    }
    fired = held = failed = 0
    for uid, urules in by_user.items():
        username, disabled = accounts.get(uid, ("", True))
        if disabled:
            # not evaluated: forget what held, so the rules start afresh when the account
            # is enabled again (P15, G2-1)
            conn.execute(
                "DELETE FROM alert_state WHERE rule_id = ANY(%s)", ([x.rule_id for x in urules],)
            )
            continue
        try:
            p = prefs(conn, uid, houses)
            discord = p.discord and channels.of(username) is not None
            hold = r.in_quiet_hours(now, p.quiet_hours, p.time_zone)
            state = user_state(conn, uid, urules)
            for x in urules:
                fires, new = r.step(r.conditions(x, state), active[x.rule_id], hold=hold)
                try:
                    fired += apply(conn, x, fires, new, discord=discord, now=now)
                except psycopg.errors.ForeignKeyViolation:
                    # the user deleted the rule while it was evaluated: nothing of it is
                    # stored, and the user's other rules go on (P15)
                    log.info("alert rule %d was deleted during its evaluation", x.rule_id)
            held += hold
        except Exception:  # one user's broken state must not silence the others
            failed += 1
            log.exception("alert rules of user %d failed", uid)
    return {
        "rules": len(rules),
        "users": len(by_user),
        "fired": fired,
        "held": held,
        "failed": failed,
    }


# ---------------------------------------------------------------- built-in rules


def system_state(conn: psycopg.Connection, settings: Settings, now: datetime) -> r.SystemState:
    newest = newest_processed(conn, settings.houses)
    drift = {}
    for h, k, ts, err in conn.execute(
        "SELECT DISTINCT ON (house_id, result->>'kind') house_id, result->>'kind',"
        " (result->>'ts')::timestamptz, result->>'error' FROM diagnostic"
        " WHERE name = 'schema_drift' ORDER BY house_id, result->>'kind', run_at DESC"
    ):
        last = newest.get(f"{h}:{k}")
        if last is None or ts > last:  # not resolved by a later processed snapshot
            drift[f"{h}:{k}"] = str(err)[:300]
    failed = {
        str(j): str(e or "")[:300]
        for j, e in conn.execute(
            "SELECT job, (array_agg(error ORDER BY started_at DESC))[1] FROM ("
            "  SELECT job, status, error, started_at, row_number() OVER"
            "   (PARTITION BY job ORDER BY started_at DESC) AS n FROM job_run"
            "  WHERE status IN ('ok', 'failed')) t"
            " WHERE n <= %s GROUP BY job HAVING bool_and(status = 'failed') AND count(*) = %s",
            (r.JOB_FAILS, r.JOB_FAILS),
        )
    }
    try:
        pct = disk_use(settings.data_dir)["used_pct"]
    except OSError:
        pct = None
    return r.SystemState(now, newest, pct, drift, failed, refused_retention(conn))


_HOUSE_DAY = re.compile(r"\A\d+/\d{4}-\d{2}-\d{2}\Z")


def refused_retention(conn: psycopg.Connection) -> dict[str, str]:
    """The `sku_hour` pieces the newest daily retention did not drop, each with the
    reason in words: the diagnostic `hourly_retention` with `ok` false
    (`rollup.apply_hourly_retention`: the house-days without daily rows, or the lock it
    did not get). Empty when the newest run dropped all it wanted to."""
    row = conn.execute(
        "SELECT ok, result->'refused' FROM diagnostic WHERE name = 'hourly_retention'"
        " ORDER BY run_at DESC, diagnostic_id DESC LIMIT 1"
    ).fetchone()
    if row is None or row[0] is not False or not isinstance(row[1], dict):
        return {}
    out = {}
    for piece, why in row[1].items():
        items = [str(x) for x in why] if isinstance(why, list) else [str(why)]
        text = ", ".join(items)
        if items and all(_HOUSE_DAY.match(x) for x in items):
            text = "no daily rows for house/day " + text
        out[str(piece)] = text[:300]
    return out


def run_builtin(
    conn: psycopg.Connection, settings: Settings, now: datetime, *, webhook: bool
) -> dict[str, int]:
    """Evaluate the built-in rules (api timer). Quiet hours do not apply. `webhook`: the
    admins' Discord channel is set up; without it the events stay in the app."""
    rules = load_rules(conn, builtin=True)
    active = load_active(conn, [x.rule_id for x in rules])
    s = system_state(conn, settings, now)
    fired = 0
    for x in rules:
        fires, new = r.step(r.builtin_conditions(x.kind, s), active[x.rule_id])
        fired += apply(conn, x, fires, new, discord=webhook, now=now)
    return {"rules": len(rules), "fired": fired}


def active_builtin(conn: psycopg.Connection) -> list[dict[str, Any]]:
    """Built-in alerts whose condition held at the last evaluation (the banner)."""
    return [
        {"kind": k, "subject": s, "since": t}
        for k, s, t in conn.execute(
            "SELECT r.kind, a.subject, a.since FROM alert_state a JOIN alert_rule r USING"
            " (rule_id) WHERE r.user_id IS NULL ORDER BY a.since, r.kind, a.subject"
        )
    ]


# ---------------------------------------------------------------- briefing and digest


def _active_users(conn: psycopg.Connection) -> list[tuple[int, str]]:
    """Enabled users seen within a week (the briefing and digest audience), with their
    login names."""
    return [
        (int(u), str(n))
        for u, n in conn.execute(
            "SELECT user_id, username FROM app_user WHERE NOT disabled"
            " AND last_seen_at > now() - interval '7 days' ORDER BY user_id"
        )
    ]


def due_briefing(now: datetime, times: Iterable[str], tz: str) -> datetime | None:
    """The latest scheduled briefing time at or before `now` within `BRIEFING_LATE`."""
    zone = ZoneInfo(tz)
    local = now.astimezone(zone)
    best = None
    for t in times:
        hm = r.parse_hhmm(t)
        for d in (0, 1):
            day = (local - timedelta(days=d)).date()
            at = datetime.combine(day, hm, tzinfo=zone)
            if at <= now and now - at <= BRIEFING_LATE and (best is None or at > best):
                best = at
    return best


def stale_houses(plan: Mapping[str, Any], now: datetime) -> dict[int, float | None]:
    """The houses of the plan whose market data is stale at `now`, with its age in
    minutes (None: no data yet). Stale is the age at which the pages say so
    (`STALE_MINUTES`, spec 07 section 7)."""
    from fah.api.opportunities import STALE_MINUTES  # late: heavy API module

    out: dict[int, float | None] = {}
    for s in plan.get("snapshots") or []:
        age = None if s["ts"] is None else (now - s["ts"]).total_seconds() / 60
        if age is None or age >= STALE_MINUTES:
            out[int(s["house_id"])] = age
    return out


def _age_words(minutes: float) -> str:
    if minutes < 120:
        return f"{minutes:.0f} min"
    return f"{minutes / 60:.0f} h" if minutes < 2880 else f"{minutes / 1440:.0f} days"


def _reagents(craft: Mapping[str, Any]) -> str:
    """The reagents of a craft of the plan: what is still to be bought (spec 07 section 6)."""
    cost = craft["buy_cost"]
    rest = craft.get("to_buy", cost)
    if rest == 0:
        return "you hold the reagents"
    return f"{'reagents' if rest == cost else 'missing reagents'} up to {ch.gold(rest)}"


def briefing_text(
    username: str,
    plan: Mapping[str, Any],
    profit: int,
    stale: Mapping[int, float | None] | None = None,
    houses: Mapping[int, str] | None = None,
) -> str:
    """The daily plan as one message (spec 09 Briefing): top five buys, crafts and
    sells with limit prices, and yesterday's realized profit. A row that needs a house in
    `stale` (`stale_houses`) is left out, and a line per such house says why: a limit
    built on old prices must not arrive as fresh advice (P15, G2-5)."""
    stale = stale or {}
    out = [f"**Daily plan for {ch.escape(username)}**"]
    for h, age in stale.items():
        why = (
            "it has no market data yet"
            if age is None
            else f"its market data is {_age_words(age)} old"
        )
        out.append(f"No limits for {ch.escape((houses or {}).get(h, str(h)))}: {why}.")

    def name(x: Mapping[str, Any]) -> str:
        return ch.escape(_name(x))

    def fresh(rows: Any, *keys: str) -> list[Any]:
        return [x for x in rows or [] if not any(x.get(k) in stale for k in keys)]

    sections: tuple[tuple[str, list[Any], Callable[[Any], str]], ...] = (
        (
            "Buy",
            fresh(plan.get("buys"), "buy_house", "sell_house"),
            lambda x: (
                f"{x['qty']} x {name(x)} at or below {ch.gold(x['max_buy_price'])},"
                + (
                    f" sell to a vendor for {ch.gold(x['sell_price'])} each"
                    if x.get("strategy") == "vendor"  # never listed (P15, l-3)
                    else f" list at {ch.gold(x['sell_price'])}"
                )
            ),
        ),
        (
            "Craft",
            fresh(plan.get("crafts"), "buy_house", "sell_house"),
            lambda x: f"{x['qty']} x {name(x)}: {_reagents(x)}, list at {ch.gold(x['sell_price'])}",
        ),
        (
            "Sell",
            fresh(plan.get("sells"), "house_id"),
            lambda x: f"{x['qty']} x {name(x)}: list at {ch.gold(x['advice']['option']['price'])}",
        ),
    )
    for title, rows, fmt in sections:
        if rows:
            out.append(f"__{title}__")
            out += [f"- {fmt(x)}" for x in rows[:5]]
            if len(rows) > 5:
                out.append(f"- and {len(rows) - 5} more")
    if plan.get("needs_budget"):
        out.append("No budget set: no buys (Settings).")
    elif len(out) == 1:  # not said when a house is stale: there may be something
        out.append("Nothing to buy, craft or sell right now.")
    out.append(f"Realized profit yesterday: {ch.gold(profit)}")
    return "\n".join(out)


def run_briefings(
    conn: psycopg.Connection, houses: tuple[int, ...], now: datetime, *, channels: ch.Channels
) -> int:
    from fah.api.ledger import pnl_body  # late: heavy API modules
    from fah.api.opportunities import build_plan
    from fah.ledger.core import realm_day

    sent = 0
    names = house_names(conn)
    for uid, username in _active_users(conn):
        try:
            s = users.read_settings(conn, uid, houses)
            at = due_briefing(now, s["briefing_times"], s["time_zone"])
            if at is None:
                continue
            subject = at.isoformat()
            if conn.execute(
                "SELECT 1 FROM alert_event WHERE user_id = %s AND kind = 'briefing'"
                " AND subject = %s",
                (uid, subject),
            ).fetchone():
                continue
            yesterday = realm_day(now) - timedelta(days=1)
            profit = int(pnl_body(conn, uid, "day", yesterday, yesterday)["total"])
            plan = build_plan(conn, houses, uid)
            text = briefing_text(username, plan, profit, stale_houses(plan, now), names)
            if (
                add_event(
                    conn,
                    uid,
                    "briefing",
                    {"text": text},
                    subject=subject,
                    discord=bool(s["discord"]) and channels.of(username) is not None,
                    now=now,
                )
                is not None
            ):
                sent += 1
        except Exception:
            log.exception("briefing of user %d failed", uid)
    return sent


def run_digests(
    conn: psycopg.Connection, houses: tuple[int, ...], now: datetime, *, channels: ch.Channels
) -> int:
    """After a new snapshot of a stream of a user's home house: one message with the
    opportunities above the user's digest thresholds that the previous digest did not
    list."""
    sent = 0
    for uid, username in _active_users(conn):
        try:
            s = users.read_settings(conn, uid, houses)
            if not s["digest"]:
                continue
            # held like a rule (owner's choice 2026-12-19): none is stored, so the first
            # digest after the quiet hours lists what came during them
            if r.in_quiet_hours(now, s["quiet_hours"], s["time_zone"]):
                continue
            # the newest processed snapshot of each stream: the two streams of a house
            # carry the same time and may be processed in two poll cycles (P15, G2-2)
            subject = ",".join(
                f"{k}:{ts.isoformat()}"
                for k, ts in conn.execute(
                    "SELECT kind, max(ts) FROM snapshot WHERE house_id = %s"
                    " AND processed_at IS NOT NULL GROUP BY kind ORDER BY kind",
                    (s["home_house"],),
                )
            )
            if not subject:
                continue
            last = conn.execute(
                "SELECT subject, payload->'keys' FROM alert_event WHERE user_id = %s"
                " AND kind = 'digest' ORDER BY fired_at DESC, event_id DESC LIMIT 1",
                (uid,),
            ).fetchone()
            if last is not None and last[0] == subject:
                continue
            seen = set(last[1] or []) if last is not None else set()
            opps = [
                o
                for o in load_opportunities(conn, uid)
                if o.cons_profit >= int(s["digest_min_profit"])
                and o.confidence >= float(s["digest_min_confidence"])
            ]
            new = [o for o in opps if o.key not in seen]
            items = [r.opp_payload(o) for o in new[: ch.DIGEST_ITEMS]]
            payload = {"items": items, "keys": sorted(o.key for o in opps), "n": len(new)}
            # an empty digest is stored (it records the snapshot) but not sent
            if add_event(
                conn,
                uid,
                "digest",
                payload,
                subject=subject,
                discord=bool(new) and bool(s["discord"]) and channels.of(username) is not None,
                now=now,
            ):
                sent += bool(new)
        except Exception:
            log.exception("digest of user %d failed", uid)
    return sent


class EvaluationError(Exception):
    """The rules of at least one user raised in a run of the `alerts` job."""


def after_snapshot(
    conn: psycopg.Connection,
    settings: Settings,
    now: datetime,
    channels: ch.Channels | None = None,
) -> dict[str, Any]:
    """Worker hook, once per cycle: user rules and digests when a stream has a processed
    snapshot that the last evaluation did not see, then delivery. `channels` replaces
    the Discord channels of the settings (tests)."""
    channels = channels or channels_for(settings)
    newest = newest_snapshots(conn)
    done = _get_setting(conn, EVAL_KEY)
    out: dict[str, Any] = {}
    if newest and done != newest:
        try:
            with job(conn, "alerts") as jr:
                out = run_user_rules(conn, settings.houses, now, channels=channels)
                out["digests"] = run_digests(conn, settings.houses, now, channels=channels)
                jr.detail = out
                if n := out.get("failed"):
                    # Everything else of the run is done and kept. The job is logged as
                    # failed, so a failure that repeats reaches `job_failed` (P15).
                    users = "1 user" if n == 1 else f"{n} users"
                    raise EvaluationError(f"the rules of {users} could not be evaluated")
        except EvaluationError:
            pass
        _put_setting(conn, EVAL_KEY, newest)
    out["delivered"] = deliver_pending(conn, channels, settings, now)
    return out


# ---------------------------------------------------------------- delivery


def channels_for(settings: Settings) -> ch.Channels:
    """The Discord channels of the settings: `DISCORD_ADMIN_WEBHOOK_URL` and one per
    login name of `DISCORD_USER_WEBHOOKS`."""
    admin = settings.discord_admin_webhook_url
    return ch.Channels(
        ch.DiscordChannel(admin) if admin else None,
        {name: ch.DiscordChannel(url) for name, url in settings.discord_user_webhooks.items()},
    )


def channels_of(state: Any) -> ch.Channels:
    """The Discord channels of the api (`app.state`): those of its settings, made once.
    A test puts its own on `state.alert_channels`."""
    found: ch.Channels | None = getattr(state, "alert_channels", None)
    if found is None:
        found = state.alert_channels = channels_for(state.settings)
    return found


def house_names(conn: psycopg.Connection) -> dict[int, str]:
    return {int(h): str(n) for h, n in conn.execute("SELECT house_id, name FROM house")}


def deliver_to(
    conn: psycopg.Connection,
    user_id: int | None,
    username: str | None,
    channel: ch.Channel | None,
    settings: Settings,
    now: datetime,
    limit: int = 50,
) -> int:
    """Send the waiting events of one destination (a user, or with None the built-in
    ones), oldest first, in one transaction. Rows stay locked while they are sent, so
    the worker and the api never send one twice. Returns the number delivered.

    An event that has waited longer than `MAX_DISCORD_AGE` at `now` is taken off the
    queue first, tried or not: advice of hours ago must not arrive as news when a
    webhook comes back. It stays in the app.

    The events of each accepted message are marked as sent; the run stops at the first
    message that fails (P15, G2-3). Its events count a try and are retried by the next
    run; the events after it were not tried. Without a channel (the entry was removed
    after the events were queued) the events are taken off the queue: they stay in the
    app and are never sent to another channel."""
    sent = 0
    with conn.transaction():
        conn.execute(
            "UPDATE alert_event SET delivered = NULL WHERE event_id IN ("
            " SELECT event_id FROM alert_event WHERE delivered = false AND fired_at < %s"
            " AND user_id IS NOT DISTINCT FROM %s FOR UPDATE SKIP LOCKED)",
            (now - MAX_DISCORD_AGE, user_id),
        )
        rows = conn.execute(
            "SELECT event_id, kind, payload FROM alert_event WHERE delivered = false"
            " AND attempts < %s AND user_id IS NOT DISTINCT FROM %s ORDER BY event_id"
            " LIMIT %s FOR UPDATE SKIP LOCKED",
            (MAX_ATTEMPTS, user_id, limit),
        ).fetchall()
        if channel is None:
            conn.execute(
                "UPDATE alert_event SET delivered = NULL WHERE event_id = ANY(%s)",
                ([int(i) for i, _, _ in rows],),
            )
            return 0
        events = [ch.Event(int(i), k, p or {}, username) for i, k, p in rows]
        msgs = ch.plan(events, settings.app_url, house_names(conn))
        for n, m in enumerate(msgs):
            if channel.send(m.text):
                conn.execute(
                    "UPDATE alert_event SET delivered = true, sent_at = now(),"
                    " attempts = attempts + 1 WHERE event_id = ANY(%s)",
                    (list(m.event_ids),),
                )
                sent += len(m.event_ids)
                continue
            # the events this message carries: those that end in it, or else the long
            # event it is a part of
            tried = next(x.event_ids for x in msgs[n:] if x.event_ids)
            conn.execute(
                "UPDATE alert_event SET attempts = attempts + 1 WHERE event_id = ANY(%s)",
                (list(tried),),
            )
            break
    return sent


def deliver_pending(
    conn: psycopg.Connection,
    channels: ch.Channels,
    settings: Settings,
    now: datetime,
    limit: int = 50,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """Send the waiting events, each to its own destination (`deliver_to`): built-in
    events to the admins' channel, a user's events to that user's channel. Each
    destination is its own batch and its own transaction, so a webhook that fails holds
    back nobody else's events. When Discord is slow, a run starts no further
    destination after `RUN_BUDGET_S`; the rest waits for the next run. Returns the
    number delivered."""
    # also the destinations whose events were given up: they leave the queue by age
    waiting = conn.execute(
        "SELECT DISTINCT e.user_id, u.username FROM alert_event e"
        " LEFT JOIN app_user u ON u.user_id = e.user_id"
        " WHERE e.delivered = false ORDER BY e.user_id NULLS FIRST"
    ).fetchall()
    sent = 0
    started = clock()
    for uid, username in waiting:
        if clock() - started > RUN_BUDGET_S:
            log.warning("discord: slow; the other waiting alerts go out with the next run")
            break
        sent += deliver_to(conn, uid, username, channels.of(username), settings, now, limit)
    return sent
