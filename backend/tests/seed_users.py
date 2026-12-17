"""Seed the P09 page-check house (`tests.seed_crafting`) plus a second user for the P09B
page checks and screenshots. Not used by the tests.

    DATABASE_URL=... DATA_DIR=... uv run python -m tests.seed_users

The admin (user 1, password from APP_PASSWORD_HASH at the API start) keeps the P08/P09
settings: budget 2,000 g, aggressive, two characters. `bob` (password BOB_PASSWORD,
default `bob-password-123`) gets 50 g, conservative and one Leatherworking character; `carol`
is disabled. Crafting is recalculated for every user at the end.
"""

from __future__ import annotations

import os

import psycopg

from fah.api.auth import hash_password
from fah.db import users
from fah.strategy import craft_job
from tests import seed_crafting, seed_onboarded

BOB_PASSWORD = os.environ.get("BOB_PASSWORD", "bob-password-123")


def main() -> None:
    seed_crafting.main()
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
        bob = users.create_user(db, "bob", hash_password(BOB_PASSWORD))
        users.write_settings(
            db,
            bob.user_id,
            {
                "budget": 500_000,
                "risk_profile": "conservative",
                "characters": [
                    {"name": "Bobtail", "house_id": 111, "professions": [{"id": 165, "skill": 150}]}
                ],
            },
        )
        carol = users.create_user(db, "carol", hash_password("carol-password-123"))
        users.update_flags(db, carol.user_id, disabled=True)
        seed_onboarded.finish(db)
        # crafting per user (P09B): the admin's, bob's and the shared run
        print(craft_job.run_house(db, 111))
    print("users: admin, bob, carol (disabled)")


if __name__ == "__main__":
    main()
