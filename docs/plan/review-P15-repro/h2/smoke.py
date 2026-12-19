import sys
sys.path.insert(0, "/tmp/claude-0/s/086641157894/scratchpad/h2/repro")
from devclient import client
with client() as c:
    for u in ["/api/market?limit=2", "/api/items/search?q=ore&limit=3", "/api/houses", "/api/market/classes"]:
        r = c.get(u)
        print(u, r.status_code, r.headers.get("server-timing"), r.text[:300].replace("\n", " "))
