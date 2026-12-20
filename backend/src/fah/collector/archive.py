"""Raw archive (spec 01 section 3): the untouched body as `.json.zst` and the
normalized rows as Parquet, one file per stream snapshot, written atomically.

Layout under `{data_dir}/raw/`:
    json/{house}/{kind}/{YYYY-MM-DD}/{HHMMSS}.json.zst
    norm/{house}/{kind}/{YYYY-MM-DD}/{HHMMSS}.parquet
Dates and times are UTC (the snapshot's `Last-Modified`).
"""

from __future__ import annotations

import logging
import os
import shutil
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal

import polars as pl
import zstandard

log = logging.getLogger(__name__)

Form = Literal["json", "norm"]
_SUFFIX: dict[Form, str] = {"json": ".json.zst", "norm": ".parquet"}
JSON_ZSTD_LEVEL = 6
NORM_ZSTD_LEVEL = 9
RAW_JSON_RETENTION_DAYS = 3
# A file the pipeline has not processed yet is kept past its retention, at most this
# many days: the upper limit that keeps the disk of a broken server bounded (raw JSON
# is 159 MB a day on the VPS, so 2.2 GB instead of 0.5 GB at the worst).
UNPROCESSED_KEEP_DAYS = 14


@dataclass(frozen=True)
class ArchivedSnapshot:
    house: int
    kind: str
    ts: datetime
    path: Path


def archive_root(data_dir: Path) -> Path:
    return data_dir / "raw"


def snapshot_path(root: Path, form: Form, house: int, kind: str, ts: datetime) -> Path:
    if ts.tzinfo is None:
        raise ValueError("ts must be timezone-aware")
    u = ts.astimezone(UTC)
    return (
        root
        / form
        / str(house)
        / kind
        / u.strftime("%Y-%m-%d")
        / (u.strftime("%H%M%S") + _SUFFIX[form])
    )


def atomic_write(path: Path, write: Callable[[Path], None]) -> None:
    """Call `write(tmp)` and rename the result into place; fsync file and directory.
    A crash leaves either the old state or the complete new file, never a partial one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    try:
        write(tmp)
        with open(tmp, "rb+") as fh:
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    dir_fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def write_raw_json(root: Path, house: int, kind: str, ts: datetime, body: bytes) -> Path:
    path = snapshot_path(root, "json", house, kind, ts)
    data = zstandard.ZstdCompressor(level=JSON_ZSTD_LEVEL, write_content_size=True).compress(body)

    def write(tmp: Path) -> None:
        tmp.write_bytes(data)

    atomic_write(path, write)
    return path


def read_raw_json(path: Path) -> bytes:
    return zstandard.ZstdDecompressor().decompress(path.read_bytes())


def raw_json_size(path: Path) -> int | None:
    """Decoded size of an archived body, from the zstd frame header (no decompression)."""
    with open(path, "rb") as fh:
        head = fh.read(18)
    try:
        size = zstandard.frame_content_size(head)
    except zstandard.ZstdError:
        return None
    return size if size >= 0 else None


def write_norm(root: Path, house: int, kind: str, ts: datetime, frame: pl.DataFrame) -> Path:
    path = snapshot_path(root, "norm", house, kind, ts)
    sorted_frame = frame.sort(["item_id", "bonus_key", "unit_price", "auction_id"], nulls_last=True)
    atomic_write(
        path,
        lambda tmp: sorted_frame.write_parquet(
            tmp, compression="zstd", compression_level=NORM_ZSTD_LEVEL, statistics=False
        ),
    )
    return path


def read_norm(path: Path) -> pl.DataFrame:
    return pl.read_parquet(path)


def _parse_ts(day_dir: Path, file: Path, form: Form) -> datetime | None:
    stem = file.name.removesuffix(_SUFFIX[form])
    try:
        return datetime.strptime(f"{day_dir.name} {stem}", "%Y-%m-%d %H%M%S").replace(tzinfo=UTC)
    except ValueError:
        return None


def list_snapshots(
    root: Path,
    form: Form,
    house: int,
    kind: str,
    *,
    after: datetime | None = None,
    until: datetime | None = None,
) -> list[ArchivedSnapshot]:
    """Archived snapshots of one stream in time order, optionally with
    `after < ts <= until`. Temporary files are ignored."""
    base = root / form / str(house) / kind
    if not base.is_dir():
        return []
    out: list[ArchivedSnapshot] = []
    for day_dir in sorted(p for p in base.iterdir() if p.is_dir()):
        for file in sorted(day_dir.glob("*" + _SUFFIX[form])):
            if file.name.startswith("."):
                continue
            ts = _parse_ts(day_dir, file, form)
            if ts is None:
                continue
            if after is not None and ts <= after:
                continue
            if until is not None and ts > until:
                continue
            out.append(ArchivedSnapshot(house, kind, ts, file))
    return out


def iter_norm(
    root: Path,
    house: int,
    kind: str,
    *,
    after: datetime | None = None,
    until: datetime | None = None,
) -> Iterator[tuple[datetime, pl.DataFrame]]:
    """A stream's normalized snapshots in time order (for replay and recovery)."""
    for snap in list_snapshots(root, "norm", house, kind, after=after, until=until):
        yield snap.ts, read_norm(snap.path)


