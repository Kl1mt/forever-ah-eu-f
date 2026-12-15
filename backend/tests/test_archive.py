from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from fah.collector import archive as ar
from fah.pipeline.normalize import normalize
from tests.conftest import FIXTURES

TS = datetime(2026, 12, 15, 12, 3, 28, tzinfo=UTC)


def test_paths() -> None:
    root = Path("/x/raw")
    assert ar.snapshot_path(root, "json", 111, "auctions", TS) == Path(
        "/x/raw/json/111/auctions/2026-12-15/120328.json.zst"
    )
    assert ar.snapshot_path(root, "norm", 117, "commodities", TS).name == "120328.parquet"
    with pytest.raises(ValueError, match="aware"):
        ar.snapshot_path(root, "json", 1, "auctions", TS.replace(tzinfo=None))


def test_round_trip(tmp_path: Path) -> None:
    body = (FIXTURES / "auctions_111.json").read_bytes()
    p = ar.write_raw_json(tmp_path, 111, "auctions", TS, body)
    assert ar.read_raw_json(p) == body
    assert ar.raw_json_size(p) == len(body)
    frame, _ = normalize(body, "auctions")
    q = ar.write_norm(tmp_path, 111, "auctions", TS, frame.reverse())
    back = ar.read_norm(q)
    assert back.equals(frame)  # stored sorted
    assert not list(q.parent.glob(".*"))  # no temp files left


def test_atomic_write_failure_leaves_nothing(tmp_path: Path) -> None:
    target = tmp_path / "a" / "f.bin"

    def boom(tmp: Path) -> None:
        tmp.write_bytes(b"partial")
        raise OSError("disk full")

    with pytest.raises(OSError, match="disk full"):
        ar.atomic_write(target, boom)
    assert not target.exists()
    assert list(target.parent.iterdir()) == []


def test_list_iter_and_prune(tmp_path: Path) -> None:
    frame, _ = normalize((FIXTURES / "commodities_111.json").read_bytes(), "commodities")
    times = [TS - timedelta(days=d, hours=h) for d in (0, 2, 5) for h in (0, 1)]
    for ts in times:
        ar.write_norm(tmp_path, 114, "commodities", ts, frame)
        ar.write_raw_json(tmp_path, 114, "commodities", ts, b"{}")
    (tmp_path / "norm/114/commodities/2026-12-15/.junk.tmp-1").write_bytes(b"x")

    snaps = ar.list_snapshots(tmp_path, "norm", 114, "commodities")
    assert [s.ts for s in snaps] == sorted(times)
    after = ar.list_snapshots(tmp_path, "norm", 114, "commodities", after=TS - timedelta(days=2))
    assert [s.ts for s in after] == [TS - timedelta(hours=1), TS]
    got = list(ar.iter_norm(tmp_path, 114, "commodities", until=TS - timedelta(days=4)))
    assert [ts for ts, _ in got] == sorted(times)[:2] and got[0][1].height == 300

    assert ar.prune(tmp_path, "json", 3, TS) == {"files": 2, "dirs": 1}  # 5 days old
    assert len(ar.list_snapshots(tmp_path, "json", 114, "commodities")) == 4
    assert ar.prune(tmp_path, "norm", 1, TS)["dirs"] == 2
    assert [s.ts for s in ar.list_snapshots(tmp_path, "norm", 114, "commodities")] == [
        TS - timedelta(hours=1),
        TS,
    ]
    assert ar.dir_size(tmp_path / "norm") > 0
