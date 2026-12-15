"""Database access: connections and the SQL migration runner."""

from __future__ import annotations

import psycopg

from fah.config import Settings


def connect(settings: Settings) -> psycopg.Connection:
    """Autocommit connection; callers open transactions explicitly."""
    settings.require_database()
    return psycopg.connect(settings.database_url.get(), autocommit=True)
