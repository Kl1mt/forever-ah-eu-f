"""h1 review: two (here 8) requests at once that create the same user. Suspicion: 500
instead of 409. Run: uv run python create_race.py"""
from __future__ import annotations

import collections
import subprocess
import sys
import threading
import time

import h1common as H
import httpx

PORT = 18433
URL = f"http://127.0.0.1:{PORT}"
srv = subprocess.Popen([sys.executable, "serve.py", str(PORT), "fresh"], stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try:
            httpx.get(URL + "/api/health", timeout=2)
            break
        except httpx.HTTPError:
            time.sleep(0.2)
    admin = httpx.Client(base_url=URL, headers=H.CSRF, timeout=60, limits=httpx.Limits(max_connections=20))
    assert admin.post("/api/login", json={"username": "admin", "password": H.ADMIN_PW}).status_code == 200
    total = collections.Counter()
    for rnd in range(5):
        codes: list[int] = []
        go = threading.Barrier(8)

        def create(i: int) -> None:
            go.wait()
            name = f"Racer{rnd}" if i % 2 else f"racer{rnd}"  # the same name, two spellings
            codes.append(admin.post("/api/admin/users", json={"username": name, "password": "a long password!"}).status_code)

        ths = [threading.Thread(target=create, args=(i,)) for i in range(8)]
        [t.start() for t in ths]; [t.join() for t in ths]
        total.update(codes)
        print(f"round {rnd + 1}: {sorted(codes)}")
    print("all rounds:", dict(total))
finally:
    srv.terminate()
    srv.wait()
