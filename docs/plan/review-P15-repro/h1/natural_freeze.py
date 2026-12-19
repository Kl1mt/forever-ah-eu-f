"""h1 review: does the freeze of loop_freeze.py happen without a helper lock? The dev
dataset (copy fah_dev_h1), one user loading pages (12 parallel GETs, as a browser over
HTTP/2 sends them) while another person logs in. Counts logins slower than 5 seconds.
Run: uv run python natural_freeze.py [rounds]"""
from __future__ import annotations

import os
import subprocess
import sys
import threading
import time

import h1common as H
import httpx
import psycopg

DEV = "postgresql://postgres@127.0.0.1:54329/fah_dev_h1"
PORT = 18432
URL = f"http://127.0.0.1:{PORT}"
ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 15
PAGE = ["/api/market?limit=200", "/api/opportunities", "/api/plan", "/api/crafting", "/api/positions",
        "/api/market?kind=gear&limit=200", "/api/market?sort=sold_per_day&limit=200", "/api/houses",
        "/api/settings", "/api/onboarding", "/api/alerts/events", "/api/market/classes"]

from fah.api import auth  # noqa: E402
from fah.db import users  # noqa: E402

with psycopg.connect(DEV, autocommit=True) as db:
    for name, pw in (("bob", H.BOB_PW), ("dave", "dave's long password")):
        if users.find_user(db, name) is None:
            users.create_user(db, name, auth.hash_password(pw))
env = {**os.environ, "H1_DB": DEV}
code = (
    "import sys, tempfile; from pathlib import Path; import h1common as H; import uvicorn;"
    "from fah.api.app import create_app; from fah.config import Secret, Settings;"
    f"st = Settings(database_url=Secret('{DEV}'), data_dir=Path(tempfile.mkdtemp()), session_secret=Secret(H.SECRET), cookie_secure=False);"
    f"uvicorn.run(create_app(st), host='127.0.0.1', port={PORT}, log_level='warning', proxy_headers=False, access_log=False)"
)
srv = subprocess.Popen([sys.executable, "-c", code], stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try:
            httpx.get(URL + "/api/health", timeout=2)
            break
        except httpx.HTTPError:
            time.sleep(0.2)
    bob = httpx.Client(base_url=URL, headers=H.CSRF, timeout=90, limits=httpx.Limits(max_connections=20))
    assert bob.post("/api/login", json={"username": "bob", "password": H.BOB_PW}).status_code == 200
    # how long one page load takes when nothing else happens
    t = time.perf_counter()
    ths = [threading.Thread(target=bob.get, args=(p,)) for p in PAGE]
    [x.start() for x in ths]; [x.join() for x in ths]
    print(f"one page load of {len(PAGE)} parallel requests: {time.perf_counter() - t:.2f} s")
    slow = []
    for n in range(ROUNDS):
        res: dict[str, float] = {}

        def get(p: str) -> None:
            s = time.perf_counter()
            r = bob.get(p)
            res[p] = time.perf_counter() - s
            res["status " + p] = r.status_code

        def log_in() -> None:
            s = time.perf_counter()
            r = httpx.post(URL + "/api/login", headers=H.CSRF, json={"username": "dave", "password": "dave's long password"}, timeout=90)
            res["login"] = time.perf_counter() - s
            res["login_status"] = r.status_code

        ths = [threading.Thread(target=get, args=(p,)) for p in PAGE]
        lt = threading.Thread(target=log_in)
        [x.start() for x in ths]
        time.sleep(0.01 + 0.015 * (n % 6))  # the login lands a little after the page load starts
        lt.start()
        [x.join() for x in [*ths, lt]]
        line = f"round {n + 1}: login {res['login']:.1f} s -> {int(res['login_status'])}; slowest GET {max(v for k, v in res.items() if k.startswith("/")):.1f} s"
        bad = sorted(f"{k[7:]} {v}" for k, v in res.items() if k.startswith("status ") and v != 200)
        line += f"; GETs not 200: {bad}" if bad else ""
        if res["login"] > 5:
            slow.append(line)
        print(line)
        time.sleep(6.5)  # stay under the 600 requests a minute per user
    print(f"{len(slow)} of {ROUNDS} logins froze the API")
finally:
    srv.terminate()
    srv.wait()
