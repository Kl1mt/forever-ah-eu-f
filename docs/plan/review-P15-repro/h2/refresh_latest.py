import time
import psycopg
from fah.analytics.latest import refresh_all
with psycopg.connect("postgresql://postgres@127.0.0.1:54329/fah_dev_h2", autocommit=True) as db:
    t = time.perf_counter(); refresh_all(db); print("refresh_all", round(time.perf_counter() - t, 2), "s")
    print(db.execute("select count(*), count(sold_per_day), count(mkt_7d_ago) from sku_latest").fetchone())