def _waiting(
    day_dir: Path, form: Form, newest_processed: Mapping[tuple[int, str], datetime]
) -> list[Path]:
    """The files of a stream's day directory that the pipeline has not processed yet:
    snapshots newer than the stream's newest processed one (every snapshot of a stream
    that has none)."""
    try:
        stream = (int(day_dir.parent.parent.name), day_dir.parent.name)
    except ValueError:
        return []
    last = newest_processed.get(stream)
    out = []
    for file in day_dir.iterdir():
        ts = _parse_ts(day_dir, file, form)
        if ts is not None and (last is None or ts > last):
            out.append(file)
    return out


def prune(
    root: Path,
    form: Form,
    keep_days: int,
    now: datetime,
    newest_processed: Mapping[tuple[int, str], datetime] | None = None,
) -> dict[str, int]:
    """Delete day directories older than `keep_days` (by UTC date) and stale temp
    files. A day `d` is kept while `d >= today - keep_days`.

    With `newest_processed` (the newest processed snapshot per `(house, kind)`), a file
    of a snapshot newer than its stream's stays past that: it waits for the poller's
    recovery, which works off a backlog a few snapshots a poll and not at all while it
    fails, and for a raw body no other copy exists (P15). It goes when its day is older
    than `max(keep_days, UNPROCESSED_KEEP_DAYS)` days. The result then counts the files
    kept this way as `waiting`. Without it the date alone decides."""
    today: date = now.astimezone(UTC).date()
    cutoff = today - timedelta(days=keep_days)
    limit = today - timedelta(days=max(keep_days, UNPROCESSED_KEEP_DAYS))
    removed_files = removed_dirs = waiting = 0
    base = root / form
    if not base.is_dir():
        return {"files": 0, "dirs": 0} | ({} if newest_processed is None else {"waiting": 0})
    for day_dir in base.glob("*/*/*"):
        if not day_dir.is_dir():
            continue
        try:
            day = date.fromisoformat(day_dir.name)
        except ValueError:
            continue
        if day < cutoff:
            keep: list[Path] = []
            if newest_processed is not None and day >= limit:
                keep = _waiting(day_dir, form, newest_processed)
            if keep:
                for file in set(day_dir.iterdir()) - set(keep):
                    file.unlink(missing_ok=True)
                    removed_files += 1
                waiting += len(keep)
                continue
            removed_files += sum(1 for _ in day_dir.iterdir())
            shutil.rmtree(day_dir)
            removed_dirs += 1
        else:
            for tmp in day_dir.glob(".*.tmp-*"):
                if now.timestamp() - tmp.stat().st_mtime > 3600:
                    tmp.unlink(missing_ok=True)
                    removed_files += 1
    if removed_dirs or waiting:
        log.info(
            "pruned %d day directories (%d files) from raw/%s; %d unprocessed files kept",
            removed_dirs, removed_files, form, waiting,
        )  # fmt: skip
    out = {"files": removed_files, "dirs": removed_dirs}
    return out if newest_processed is None else out | {"waiting": waiting}


def dir_size(path: Path) -> int:
    """Total bytes of the files under `path`."""
    if not path.exists():
        return 0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
