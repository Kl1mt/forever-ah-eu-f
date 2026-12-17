"""Mark every account of the seeded database as through the setup wizard (P12), so page
checks written before P12 land on their page instead of `/welcome`. The P12 check
(`frontend/e2e/onboarding.cjs`) uses a fresh account of its own.

    DATABASE_URL=... uv run python -m tests.seed_onboarded
"""

from __future__ import annotations

import os

import psycopg

from fah.db import users

DONE = {"wizard_done": True, "dismissed": True, "confirmed": [], "seen_news": "2999-12-31"}


def finish(db: psycopg.Connection) -> int:
    ids = [int(r[0]) for r in db.execute("SELECT user_id FROM app_user")]
    for uid in ids:
        users.write_settings(db, uid, {"onboarding": DONE})
    return len(ids)


def main() -> None:
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        print(f"onboarding finished for {finish(db)} accounts")


if __name__ == "__main__":
    main()
