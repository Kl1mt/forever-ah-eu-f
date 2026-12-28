"""Seed one house with the transmutes for the page check `frontend/e2e/transmutes.cjs`. Not used
by the tests.

    DATABASE_URL=... uv run python -m tests.seed_transmutes

Replaces the public schema of $DATABASE_URL with the prices of `tests.transmute_seed`. The users
all have the password $DEV_PASSWORD (default as in `scripts/dev-stack.sh`) and a budget of 1,000g:

- `admin`: two alchemists of 300 on this house and one on the other faction's;
- `solo`: one alchemist; with 300g of stock, so that every figure of the plan is long;
- `miner`: one alchemist who can smelt;
- `novice`: one alchemist of 150, below what Arcanite needs.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime

import psycopg

from fah.api import auth
from fah.db import users
from fah.db.migrate import migrate
from fah.strategy import craft_job
from tests.seed_onboarded import finish
from tests.transmute_seed import MINING, alchemist, seed_transmutes, teach_arcanite

CREWS = {
    "admin": [alchemist("Aldra"), alchemist("Brim"), alchemist("Horim", house=114)],
    "solo": [alchemist("Corvin")],
    "miner": [alchemist("Dorle", 300, MINING)],
    "novice": [alchemist("Emmo", 150)],
}


def main() -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    password = auth.hash_password(os.environ.get("DEV_PASSWORD", "dev-password-123"))
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        db.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        migrate(db)
        seed_transmutes(db, now)
        teach_arcanite(db)
        for name, crew in CREWS.items():
            uid = 1 if name == "admin" else users.create_user(db, name, password).user_id
            users.write_settings(db, uid, {"characters": crew, "budget": 10_000_000})
        # what `write_settings` does not take: the prices are made for a profit of a few silver
        db.execute("INSERT INTO setting (key, value) VALUES ('min_profit', '1')")
        finish(db)
        craft_job.run_house(db, 111, now)
        print("seeded: " + ", ".join(CREWS))


if __name__ == "__main__":
    main()
