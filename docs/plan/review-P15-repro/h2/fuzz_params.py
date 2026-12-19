"""Calls every data endpoint with wrong, extreme and odd parameters on the private copy of
the dev dataset and prints every answer that is an HTTP 500 (or raised)."""
from __future__ import annotations

import sys
from urllib.parse import quote

sys.path.insert(0, "/tmp/claude-0/s/086641157894/scratchpad/h2/repro")
from devclient import client

BIG = str(10**30)
I64 = str(2**63)  # one over bigint
I32 = str(2**31)
LONG = "a" * 10_000
INTS = ["abc", "-1", "0", "1.5", "nan", I32, I64, BIG, "", " 1", "0x10", "١٢"]
SKU_OK = 30516


def urls() -> list[str]:
    out: list[str] = []
    # search
    for q in ["", " ", "%20%20", LONG, "a" * 100, "%25", "_", "%5C", "%00", "a%00b", "'", "²", "①",
              "123456789", "1234567890", "9" * 30, "%F0%9F%98%80", "٣"]:
        out.append(f"/api/items/search?q={q}")
    for v in INTS:
        out.append(f"/api/items/search?q=ore&limit={v}")
        out.append(f"/api/items/search?q=ore&house={v}")
    # market
    for name in ["limit", "offset", "house", "class", "subclass", "quality"]:
        for v in INTS:
            out.append(f"/api/market?{name}={v}")
    for v in ["nan", "inf", "-inf", "1e400", "abc", "-1", "1e308", ""]:
        out.append(f"/api/market?min_sold={v}")
        out.append(f"/api/market?max_z={v}")
    for q in ["", " ", LONG, "%25", "_", "%5C", "%00", "a%00b", "'", "²", "①", "٣", "9" * 30]:
        out.append(f"/api/market?q={q}")
    for v in ["x", "name;drop", LONG, "value", "fv", "z", "tier", "seas_amp", "%00"]:
        out.append(f"/api/market?sort={v}")
        out.append(f"/api/market?sort={v}&order=asc")
    for v in ["up", "", "ASC"]:
        out.append(f"/api/market?order={v}")
    for v in ["maybe", "2", ""]:
        out.append(f"/api/market?watch={v}")
    for v in ["E", "ABCDA", "", "a"]:
        out.append(f"/api/market?tier={v}")
    for v in ["x", "", "daily"]:
        out.append(f"/api/market?cycle={v}")
        out.append(f"/api/market?kind={v}")
    for v in INTS:
        out.append(f"/api/market/classes?house={v}")
    # sparks
    for v in ["", ",", "a", "1,,2", "1;2", "-1", "1.5", BIG, I64, ",".join([BIG] * 60), "1," * 201,
              ",".join(str(i) for i in range(1, 202)), "%00", " 1 , 2 ", "١٢", "1e3", "0x1", "1_0", "+5"]:
        out.append(f"/api/sparks?skus={v}")
    out.append("/api/sparks")
    for v in INTS:
        out.append(f"/api/sparks?skus={SKU_OK}&house={v}")
    # sku paths
    for sid in ["abc", "-1", "0", "1.5", I32, I64, BIG, "%00", " ", "nan"]:
        for tail in ["", "/history", "/book", "/houses", "/seasonality", "/forecast", "/tooltip"]:
            out.append(f"/api/sku/{sid}{tail}")
    for v in INTS:
        for tail in ["", "/history", "/book", "/seasonality", "/forecast"]:
            out.append(f"/api/sku/{SKU_OK}{tail}?house={v}")
    # history
    times = ["abc", "", "2026-12-15", "2026-12-15T10:00:00", "2026-12-15T10:00:00Z",
             "2026-12-15T10:00:00%2B02:00", "0001-01-01T00:00:00Z", "9999-12-31T23:59:59Z",
             "0001-01-01T00:00:00%2B14:00", "9999-12-31T23:59:59-14:00", "0", "-1", "1e10", "1e20",
             "99999999999", "253402300800", "nan", "inf", "2026-13-45T00:00:00Z", "2026-12-15T10:00:00.123456789Z",
             "2026-12-15T24:00:00Z", "10000-01-01T00:00:00Z", "-0001-01-01T00:00:00Z", "1766000000", "1766000000000"]
    for t in times:
        for res in ["auto", "hour", "day"]:
            out.append(f"/api/sku/{SKU_OK}/history?from={t}&res={res}")
            out.append(f"/api/sku/{SKU_OK}/history?to={t}&res={res}")
    for res in ["auto", "hour", "day", "week", ""]:
        out.append(f"/api/sku/{SKU_OK}/history?from=2026-12-16T00:00:00Z&to=2026-12-15T00:00:00Z&res={res}")
        out.append(f"/api/sku/{SKU_OK}/history?from=0001-01-01T00:00:00Z&to=9999-12-31T23:59:59Z&res={res}")
        out.append(f"/api/sku/{SKU_OK}/history?from=2026-12-15T00:00:00Z&to=2026-12-15T00:00:00Z&res={res}")
        out.append(f"/api/sku/{SKU_OK}/history?from=2000-01-01T00:00:00Z&res={res}")
        out.append(f"/api/sku/{SKU_OK}/history?to=2000-01-01T00:00:00Z&res={res}")
        out.append(f"/api/sku/{SKU_OK}/history?from=2030-01-01T00:00:00Z&res={res}")
    # book
    for name in ["limit", "offset", "house"]:
        for v in INTS:
            out.append(f"/api/sku/{SKU_OK}/book?{name}={v}")
    for v in ["x", "qty", "price", ""]:
        out.append(f"/api/sku/{SKU_OK}/book?sort={v}")
    for v in ["up", "", "asc", "desc"]:
        out.append(f"/api/sku/{SKU_OK}/book?order={v}")
    # watchlist
    for name in ["limit", "offset", "house"]:
        for v in INTS:
            out.append(f"/api/watchlist?{name}={v}")
    for v in ["x", "name", "house_id", "added_at"]:
        out.append(f"/api/watchlist?sort={v}")
    # opportunities, plan
    for v in ["x", "", "dip", "craft", LONG, "%00", "DIP"]:
        out.append(f"/api/opportunities?strategy={v}")
    for v in INTS:
        out.append(f"/api/opportunities?house={v}")
        out.append(f"/api/opportunities?sku={v}")
    for v in ["nan", "inf", "-1", "2", "0", "1", "0.5", "abc", "1e-400", ""]:
        out.append(f"/api/opportunities?min_conf={v}")
    out.append("/api/plan")
    out.append("/api/plan?x=1")
    # crafting
    for name in ["house", "profession"]:
        for v in INTS:
            out.append(f"/api/crafting?{name}={v}")
    for v in ["nan", "inf", "-1", "abc", "1e400", ""]:
        out.append(f"/api/crafting?min_sold={v}")
    for q in ["", " ", LONG, "%25", "%00", "'", "a" * 100]:
        out.append(f"/api/crafting?q={q}")
    for v in ["x", "today", "fair", ""]:
        out.append(f"/api/crafting?basis={v}")
        out.append(f"/api/crafting?basis={v}&profitable=true")
    for v in ["maybe", "true", "1", ""]:
        out.append(f"/api/crafting?mine={v}")
        out.append(f"/api/crafting?profitable={v}")
    for rid in ["abc", "-1", "0", I32, I64, BIG, "1.5"]:
        out.append(f"/api/recipes/{rid}")
        out.append(f"/api/items/{rid}/recipes")
        out.append(f"/api/items/{rid}/recipes?house=999")
    for v in INTS:
        out.append(f"/api/recipes/1?house={v}")
        out.append(f"/api/items/2589/recipes?house={v}")
    out += ["/api/help/values", "/api/help/values?x=" + LONG, "/api/houses", "/api/houses?house=abc"]
    return out


