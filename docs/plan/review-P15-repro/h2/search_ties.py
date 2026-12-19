import sys
sys.path.insert(0, "/tmp/claude-0/s/086641157894/scratchpad/h2/repro")
from urllib.parse import quote
from devclient import client
names = sys.argv[1:]
with client() as c:
    for name in names:
        prev = None
        for limit in (1, 2, 3, 5, 20, 50):
            ids = [r["item_id"] for r in c.get(f"/api/items/search?q={quote(name)}&limit={limit}").json()["items"]]
            same = [r for r in ids]
            note = ""
            if prev is not None and ids[: len(prev)] != prev:
                note = "  <-- the shorter list is not the start of this one"
            print(name, limit, ids[:8], note)
            prev = ids
