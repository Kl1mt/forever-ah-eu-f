"""Lifecycle state files (spec 04 section 2): `{data_dir}/state/{house}_{kind}.parquet`,
one row per live auction of the stream's latest processed snapshot. The snapshot time
is stored in the Parquet key-value metadata (`fah_ts`), so a state that is older than
the last processed snapshot is detected and rebuilt (spec 03 section 5, step 6)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import polars as pl

from fah.collector.archive import atomic_write
from fah.pipeline.lifecycle import STATE_SCHEMA

log = logging.getLogger(__name__)

_TS_KEY = "fah_ts"


@dataclass(frozen=True)
class StreamState:
    ts: datetime
    frame: pl.DataFrame


def state_dir(data_dir: Path) -> Path:
    return data_dir / "state"


def state_path(data_dir: Path, house: int, kind: str) -> Path:
    return state_dir(data_dir) / f"{house}_{kind}.parquet"


def write_state(path: Path, frame: pl.DataFrame, ts: datetime) -> None:
    """Atomic: a crash leaves the previous file or the new one."""
    if ts.tzinfo is None:
        raise ValueError("ts must be timezone-aware")
    out = frame.select(list(STATE_SCHEMA))
    atomic_write(
        path,
        lambda tmp: out.write_parquet(
            tmp, compression="zstd", statistics=False, metadata={_TS_KEY: ts.isoformat()}
        ),
    )


def read_state(path: Path) -> StreamState | None:
    """The stored state, or None when the file is missing or unreadable."""
    if not path.is_file():
        return None
    try:
        meta = pl.read_parquet_metadata(path)
        frame = pl.read_parquet(path)
        ts = datetime.fromisoformat(meta[_TS_KEY])
    except Exception:  # a damaged file is rebuilt, never fatal
        log.exception("state file %s is unreadable; it will be rebuilt", path)
        return None
    if dict(frame.schema) != STATE_SCHEMA:
        log.warning("state file %s has another schema; it will be rebuilt", path)
        return None
    return StreamState(ts=ts, frame=frame)
