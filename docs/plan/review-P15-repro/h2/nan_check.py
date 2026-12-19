import sys
sys.path.insert(0, "/tmp/claude-0/s/086641157894/scratchpad/h2/repro")
from devclient import client
with client() as c:
    for u in ("/api/market?max_z=nan", "/api/market?min_sold=nan", "/api/opportunities?min_conf=nan"):
        print(c.get(u).status_code, u)
