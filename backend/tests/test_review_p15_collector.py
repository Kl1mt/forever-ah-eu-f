"""P15 review, area A.1 (collection, archive, worker loop): one test per finding of
`docs/plan/review-P15.md`. Each failed before its fix for the reason the finding names."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest

from fah.blizzard.client import ApiResponse
from fah.collector import archive, poller
from fah.db.migrate import migrate
from tests.conftest import FIXTURES

TS = datetime(2026, 12, 15, 12, 3, 28, tzinfo=UTC)
HOUR = timedelta(hours=1)
BODIES = {
    "auctions": (FIXTURES / "auctions_111.json").read_bytes(),
    "commodities": (FIXTURES / "commodities_111.json").read_bytes(),
}


class Blizzard:
    """The latest snapshot at `ts`; `calls` lists the kinds that were fetched."""

    def __init__(self, ts: datetime) -> None:
        self.ts = ts
        self.calls: list[str] = []

    def get(
        self, path: str, namespace: str, *, if_modified_since: datetime | None = None
    ) -> ApiResponse:
        kind = "commodities" if path.endswith("/commodities") else "auctions"
        self.calls.append(kind)
        if if_modified_since is not None and if_modified_since >= self.ts:
            return ApiResponse(304, self.ts, b"", 0.0, {})
        return ApiResponse(200, self.ts, BODIES[kind], 0.0, {})


@pytest.fixture
def url(db: psycopg.Connection, db_url: str) -> str:
    migrate(db)
    return db_url


@pytest.fixture
def root(tmp_path: Path) -> Path:
    """The raw archive root; the data directory (state files) is its parent."""
    return tmp_path / "raw"


def _cycle(url: str, client: Any, root: Path) -> list[str]:
    with psycopg.connect(url, autocommit=True) as conn:
        out = poller.poll_all(conn, client, root=root, ruleset_id=2, houses=(111,))
        return [o.status for o in out]


def _auction_rows(url: str) -> list[tuple[Any, ...]]:
    with psycopg.connect(url) as c:
        return c.execute(
            "SELECT ts, prev_ts, flows_done FROM snapshot WHERE kind = 'auctions' ORDER BY ts"
        ).fetchall()


def _archived(root: Path, form: archive.Form = "json") -> list[datetime]:
    return [s.ts for s in archive.list_snapshots(root, form, 111, "auctions")]


# ---------------------------------------------------------------- A-3


@pytest.mark.db
def test_a3_failing_recovery_does_not_stop_the_fetch(url: str, root: Path) -> None:
    """A snapshot left in the archive whose normalized file is damaged: recovery raises
    on every poll. The GET used to be skipped, so the stream's later snapshots were
    never fetched and were lost when Blizzard replaced them."""
    client = Blizzard(TS)
    assert _cycle(url, client, root) == ["processed", "processed"]
    t1, t2 = TS + HOUR, TS + 2 * HOUR
    archive.write_raw_json(root, 111, "auctions", t1, BODIES["auctions"])
    norm = archive.snapshot_path(root, "norm", 111, "auctions", t1)
    norm.parent.mkdir(parents=True, exist_ok=True)
    norm.write_bytes(b"not a parquet file")

    client.ts, client.calls = t2, []
    assert _cycle(url, client, root) == ["error", "processed"]
    assert client.calls == ["auctions", "commodities"]  # the GET happened
    assert _archived(root) == [TS, t1, t2]  # and the new body is kept
    # not processed ahead of the older snapshot: recovery works in time order
    assert _auction_rows(url) == [(TS, None, False)]
    with psycopg.connect(url) as c:
        status, detail = c.execute(
            "SELECT status, detail FROM job_run WHERE job = 'poll' ORDER BY job_run_id DESC LIMIT 1"
        ).fetchone()  # type: ignore[misc]
    assert status == "failed"
    assert detail["streams"][0]["status"] == "error"
    assert detail["streams"][0]["error"].startswith("recovery failed: ")

    # Blizzard answers 304 now; the failing recovery is still reported
    assert _cycle(url, client, root) == ["error", "not_modified"]
    # the damaged file is removed: the backlog is processed from the raw bodies, in order
    norm.unlink()
    assert _cycle(url, client, root) == ["not_modified", "not_modified"]
    assert _auction_rows(url) == [(TS, None, False), (t1, TS, True), (t2, t1, True)]
    assert _archived(root, "norm") == [TS, t1, t2]


@pytest.mark.db
def test_a3_cut_body_is_not_archived_while_recovery_fails(url: str, root: Path) -> None:
    """The archive-only path keeps the rule of `run.ingest`: a body that is not JSON is
    not archived, so `If-Modified-Since` stays put and the snapshot is fetched again."""
    client = Blizzard(TS)
    assert _cycle(url, client, root) == ["processed", "processed"]
    t1, t2 = TS + HOUR, TS + 2 * HOUR
    archive.write_raw_json(root, 111, "auctions", t1, BODIES["auctions"])
    norm = archive.snapshot_path(root, "norm", 111, "auctions", t1)
    norm.parent.mkdir(parents=True, exist_ok=True)
    norm.write_bytes(b"not a parquet file")

    class Cut(Blizzard):
        def get(
            self, path: str, namespace: str, *, if_modified_since: datetime | None = None
        ) -> ApiResponse:
            r = super().get(path, namespace, if_modified_since=if_modified_since)
            cut = path.endswith("/111") and r.status == 200
            return (
                ApiResponse(200, r.last_modified, r.body[: len(r.body) // 2], 0.0, {}) if cut else r
            )

    assert _cycle(url, Cut(t2), root) == ["error", "processed"]
    assert _archived(root) == [TS, t1]
    client.ts = t2
    assert _cycle(url, client, root) == ["error", "not_modified"]
    assert _archived(root) == [TS, t1, t2]
