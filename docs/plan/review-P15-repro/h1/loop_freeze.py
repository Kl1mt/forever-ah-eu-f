"""h1 review: a login that arrives while the four pooled connections are held by requests
in flight freezes the whole API until the pool's 30-second timeout.

The login handler is `async def` and takes a connection with the blocking
`pool.connection()` on the event loop (routes.py:200). The requests that hold the four
connections can only give them back through the event loop (FastAPI closes the `get_conn`
dependency there), so nobody can make progress.

Here the four requests are made slow by a table lock held for 2 seconds (a stand-in for
four slow queries). Run: uv run python loop_freeze.py  (starts its own server)."""
from __future__ import annotations

import subprocess
import sys
import threading
import time

import h1common as H
import httpx
import psycopg

PORT = 18431
URL = f"http://127.0.0.1:{PORT}"
srv = subprocess.Popen([sys.executable, "serve.py", str(PORT), "fresh"], stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try:
            if httpx.get(URL + "/api/health", timeout=2).status_code in (200, 503):
                break
        except httpx.HTTPError:
            time.sleep(0.2)
    bob = httpx.Client(base_url=URL, headers=H.CSRF, timeout=60)
    assert bob.post("/api/login", json={"username": "bob", "password": H.BOB_PW}).status_code == 200
    t0 = time.perf_counter()
    log: list[str] = []

    def call(name: str, fn) -> None:
        s = time.perf_counter()
        try:
            r = fn()
            out = f"{r.status_code} {r.text.strip()[:60]!r}"
        except Exception as exc:  # noqa: BLE001
            out = type(exc).__name__
        log.append(f"{name:<34} sent at {s - t0:5.1f} s, answered after {time.perf_counter() - s:5.1f} s: {out}")

    lock = psycopg.connect(H.DB_URL)
    lock.execute("LOCK TABLE house IN ACCESS EXCLUSIVE MODE")  # held until commit
    threads = [threading.Thread(target=call, args=(f"GET /api/houses #{i + 1} (slow query)", lambda: bob.get("/api/houses"))) for i in range(4)]
    for t in threads:
        t.start()
    time.sleep(1.0)  # the four requests now each hold a pooled connection, waiting in SQL
    anon = httpx.Client(base_url=URL, headers=H.CSRF, timeout=60)
    t_login = threading.Thread(target=call, args=("POST /api/login (right password)", lambda: anon.post("/api/login", json={"username": "carol", "password": H.CAROL_PW})))
    t_login.start()
    time.sleep(1.0)
    lock.commit()  # the slow queries finish now, 2 s after they started
    lock.close()
    t_health = threading.Thread(target=call, args=("GET /api/health", lambda: httpx.get(URL + "/api/health", timeout=60)))
    t_health.start()
    for t in [*threads, t_login, t_health]:
        t.join()
    print("\n".join(sorted(log, key=lambda s: s.split("sent at")[1])))
finally:
    srv.terminate()
    srv.wait()
