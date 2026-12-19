"""Every route of the app, called without a session, as a normal user, as a flagged user
and as an admin; unsafe methods also without the CSRF header and with a foreign Origin.
Prints one line per (method, path). Run: cd wt/backend && uv run python <this file>."""
from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

import h1common as H
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from starlette.routing import Mount

UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}

with tempfile.TemporaryDirectory() as tmp, H.env(Path(tmp)) as e:
    app = e["app"]
    rows = []
    others = []
    def walk(routes_):
        for r in routes_:
            if isinstance(r, APIRoute):
                for m in sorted(r.methods):
                    rows.append((m, r.path))
            elif hasattr(r, "original_router"):
                walk(r.original_router.routes)
            else:
                others.append((type(r).__name__, getattr(r, "path", "?")))

    walk(app.routes)
    print("non-API routes:", others)
    print(f"{len(rows)} (method, path) pairs")
    print("method path | anon | bob | carol(flagged) | admin | no-csrf-header | foreign-origin")
    bad = []
    for m, path in rows:
        url = re.sub(r"\{[^}]+\}", "1", path)
        out = []
        for who in ("anon", "bob", "carol", "admin"):
            c: TestClient = e[who]
            if path in ("/api/logout", "/api/password") and who != "anon":
                # do not end the sessions used below: call without changing anything
                if path == "/api/logout":
                    out.append("skip")
                    continue
            r = c.request(m, url, json={} if m in UNSAFE else None)
            out.append(str(r.status_code) + (":" + r.json().get("error", "")[:28] if r.status_code in (401, 403) else ""))
        if m in UNSAFE:
            a: TestClient = e["admin"]
            r1 = a.request(m, url, json={}, headers={"X-Requested-With": ""})
            r2 = a.request(m, url, json={}, headers={"Origin": "https://evil.example"})
            out += [str(r1.status_code), str(r2.status_code)]
            if r1.status_code != 403 or r2.status_code != 403:
                bad.append((m, path, "csrf", r1.status_code, r2.status_code))
        else:
            out += ["-", "-"]
        print(m, path, "|", " | ".join(out))
        pub = (path, m) in {("/api/health", "GET"), ("/api/login", "POST")}
        if not pub and not out[0].startswith("401") and path != "/api/{path:path}":
            bad.append((m, path, "anon answered", out[0]))
        if not pub and path not in ("/api/session", "/api/password", "/api/logout", "/api/{path:path}") and "password_change_required" not in out[2]:
            bad.append((m, path, "flagged user answered", out[2]))
    print("PROBLEMS:", bad)
    for p in ("/docs", "/redoc", "/openapi.json", "/api/docs", "/api/openapi.json", "/api/redoc"):
        print(p, e["anon"].get(p).status_code, e["admin"].get(p).status_code)
