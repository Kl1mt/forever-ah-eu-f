"""Diagnostics D1 to D4 and the lifecycle class shares (spec 04 section 5, FACTS.md
section 6), aggregated from the per-transition counters in `snapshot.lifecycle`.

`report` is the one function behind `fah diagnostics`, the daily maintenance record and
(P05) `GET /api/diagnostics`.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg

from fah.db.jobs import record_diagnostic
from fah.metadata.coverage import diagnostic_d3
from fah.pipeline.lifecycle import CLASSES, DEFAULT_PARAMS

GATE_SHARE = 0.05  # spec 04 section 5: D1 anomalies or D2 above 5% stop the work
GATE_DAYS = 3
_SUM_KEYS = (
    "n_new",
    "n_vanished",
    "n_censored_new",
    "qty_increase",
    "bounds_reset",
    "price_changed",
    "sku_changed",
    "no_feasible_duration",
    "d1_eligible",
    "d1_anomalies",
    "partial_fills",
    "partial_fill_qty",
    "d2_violations",
    "same_price_fills",
    "newest_first_violations",
    "lone_reposts",
)
_COUNTERS = (
    "qty_increase",
    "bounds_reset",
    "price_changed",
    "sku_changed",
    "n_new",
    "n_vanished",
    "lone_reposts",
)


def _share(num: int, den: int) -> float | None:
    return round(num / den, 6) if den else None


def _near_duration(hist: Counter[str]) -> float | None:
    """Share of expired auctions whose observed lifetime (whole hours) is one of the two
    hours below an offered duration: with hourly snapshots an auction of length D is
    seen for between D - 2 h and D."""
    total = sum(hist.values())
    near = {d // 60 - k for d in DEFAULT_PARAMS.durations_min for k in (1, 2)}
    return _share(sum(n for h, n in hist.items() if int(h) in near), total)


def _stream_report(
    rows: list[tuple[datetime, datetime | None, dict[str, Any] | None]],
) -> dict[str, Any]:
    sums: Counter[str] = Counter()
    first_tl: Counter[str] = Counter()
    lifetimes: Counter[str] = Counter()
    classes: Counter[str] = Counter()
    class_qty: Counter[str] = Counter()
    modes: Counter[str] = Counter()
    states: Counter[str] = Counter()
    gaps: list[float] = []
    minutes: Counter[int] = Counter()
    for ts, prev_ts, lc in rows:
        minutes[ts.astimezone(UTC).minute] += 1
        if prev_ts is not None:
            gaps.append((ts - prev_ts).total_seconds() / 60)
        if not lc:
            modes["none"] += 1
            continue
        modes[lc.get("mode", "?")] += 1
        states[lc.get("state", "?")] += 1
        for k in _SUM_KEYS:
            sums[k] += int(lc.get(k, 0) or 0)
        first_tl.update(lc.get("d1_first_time_left", {}))
        lifetimes.update(lc.get("expired_lifetime_hours", {}))
        classes.update(lc.get("classes", {}))
        class_qty.update(lc.get("class_qty", {}))
    n_classified = sum(classes.values())
    qty_classified = sum(class_qty.values())
    return {
        "n_snapshots": len(rows),
        "modes": dict(modes),
        "state": dict(states),
        "D1": {
            "eligible": sums["d1_eligible"],
            "anomalies": sums["d1_anomalies"],
            "anomaly_share": _share(sums["d1_anomalies"], sums["d1_eligible"]),
            "first_time_left": dict(first_tl),
            "short_share": _share(first_tl.get("SHORT", 0), sum(first_tl.values())),
            "expired_lifetime_hours": dict(sorted(lifetimes.items(), key=lambda kv: int(kv[0]))),
            "expired_near_duration_share": _near_duration(lifetimes),
        },
        "D2": {
            "partial_fills": sums["partial_fills"],
            "violations": sums["d2_violations"],
            "violation_share": _share(sums["d2_violations"], sums["partial_fills"]),
            "same_price_fills": sums["same_price_fills"],
            "newest_first_violations": sums["newest_first_violations"],
            "newest_first_violation_share": _share(
                sums["newest_first_violations"], sums["same_price_fills"]
            ),
        },
        "D4": {
            "transitions": len(gaps),
            "over_75_min": sum(1 for g in gaps if g > 75),
            "over_75_share": _share(sum(1 for g in gaps if g > 75), len(gaps)),
            "max_gap_min": round(max(gaps), 1) if gaps else None,
            "publish_minute": dict(sorted(minutes.items())),
        },
        "classes": {
            "auctions": dict(classes),
            "qty": dict(class_qty),
            "share_qty": {c: _share(class_qty.get(c, 0), qty_classified) for c in CLASSES},
            "n_classified": n_classified,
        },
        "counters": {k: sums[k] for k in _COUNTERS},
    }


def report(
    conn: psycopg.Connection, *, days: int = GATE_DAYS, now: datetime | None = None
) -> dict[str, Any]:
    """D1, D2, D4 and class shares per stream over the last `days` days (snapshot time),
    D3 now, `qty_gt1_auctions` from the normalizer, and the spec 04 gate."""
    end = now or datetime.now(UTC)
    start = end - timedelta(days=days)
    rows = conn.execute(
        "SELECT house_id, kind, ts, prev_ts, lifecycle FROM snapshot"
        " WHERE ts > %s AND ts <= %s ORDER BY house_id, kind, ts",
        (start, end),
    ).fetchall()
    by_stream: dict[str, list[tuple[datetime, datetime | None, dict[str, Any] | None]]] = {}
    for house, kind, ts, prev_ts, lc in rows:
        by_stream.setdefault(f"{house}/{kind}", []).append((ts, prev_ts, lc))
    streams = {k: _stream_report(v) for k, v in by_stream.items()}

    qty_gt1 = conn.execute(
        "SELECT coalesce(sum((result->>'qty_gt1_auctions')::bigint), 0) FROM diagnostic"
        " WHERE name = 'normalize_counters' AND run_at > %s",
        (start,),
    ).fetchone()
    d1_e = sum(s["D1"]["eligible"] for s in streams.values())
    d1_a = sum(s["D1"]["anomalies"] for s in streams.values())
    d2_p = sum(s["D2"]["partial_fills"] for s in streams.values())
    d2_v = sum(s["D2"]["violations"] for s in streams.values())
    d1_share, d2_share = _share(d1_a, d1_e), _share(d2_v, d2_p)
    covered_days = (
        (max(r[2] for r in rows) - min(r[2] for r in rows)).total_seconds() / 86_400
        if rows
        else 0.0
    )
    gate_fail = (d1_share or 0) > GATE_SHARE or (d2_share or 0) > GATE_SHARE
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "days_of_data": round(covered_days, 2),
        "streams": streams,
        "D3": diagnostic_d3(conn, record=False),
        "qty_gt1_auctions": int(qty_gt1[0]) if qty_gt1 else 0,
        "gate": {
            "d1_anomaly_share": d1_share,
            "d2_violation_share": d2_share,
            "threshold": GATE_SHARE,
            "enough_data": covered_days >= GATE_DAYS - 0.1,
            "status": "fail" if gate_fail else "pass",
        },
    }


def record_daily(conn: psycopg.Connection, now: datetime | None = None) -> dict[str, Any]:
    """The daily maintenance step: the last day per stream as `D1`, `D2`, `D4` and
    `lifecycle` rows, plus the three-day gate as `lifecycle_gate`."""
    day = report(conn, days=1, now=now)
    for name, stream in day["streams"].items():
        house = int(name.split("/")[0])
        kind = name.split("/")[1]
        for key in ("D1", "D2", "D4"):
            share = {
                "D1": stream["D1"]["anomaly_share"],
                "D2": stream["D2"]["violation_share"],
                "D4": stream["D4"]["over_75_share"],
            }[key]
            ok = None if share is None else share <= GATE_SHARE
            record_diagnostic(
                conn, key, {"kind": kind, "day_to": day["to"], **stream[key]}, house_id=house, ok=ok
            )
        record_diagnostic(
            conn,
            "lifecycle",
            {"kind": kind, "day_to": day["to"], "classes": stream["classes"], **stream["counters"]},
            house_id=house,
        )
    gate = report(conn, days=GATE_DAYS, now=now)["gate"]
    record_diagnostic(conn, "lifecycle_gate", gate, ok=gate["status"] == "pass")
    return {"streams": len(day["streams"]), "gate": gate}


def render(rep: dict[str, Any]) -> str:
    """Plain-text report for `fah diagnostics`."""
    g = rep["gate"]
    lines = [
        f"Lifecycle diagnostics {rep['from'][:16]} to {rep['to'][:16]} UTC"
        f" ({rep['days_of_data']} days of snapshots)",
        f"GATE: {g['status'].upper()}  D1 anomalies {_pct(g['d1_anomaly_share'])},"
        f" D2 violations {_pct(g['d2_violation_share'])} (limit {_pct(g['threshold'])})"
        + ("" if g["enough_data"] else "  [fewer than 3 days of data]"),
        "",
    ]
    for name, s in rep["streams"].items():
        d1, d2, d4, c = s["D1"], s["D2"], s["D4"], s["classes"]
        lines += [
            f"{name}: {s['n_snapshots']} snapshots, modes {s['modes']}",
            f"  D1 new auctions after gaps <= 75 min: {d1['eligible']:,}, no feasible duration"
            f" {d1['anomalies']:,} ({_pct(d1['anomaly_share'])}); first time_left"
            f" {d1['first_time_left']}",
            f"     expired lifetimes (h): {d1['expired_lifetime_hours']}; near a duration"
            f" {_pct(d1['expired_near_duration_share'])}",
            f"  D2 partial fills {d2['partial_fills']:,}, behind a cheaper untouched survivor"
            f" {d2['violations']:,} ({_pct(d2['violation_share'])})",
            f"  D4 transitions {d4['transitions']}, over 75 min {d4['over_75_min']},"
            f" max gap {d4['max_gap_min']} min; minute of the hour {d4['publish_minute']}",
            "  classes by quantity: "
            + ", ".join(f"{k} {_pct(v)}" for k, v in c["share_qty"].items())
            + f"; counters {s['counters']}",
        ]
    d3 = rep["D3"]["n_in_both"]
    lines += ["", f"D3 items in both streams now: {d3 or 'none'}"]
    lines.append(f"qty_gt1_auctions: {rep['qty_gt1_auctions']}")
    return "\n".join(lines)


def _pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.2f}%"
