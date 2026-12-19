"""h1 review: argon2 parameters, Origin variants on a write, CORS preflight, what the
public health check tells. Run: uv run python misc_checks.py"""
import tempfile
from pathlib import Path

import h1common as H
from fah.api import auth

h = auth._hasher
print("argon2:", h.type.name, "time_cost", h.time_cost, "memory_kib", h.memory_cost, "parallelism", h.parallelism, "hash_len", h.hash_len, "salt_len", h.salt_len)
with tempfile.TemporaryDirectory() as tmp, H.env(Path(tmp)) as e:
    bob = e["bob"]
    for origin in ("https://testserver", "http://testserver", "https://TESTSERVER", "https://testserver:8443", "https://testserver.evil.example", "https://evil.example/testserver", "null", ""):
        r = bob.put("/api/settings", json={"budget": 5}, headers={"Origin": origin})
        print(f"Origin {origin!r:42} -> {r.status_code}")
    for value in ("FAH", "fah ", "XMLHttpRequest"):
        print(f"X-Requested-With {value!r} ->", bob.put("/api/settings", json={"budget": 5}, headers={"X-Requested-With": value}).status_code)
    r = e["anon"].options("/api/login", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-requested-with"})
    print("preflight OPTIONS /api/login ->", r.status_code, {k: v for k, v in r.headers.items() if k.lower().startswith("access-control")})
    r = e["anon"].get("/api/session", headers={"Origin": "https://evil.example"})
    print("GET with foreign Origin: CORS headers ->", {k: v for k, v in r.headers.items() if k.lower().startswith("access-control")})
    print("health keys for anyone:", sorted(e["anon"].get("/api/health").json()))
    # a GET never changes state? the only GET with side effects would be a finding
    r = e["bob"].get("/api/logout")
    print("GET /api/logout ->", r.status_code)
