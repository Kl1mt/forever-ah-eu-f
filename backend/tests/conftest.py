from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def _database_url() -> str | None:
    return os.environ.get("DATABASE_URL") or None


@pytest.fixture
def db_url() -> str:
    return require_db_url()


def require_db_url() -> str:
    """The test database URL, or skip (also for module-scoped fixtures)."""
    url = _database_url()
    if url is None:
        pytest.skip("DATABASE_URL not set: start one with scripts/dev-db.sh (db tests skipped)")
    try:
        with psycopg.connect(url, connect_timeout=3):
            pass
    except psycopg.OperationalError as exc:
        pytest.skip(f"database not reachable ({type(exc).__name__}); run scripts/dev-db.sh")
    return url


@pytest.fixture
def db(db_url: str) -> Iterator[psycopg.Connection]:
    """A connection to a freshly emptied public schema."""
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
        yield conn
