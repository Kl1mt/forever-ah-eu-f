"""Check (no finding): realm bins on the two clock-change days of 2027."""
from datetime import UTC, datetime, timedelta

import numpy as np

from fah.analytics.series import HOUR, realm_bins, realm_day, day_start
from fah.strategy import strategies as st

for day in ("2027-03-27", "2027-10-30"):
    t0 = datetime.fromisoformat(day + "T22:00:00+00:00")
    slots = np.array([int((t0 + timedelta(hours=k)).timestamp()) // HOUR for k in range(30)])
    how, hod, days = realm_bins(slots)
    print(day, "hod", hod.tolist())
    print(day, "how", how.tolist())
    for k in (0, 2, 3, 4, 27):
        t = t0 + timedelta(hours=k)
        assert st.realm_hour(t, "weekly") == how[k], (t, st.realm_hour(t, "weekly"), how[k])
        assert st.realm_hour(t, "daily") == hod[k]
# length of the realm day
for d in ("2027-03-28", "2027-10-31", "2027-06-01"):
    from datetime import date
    dd = date.fromisoformat(d)
    print(d, "hours in realm day:", (day_start(dd + timedelta(days=1)) - day_start(dd)).total_seconds() / 3600)
# next window on the spring day for the hour that does not exist (Sunday 02:00 = how 146)
now = datetime(2027, 3, 28, 0, 30, tzinfo=UTC)
print("next weekly 146:", st.next_window_start(now, "weekly", 146), "next daily 2:", st.next_window_start(now, "daily", 2))
now = datetime(2027, 10, 30, 23, 30, tzinfo=UTC)
print("autumn daily 2:", st.next_window_start(now, "daily", 2), "in window:", st.in_buy_window(datetime(2027,10,31,1,10,tzinfo=UTC), "daily", 2))
