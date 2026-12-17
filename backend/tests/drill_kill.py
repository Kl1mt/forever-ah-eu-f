"""P13 drill: the worker killed with SIGKILL mid-snapshot (a scripted check, not a test).

A child process polls a fake Blizzard serving a VPS-sized auctions body (about 200,000
rows, built from the fixture) and is killed after a delay; the parent then runs one clean
cycle, as the restarted worker would, and checks the database is consistent. Repeated
for several delays so the kill lands in different steps (archive, normalize, store,
state file). Needs DATABASE_URL (the database is emptied).

    cd backend && DATABASE_URL=postgresql://postgres@127.0.0.1:54329/fah_drill \\
      uv run python -m tests.drill_kill [--delays 0.5,1,1.5,2,3,4]
"""

from __future__ import annotations

import argparse
import os
import signal
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import orjson
import psycopg

from fah.blizzard.client import ApiResponse
from fah.collector import poller
from fah.db.migrate import migrate
from tests.conftest import FIXTURES

TS = datetime(2026, 12, 15, 12, 3, 28, tzinfo=UTC)
N_ROWS = 200_000


def big_body() -> bytes:
    doc = orjson.loads((FIXTURES / "auctions_111.json").read_bytes())
    rows = doc["auctions"]
    out = []
    for i in range(N_ROWS):
        r = dict(rows[i % len(rows)])
        r["id"] = 10_000_000 + i
        out.append(r)
    doc["auctions"] = out
    return orjson.dumps(doc)


class Client:
    def __init__(self, ts: datetime, bodies: dict[str, bytes]) -> None:
        self.ts, self.bodies = ts, bodies

    def get(self, path: str, namespace: str, *, if_modified_since: Any = None) -> ApiResponse:
        kind = "commodities" if path.endswith("/commodities") else "auctions"
        if if_modified_since is not None and if_modified_since >= self.ts:
            return ApiResponse(304, self.ts, b"", 0.0, {})
        return ApiResponse(200, self.ts, self.bodies[kind], 0.0, {})


def cycle(url: str, root: Path, ts: datetime, bodies: dict[str, bytes]) -> list[str]:
    with psycopg.connect(url, autocommit=True) as conn:
        out = poller.poll_all(conn, Client(ts, bodies), root=root, ruleset_id=2, houses=(111,))
    return [o.status for o in out]


def check(url: str) -> dict[str, Any]:
    queries = {
        "snapshots": "SELECT count(*) FROM snapshot",
        "orphan_hour_rows": "SELECT count(*) FROM sku_hour h LEFT JOIN snapshot s"
        " USING (snapshot_id) WHERE s.snapshot_id IS NULL",
        "snapshots_without_rows": "SELECT count(*) FROM snapshot s WHERE NOT EXISTS"
        " (SELECT 1 FROM sku_hour h WHERE h.snapshot_id = s.snapshot_id)",
        "running_jobs": "SELECT count(*) FROM job_run WHERE status = 'running'",
    }
    with psycopg.connect(url) as c:
        return {k: c.execute(q).fetchone()[0] for k, q in queries.items()}  # type: ignore[index]


def child(url: str, root: str, body_path: str) -> None:
    bodies = {
        "auctions": Path(body_path).read_bytes(),
        "commodities": (FIXTURES / "commodities_111.json").read_bytes(),
    }
    print("child start", flush=True)
    cycle(url, Path(root), TS, bodies)
    print("child done", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--delays", default="0.5,1,1.5,2,3,4,6")
    ap.add_argument("--child", nargs=2)
    args = ap.parse_args()
    url = os.environ["DATABASE_URL"]
    if args.child:
        child(url, *args.child)
        return 0
    work = Path(tempfile.mkdtemp(prefix="fah-drill-"))
    body_path = work / "auctions.json"
    body_path.write_bytes(big_body())
    bodies = {
        "auctions": body_path.read_bytes(),
        "commodities": (FIXTURES / "commodities_111.json").read_bytes(),
    }
    print(f"auctions body {body_path.stat().st_size / 1e6:.1f} MB, {N_ROWS:,} rows")
    failures = 0
    for delay in [float(d) for d in args.delays.split(",")]:
        with psycopg.connect(url, autocommit=True) as c:
            c.execute("DROP SCHEMA public CASCADE")
            c.execute("CREATE SCHEMA public")
            migrate(c)
        root = work / f"d{delay}" / "raw"
        proc = subprocess.Popen(  # noqa: S603
            [sys.executable, "-m", "tests.drill_kill", "--child", str(root), str(body_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        assert proc.stdout is not None
        proc.stdout.readline()  # "child start": the delay counts from here
        time.sleep(delay)
        killed = proc.poll() is None
        if killed:
            os.kill(proc.pid, signal.SIGKILL)
        proc.wait()
        at_kill = check(url)
        files = sorted(
            str(p.relative_to(root)).split("/")[0] for p in root.rglob("*") if p.is_file()
        )
        after = cycle(url, root, TS, bodies)  # the restarted worker
        nxt = cycle(url, root, TS + timedelta(hours=1), bodies)
        end = check(url)
        ok = (
            at_kill["orphan_hour_rows"] == 0
            and at_kill["snapshots_without_rows"] == 0
            and end["snapshots"] == 4
            and end["orphan_hour_rows"] == 0
            and end["snapshots_without_rows"] == 0
            and nxt == ["processed", "processed"]
        )
        failures += not ok
        print(
            f"kill after {delay:>4} s: {'killed' if killed else 'finished first'};"
            f" at kill {at_kill['snapshots']} snapshots, {at_kill['running_jobs']} running"
            f" jobs, files {sorted(files)}; restart {after}; next hour {nxt};"
            f" {'OK' if ok else 'INCONSISTENT'}"
        )
    print("all drills consistent" if failures == 0 else f"{failures} drills FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