def main() -> None:
    bad = 0
    n = 0
    statuses: dict[int, int] = {}
    with client() as c:
        for u in urls():
            n += 1
            try:
                r = c.get(u)
                code, text = r.status_code, r.text[:160].replace("\n", " ")
            except Exception as exc:  # noqa: BLE001
                code, text = 599, f"raised {type(exc).__name__}: {exc}"[:200]
            statuses[code] = statuses.get(code, 0) + 1
            if code >= 500:
                bad += 1
                shown = u if len(u) < 130 else u[:110] + f"...({len(u)} chars)"
                print(code, shown, "->", text)
        # bodies
        bodies = [
            ("PUT", "/api/watchlist", b'{"sku_id": 30516, "note": "a\\u0000b"}'),
            ("PUT", "/api/watchlist", b'{"sku_id": 1e400}'),
            ("PUT", "/api/watchlist", ('{"sku_id": %s}' % BIG).encode()),
            ("PUT", "/api/watchlist", ('{"sku_id": %s}' % I64).encode()),
            ("PUT", "/api/watchlist", ('{"sku_id": 30516, "house_id": %s}' % BIG).encode()),
            ("PUT", "/api/watchlist", b'[1]'),
            ("PUT", "/api/watchlist", b'{"sku_id": NaN}'),
            ("PUT", "/api/watchlist", b'\xff\xfe'),
            ("PUT", "/api/watchlist", b'{"sku_id": 30516, "note": "\\ud800"}'),
            ("PUT", "/api/watchlist", b'[' * 100000),
            ("POST", "/api/feedback", b'{"body": "a\\u0000b"}'),
            ("POST", "/api/feedback", b'{"body": "ok", "page": "/x\\u0000y"}'),
            ("POST", "/api/feedback", b'{"body": "\\ud800"}'),
            ("DELETE", "/api/watchlist?sku_id=" + BIG, b""),
            ("DELETE", "/api/watchlist?sku_id=abc", b""),
            ("DELETE", "/api/watchlist", b""),
        ]
        for method, u, body in bodies:
            n += 1
            try:
                r = c.request(method, u, content=body, headers={"content-type": "application/json"})
                code, text = r.status_code, r.text[:160].replace("\n", " ")
            except Exception as exc:  # noqa: BLE001
                code, text = 599, f"raised {type(exc).__name__}: {exc}"[:200]
            statuses[code] = statuses.get(code, 0) + 1
            if code >= 500:
                bad += 1
                print(code, method, u, body[:50], "->", text)
    print(f"{n} requests, {bad} server errors; statuses {dict(sorted(statuses.items()))}")


main()
