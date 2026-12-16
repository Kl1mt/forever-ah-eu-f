"""P07 endpoints: seasonal profile and forecast of one sku (spec 09 section 1, spec 06
sections 4 and 5). Both read what the statistics job stored; nothing is computed here."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import Query, Request
from fastapi.responses import Response
from psycopg.rows import dict_row

from fah.analytics import forecast as fc
from fah.analytics import seasonality as seas
from fah.api.common import JSON
from fah.api.market import _cut_min, _house, _sku_meta, sku_analytics
from fah.api.routes import Conn, private

WINDOW_HOURS = 3  # spec 06 section 4 step 6


@private.get("/sku/{sku_id}/seasonality")
def sku_seasonality(
    request: Request, conn: Conn, sku_id: int, house: int | None = Query(None)
) -> Response:
    """The 168 hour-of-week effects (log units, `how` 0 = Monday 00:00 realm time), the
    buy and sell windows, kind and consistency. `kind` NULL and no effects when the sku
    has fewer than 10 covered days in the last 30 (or has not been examined yet)."""
    h = _house(request, conn, house)
    _sku_meta(conn, sku_id)
    with conn.cursor(row_factory=dict_row) as cur:
        summary = cur.execute(
            "SELECT computed_at, as_of, seas_kind, seas_amp, seas_buy_how, seas_sell_how,"
            " seas_consistency FROM seasonal_summary WHERE house_id = %s AND sku_id = %s",
            (h, sku_id),
        ).fetchone()
        prof = cur.execute(
            "SELECT how, effect, n FROM seasonal_profile"
            " WHERE house_id = %s AND sku_id = %s ORDER BY how",
            (h, sku_id),
        ).fetchall()
    kind = summary["seas_kind"] if summary else None
    cut_min = _cut_min(conn, h)
    amp = summary["seas_amp"] if summary else None
    cons = summary["seas_consistency"] if summary else None
    complete = kind is not None and len(prof) == 168
    return JSON(
        {
            "sku_id": sku_id,
            "house_id": h,
            "kind": kind if complete else None,
            "cycle_hours": (168 if kind == "weekly" else 24) if complete else None,
            "computed_at": summary["computed_at"] if summary else None,
            "as_of": summary["as_of"] if summary else None,
            "effects": [p["effect"] for p in prof] if complete else [],
            "n": [p["n"] for p in prof] if complete else [],
            "amp": amp if complete else None,
            "buy_how": summary["seas_buy_how"] if complete and summary else None,
            "sell_how": summary["seas_sell_how"] if complete and summary else None,
            "window_hours": WINDOW_HOURS,
            "consistency": cons if complete else None,
            "tradable": bool(
                complete
                and amp is not None
                and cons is not None
                and amp > cut_min
                and cons >= seas.TRADABLE_CONSISTENCY
            ),
            "tradable_min_amp": cut_min,
            "tradable_min_consistency": seas.TRADABLE_CONSISTENCY,
            "min_days": {"daily": seas.MIN_DAILY_DAYS, "weekly": seas.MIN_WEEKLY_DAYS},
        }
    )


@private.get("/sku/{sku_id}/forecast")
def sku_forecast(
    request: Request, conn: Conn, sku_id: int, house: int | None = Query(None)
) -> Response:
    """Forecast quantiles (copper) per horizon with the target time, the naive band and
    the skill flag. Where `skill` is false the UI shows the naive band and no direction
    (spec 06 section 5). `horizons` is empty when the job has no forecast for the sku."""
    h = _house(request, conn, house)
    _sku_meta(conn, sku_id)
    a = sku_analytics(conn, h, sku_id)
    with conn.cursor(row_factory=dict_row) as cur:
        row = cur.execute(
            "SELECT as_of, forecast FROM sku_stats WHERE house_id = %s AND sku_id = %s",
            (h, sku_id),
        ).fetchone()
    doc: dict[str, Any] = (row["forecast"] if row else None) or {}
    naive = doc.get("naive", {})
    skill = (a or {}).get("forecast_skill", {})
    horizons = []
    if row is not None:
        for hz in fc.HORIZONS:
            model, nb = doc.get(str(hz)), naive.get(str(hz))
            if model is None and nb is None:
                continue
            horizons.append(
                {
                    "h": hz,
                    "target_ts": row["as_of"] + timedelta(hours=hz),
                    "model": model,
                    "naive": nb,
                    "skill": bool(skill.get(str(hz), False)),
                }
            )
    return JSON(
        {
            "sku_id": sku_id,
            "house_id": h,
            "as_of": row["as_of"] if row else None,
            "horizons": horizons,
            "any_skill": any(x["skill"] and x["model"] for x in horizons),
            "insufficient": a is None or "forecast" in a["insufficient"],
        }
    )
