"""Plain SQL migration runner (spec 02).

Files `migrations/NNNN_name.sql` are applied in order, each in its own transaction,
and recorded in `schema_migrations(version, name, checksum, applied_at)`. A merged
migration is never edited: a changed checksum is an error.
"""

from __future__ import annotations

import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import psycopg

log = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).parent / "migrations"
_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")
# Arbitrary constant: serialises concurrent `fah migrate` runs.
_LOCK_ID = 0x46414801


class MigrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    sql: str

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode()).hexdigest()


def discover(directory: Path = MIGRATIONS_DIR) -> list[Migration]:
    migrations: list[Migration] = []
    for path in sorted(directory.glob("*.sql")):
        m = _NAME.match(path.name)
        if not m:
            raise MigrationError(f"bad migration file name: {path.name}")
        migrations.append(Migration(int(m.group(1)), m.group(2), path.read_text("utf-8")))
    versions = [m.version for m in migrations]
    if len(set(versions)) != len(versions):
        raise MigrationError("duplicate migration version")
    return migrations


def migrate(conn: psycopg.Connection, directory: Path = MIGRATIONS_DIR) -> list[int]:
    """Apply pending migrations. Returns the versions applied."""
    migrations = discover(directory)
    # The lock comes first: two first runs at once would both create the table, and
    # `CREATE TABLE IF NOT EXISTS` does not make that safe (P15).
    conn.execute("SELECT pg_advisory_lock(%s)", (_LOCK_ID,))
    try:
        with conn.transaction():
            conn.execute(
                """CREATE TABLE IF NOT EXISTS schema_migrations (
                       version    INT PRIMARY KEY,
                       name       TEXT NOT NULL,
                       checksum   TEXT NOT NULL,
                       applied_at timestamptz NOT NULL DEFAULT now())"""
            )
        rows = conn.execute("SELECT version, checksum FROM schema_migrations").fetchall()
        applied = {int(v): str(c) for v, c in rows}
        known = {m.version for m in migrations}
        missing = sorted(set(applied) - known)
        if missing:
            raise MigrationError(f"database has migrations unknown to this code: {missing}")
        # Migrations run in number order everywhere: a file numbered below one that is
        # already applied would run after it here and before it in a new database (P15).
        newest = max(applied, default=0)
        late = [
            f"{m.version:04d}_{m.name}"
            for m in migrations
            if m.version < newest and m.version not in applied
        ]
        if late:
            raise MigrationError(
                f"not applied, but numbered below the applied {newest:04d}: {late};"
                " give them the next free numbers"
            )
        done: list[int] = []
        for m in migrations:
            if m.version in applied:
                if applied[m.version] != m.checksum:
                    raise MigrationError(
                        f"migration {m.version:04d}_{m.name} changed after it was applied"
                    )
                continue
            with conn.transaction():
                conn.execute(m.sql.encode())
                conn.execute(
                    "INSERT INTO schema_migrations (version, name, checksum) VALUES (%s, %s, %s)",
                    (m.version, m.name, m.checksum),
                )
            log.info("applied migration %04d_%s", m.version, m.name)
            done.append(m.version)
        return done
    finally:
        conn.execute("SELECT pg_advisory_unlock(%s)", (_LOCK_ID,))
