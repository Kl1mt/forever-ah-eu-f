"""What a saved file of the addon holds, as text (`fah addon-check --file`).

No database: the user compares the lists with what they did in the game, and a session that
builds or checks the addon sees what it recorded.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from typing import Any

from fah.addon.chunks import Part, Record, missing_numbers


def _when(ts: int) -> str:
    return datetime.fromtimestamp(ts, UTC).strftime("%Y-%m-%d %H:%M:%S")


def _counts(counter: Counter[str]) -> str:
    return ", ".join(f"{n} {name}" for name, n in counter.most_common()) or "none"


def _shown(record: Record) -> str:
    fields = " ".join(f"{k}={json.dumps(v, ensure_ascii=False)}" for k, v in record.data.items())
    return f"{_when(record.ts)}  {record.session}-{record.n:<5} {record.kind:9} {fields}".rstrip()


def describe(parts: Iterable[Part | None], *, records: bool = False) -> Iterator[str]:
    """Lines for the terminal: the sessions with their gaps, the kinds of record, what was
    skipped, what each character holds, and with `records` every record in its order."""
    found: dict[tuple[str, int, int], Record] = {}
    headers: dict[str, dict[int, dict[str, Any]]] = defaultdict(dict)
    states: dict[str, dict[str, Any]] = {}
    skipped: Counter[str] = Counter()
    versions: set[str] = set()
    read = damaged = 0
    for part in parts:
        if part is None:
            damaged += 1
            continue
        read += 1
        versions.add(part.version)
        headers[part.db] |= part.sessions
        states |= part.states
        skipped += part.skipped
        for r in part.records:
            found.setdefault((r.db, r.session, r.n), r)
    ordered = [found[key] for key in sorted(found)]

    yield f"parts: {read} read, {damaged} damaged; addon {', '.join(sorted(versions)) or '-'}"
    yield f"records: {len(ordered)}; skipped: {_counts(skipped)}"
    yield f"kinds: {_counts(Counter(r.kind for r in ordered))}"
    for db, sessions in headers.items():
        numbers: dict[int, list[int]] = defaultdict(list)
        for r in ordered:
            if r.db == db:
                numbers[r.session].append(r.n)
        missing = missing_numbers(sessions, numbers)
        yield f"file {db}: {len(sessions)} sessions"
        for number, header in sorted(sessions.items()):
            gap = f", {missing[number]} missing" if number in missing else ""
            yield (
                f"  {_when(number)}  {header.get('name', '?')} ({header.get('faction', '?')}, "
                f"{header.get('locale', '?')}): {len(numbers[number])} records{gap}"
            )
        for number in missing.keys() - sessions.keys():
            yield f"  {_when(number)}  a session without any record here: {missing[number]} missing"
    names = {h["guid"]: h.get("name", "?") for s in headers.values() for h in s.values()}
    for guid, state in states.items():
        yield f"holds {names.get(guid, guid)}: " + "; ".join(
            f"{name} at {_when(value['t'])}: "
            + (f"{len(value['rows'])} goods" if "rows" in value else f"{value.get('gold')} copper")
            for name, value in state.items()
        )
    if records:
        yield from (_shown(r) for r in ordered)
