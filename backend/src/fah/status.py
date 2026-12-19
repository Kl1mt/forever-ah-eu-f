"""`fah status`: what the collector holds and how it is doing."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import psycopg

from fah.collector import archive
from fah.collector.maintenance import disk_use
from fah.collector.poller import collector_stale, streams
from fah.config import Settings


def gather(conn: psycopg.Connection, settings: Settings) -> dict[str, Any]:
    now = datetime.now(UTC)
    out: dict[str, Any] = {"now": now.isoformat(timespec="seconds")}
    rows = []
    for house, kind in streams(settings.houses):
        r = conn.execute(
            "SELECT ts, n_rows, bytes, processed_at, (SELECT count(*) FROM snapshot"
            " WHERE house_id = %s AND kind = %s) FROM snapshot WHERE house_id = %s AND kind = %s"
            " ORDER BY ts DESC LIMIT 1",
            (house, kind, house, kind),
        ).fetchone()
        if r is None:
            rows.append({"stream": f"{house}/{kind}", "latest": None})
            continue
        job = conn.execute(
            "SELECT detail->'timings', detail->'lifecycle'->>'mode' FROM job_run"
            " WHERE job = 'pipeline' AND (detail->>'house')::int = %s AND detail->>'kind' = %s"
            " AND detail->>'status' = 'processed' ORDER BY started_at DESC LIMIT 1",
            (house, kind),
        ).fetchone()
        timings = (job[0] or {}) if job else {}
        rows.append(
            {
                "stream": f"{house}/{kind}",
                "pipeline_s": round(sum(timings.values()), 2) if timings else None,
                "lifecycle_s": timings.get("lifecycle"),
                "flows": job[1] if job else None,
                "latest": r[0].isoformat(timespec="seconds"),
                "age_min": round((now - r[0]).total_seconds() / 60, 1),
                "rows": r[1],
                "bytes": r[2],
                "snapshots": r[4],
            }
        )
    out["streams"] = rows
    stale = collector_stale(conn, settings.houses, now)
    out["collector_stale"] = stale.stale
    out["stale_streams"] = sorted(stale.streams)
    counts = {}
    for t in ("item", "sku", "snapshot", "sku_hour", "sku_day", "book_level"):
        counts[t] = conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]  # type: ignore[index]  # noqa: S608
    out["row_counts"] = counts
    out["pending_items"] = conn.execute(
        "SELECT count(*) FROM item WHERE status = 'pending'"
    ).fetchone()[0]  # type: ignore[index]
    out["last_errors"] = [
        {"job": j, "at": a.isoformat(timespec="seconds"), "error": e}
        for j, a, e in conn.execute(
            "SELECT job, started_at, coalesce(error, detail->>'error', detail::text)"
            " FROM job_run WHERE status = 'failed' ORDER BY started_at DESC LIMIT 5"
        ).fetchall()
    ]
    out["drift"] = [
        {"house": h, "at": a.isoformat(timespec="seconds"), "result": r}
        for h, a, r in conn.execute(
            "SELECT house_id, run_at, result FROM diagnostic WHERE name = 'schema_drift'"
            " ORDER BY run_at DESC LIMIT 5"
        ).fetchall()
    ]
    root = archive.archive_root(settings.data_dir)
    out["disk"] = disk_use(settings.data_dir)
    out["archive_bytes"] = {f: archive.dir_size(root / f) for f in ("json", "norm")}
    db = conn.execute("SELECT pg_database_size(current_database())").fetchone()
    out["database_bytes"] = db[0] if db else None
    return out


def _mb(n: int | None) -> str:
    return "-" if n is None else f"{n / 1e6:,.1f} MB"


def _s(x: float | None) -> str:
    return "-" if x is None else f"{x:.2f} s"


def render(s: dict[str, Any]) -> str:
    lines = [
        f"fah status at {s['now']}",
        "",
        "stream                latest (UTC)          age   rows     size      snapshots"
        "  pipeline (lifecycle)  flows",
    ]
    for r in s["streams"]:
        if r["latest"] is None:
            lines.append(f"{r['stream']:<21} none")
        else:
            lines.append(
                f"{r['stream']:<21} {r['latest']:<21} {r['age_min']:>5.0f}m {r['rows']:>7,} "
                f"{_mb(r['bytes']):>10} {r['snapshots']:>6}  {_s(r['pipeline_s'])}"
                f" ({_s(r['lifecycle_s'])})  {r['flows'] or '-'}"
            )
    lines.append("")
    which = ", ".join(x.replace(":", "/") for x in s["stale_streams"])
    lines.append(f"collector_stale: {s['collector_stale']}" + (f" ({which})" if which else ""))
    lines.append("rows: " + ", ".join(f"{k} {v:,}" for k, v in s["row_counts"].items()))
    lines.append(f"items waiting for metadata: {s['pending_items']:,}")
    d = s["disk"]
    lines.append(
        f"disk ({d['path']}): {d['used_pct']}% used, {_mb(d['free'])} free of {_mb(d['total'])}"
    )
    lines.append(
        f"database {_mb(s['database_bytes'])}; archive json {_mb(s['archive_bytes']['json'])},"
        f" norm {_mb(s['archive_bytes']['norm'])}"
    )
    lines.append("")
    lines.append("last errors:" + ("" if s["last_errors"] else " none"))
    lines.extend(f"  {e['at']} {e['job']}: {str(e['error'])[:160]}" for e in s["last_errors"])
    if s["drift"]:
        lines.append("schema drift:")
        lines.extend(f"  {e['at']} house {e['house']}: {e['result']}" for e in s["drift"])
    return "\n".join(lines)
