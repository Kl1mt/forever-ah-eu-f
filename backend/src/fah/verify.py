"""`fah verify`: measure the live API facts of FACTS.md section 2 (phase P01).

Writes `docs/plan/verify-report.md` and trimmed fixtures. The statistics are pure
functions over parsed rows so they can be unit-tested on the fixtures.
"""

from __future__ import annotations

import logging
import random
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import orjson

from fah.blizzard.client import ApiResponse, BlizzardClient

log = logging.getLogger(__name__)

DYNAMIC = "dynamic-forever"
STATIC = "static-forever"
KINDS = ("auctions", "commodities")
FIXTURE_ROWS = 300
FIXTURE_MAX_BYTES = 200_000


# -- pure statistics -----------------------------------------------------------------


def pick_name(value: Any) -> str | None:
    """A display name from a localized field: en_US, then en_GB, then any."""
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, Mapping):
        for loc in ("en_US", "en_GB"):
            if isinstance(value.get(loc), str):
                return str(value[loc])
        for v in value.values():
            if isinstance(v, str):
                return v
    return str(value)


@dataclass
class StreamStats:
    kind: str
    rows: int = 0
    row_keys: Counter[str] = field(default_factory=Counter)
    item_keys: Counter[str] = field(default_factory=Counter)
    time_left: Counter[str] = field(default_factory=Counter)
    max_quantity: int = 0
    quantity_not_one: int = 0
    item_ids: set[int] = field(default_factory=set)
    distinct_auction_ids: int = 0

    def share(self, key: str, *, on_item: bool = False) -> float:
        counter = self.item_keys if on_item else self.row_keys
        return counter[key] / self.rows if self.rows else 0.0


def stream_stats(kind: str, rows: Sequence[Mapping[str, Any]]) -> StreamStats:
    s = StreamStats(kind=kind, rows=len(rows))
    ids: set[Any] = set()
    for row in rows:
        s.row_keys.update(row.keys())
        item = row.get("item")
        if isinstance(item, Mapping):
            s.item_keys.update(item.keys())
            if isinstance(item.get("id"), int):
                s.item_ids.add(item["id"])
        s.time_left[str(row.get("time_left"))] += 1
        q = row.get("quantity")
        if isinstance(q, int):
            s.max_quantity = max(s.max_quantity, q)
            if q != 1:
                s.quantity_not_one += 1
        ids.add(row.get("id"))
    s.distinct_auction_ids = len(ids)
    return s


def time_left_shares(c: Counter[str]) -> dict[str, float]:
    total = sum(c.values())
    order = ["SHORT", "MEDIUM", "LONG", "VERY_LONG"]
    keys = order + sorted(k for k in c if k not in order)
    return {k: c[k] / total for k in keys if c[k]} if total else {}


def sample_item_ids(ids: Iterable[int], n: int, seed: int = 2026) -> list[int]:
    pool = sorted(set(ids))
    rng = random.Random(seed)
    return sorted(rng.sample(pool, min(n, len(pool))))


def trim_skill_tier(
    payload: Mapping[str, Any], categories: int = 3, recipes: int = 10
) -> dict[str, Any]:
    """Keep the first categories and recipes of a skill tier (fixture size)."""
    out = dict(payload)
    cats = out.get("categories")
    if isinstance(cats, list):
        out["categories"] = [
            {**c, "recipes": (c.get("recipes") or [])[:recipes]} for c in cats[:categories]
        ]
    return out


def trim_snapshot(payload: Mapping[str, Any], n: int = FIXTURE_ROWS) -> dict[str, Any]:
    out = dict(payload)
    if isinstance(out.get("auctions"), list):
        out["auctions"] = out["auctions"][:n]
    return out


# -- live measurement ----------------------------------------------------------------


@dataclass
class Fetch:
    path: str
    status: int
    bytes: int
    wire_bytes: int | None
    elapsed_s: float
    last_modified: datetime | None


def _fetch(client: BlizzardClient, path: str, ns: str, **kw: Any) -> tuple[Fetch, ApiResponse]:
    r = client.get(path, ns, **kw)
    cl = r.headers.get("content-length")
    f = Fetch(
        path=path,
        status=r.status,
        bytes=len(r.body),
        wire_bytes=int(cl) if cl and cl.isdigit() else None,
        elapsed_s=r.elapsed_s,
        last_modified=r.last_modified,
    )
    log.info("%s -> %d, %d bytes, %.1f s", path, r.status, len(r.body), r.elapsed_s)
    return f, r


def _keys(obj: Any) -> list[str]:
    return sorted(obj.keys()) if isinstance(obj, Mapping) else []


def _mb(n: int | None) -> str:
    return "?" if n is None else f"{n / 1e6:.2f} MB"


def _pct(x: float) -> str:
    return f"{100 * x:.1f}%"


def _ts(d: datetime | None) -> str:
    return d.strftime("%Y-%m-%d %H:%M:%S UTC") if d else "none"


class Report:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def add(self, *lines: str) -> None:
        self.lines.extend(lines)

    def table(self, header: Sequence[str], rows: Iterable[Sequence[object]]) -> None:
        self.add("| " + " | ".join(header) + " |", "|" + "---|" * len(header))
        for row in rows:
            self.add("| " + " | ".join(str(c) for c in row) + " |")
        self.add("")

    def text(self) -> str:
        return "\n".join(self.lines).rstrip() + "\n"


class FixtureWriter:
    def __init__(self, directory: Path | None, forbidden: Sequence[str]) -> None:
        self.dir = directory
        self.forbidden = [s for s in forbidden if s]
        self.written: list[str] = []
        if directory:
            directory.mkdir(parents=True, exist_ok=True)

    def write(self, name: str, payload: Any) -> None:
        if self.dir is None:
            return
        data = orjson.dumps(payload, option=orjson.OPT_INDENT_2 | orjson.OPT_SORT_KEYS)
        text = data.decode()
        for s in self.forbidden:
            if s in text:
                raise RuntimeError(f"fixture {name} would contain a credential; not written")
        if len(data) > FIXTURE_MAX_BYTES:
            data = orjson.dumps(payload, option=orjson.OPT_SORT_KEYS)
        if len(data) > FIXTURE_MAX_BYTES:
            raise RuntimeError(f"fixture {name} is {len(data)} bytes, over the limit")
        (self.dir / name).write_bytes(data + b"\n")
        self.written.append(name)


def run_verify(
    client: BlizzardClient,
    report_path: Path,
    fixtures_dir: Path | None,
    houses: Sequence[int] = (111, 114, 117),
    ruleset_id: int = 2,
) -> str:
    now = datetime.now(UTC)
    rep = Report()
    fx = FixtureWriter(fixtures_dir, forbidden=[client.token(), client._secret.get()])
    rep.add(
        "# Verify report",
        "",
        f"Written by `fah verify` on {_ts(now)} against `{client.api_base}`.",
        "Re-run with `cd backend && uv run fah verify`. Do not edit by hand.",
        "",
    )

    # 1. rulesets
    f, r = _fetch(client, "/data/wow/ruleset/index", DYNAMIC)
    rep.add("## 1. Ruleset index", "", f"`GET {f.path}` -> HTTP {f.status}", "")
    if f.status == 200:
        payload = r.json()
        fx.write("ruleset_index.json", payload)
        rulesets = payload.get("rulesets", [])
        rep.add(
            f"Top-level keys: `{_keys(payload)}`. Ruleset keys: "
            f"`{_keys(rulesets[0]) if rulesets else []}`.",
            "",
        )
        rs_names = []
        for x in rulesets:
            detail = client.get_json(f"/data/wow/ruleset/{x.get('id')}", DYNAMIC) or {}
            status = detail.get("status") or {}
            rs_names.append((x.get("id"), pick_name(detail.get("name")), status.get("type")))
        rep.add("The index carries no names; they come from `/data/wow/ruleset/{id}`.", "")
        rep.table(["id", "name (from /ruleset/{id})", "status"], rs_names)

    # 2. house index, both path forms
    rep.add("## 2. House index", "")
    house_rows = []
    for path in (
        f"/data/wow/ruleset/{ruleset_id}/auctions/",
        f"/data/wow/ruleset/{ruleset_id}/auctions/index",
        f"/data/wow/ruleset/{ruleset_id}/auctions",
    ):
        f, r = _fetch(client, path, DYNAMIC)
        houses_found: list[Any] = []
        if f.status == 200:
            payload = r.json()
            houses_found = payload.get("auctions", [])
            if not fx.written or "house_index.json" not in fx.written:
                fx.write("house_index.json", payload)
                rep.add(
                    f"Top-level keys: `{_keys(payload)}`; house keys: "
                    f"`{_keys(houses_found[0]) if houses_found else []}`.",
                    "",
                )
        house_rows.append(
            (
                f"`{path}`",
                f.status,
                len(houses_found),
                ", ".join(f"{h.get('id')} {pick_name(h.get('name'))}" for h in houses_found),
            )
        )
    rep.table(["path", "status", "houses", "ids and names"], house_rows)

    # 3. snapshots per house and stream
    rep.add("## 3. Snapshots", "")
    fetch_rows = []
    ims_rows = []
    stats: dict[tuple[int, str], StreamStats] = {}
    payloads_111: dict[str, dict[str, Any]] = {}
    for house in houses:
        for kind in KINDS:
            base = f"/data/wow/ruleset/{ruleset_id}/auctions/{house}"
            path = base if kind == "auctions" else f"{base}/commodities"
            f, r = _fetch(client, path, DYNAMIC)
            rows: list[dict[str, Any]] = []
            top: list[str] = []
            if f.status == 200:
                payload = r.json()
                top = _keys(payload)
                rows = payload.get("auctions") or []
                if house == houses[0]:
                    payloads_111[kind] = trim_snapshot(payload)
                del payload
            st = stream_stats(kind, rows)
            stats[(house, kind)] = st
            fetch_rows.append(
                (
                    house,
                    kind,
                    f.status,
                    st.rows,
                    _mb(f.bytes),
                    _mb(f.wire_bytes),
                    f"{f.elapsed_s:.1f} s",
                    _ts(f.last_modified),
                    f"`{top}`",
                )
            )
            if f.last_modified:
                g, _ = _fetch(client, path, DYNAMIC, if_modified_since=f.last_modified)
                h, _ = _fetch(
                    client, path, DYNAMIC, if_modified_since=f.last_modified - timedelta(hours=1)
                )
                ims_rows.append(
                    (
                        house,
                        kind,
                        f"{g.status} ({g.bytes} B)",
                        f"{h.status} ({_mb(h.bytes)})",
                        _ts(g.last_modified),
                    )
                )
            del rows
    rep.table(
        [
            "house",
            "kind",
            "status",
            "rows",
            "body (decoded)",
            "on the wire",
            "time",
            "Last-Modified",
            "top-level keys",
        ],
        fetch_rows,
    )
    lms = sorted({r[7] for r in fetch_rows})
    rep.add(f"Distinct Last-Modified values across streams: {len(lms)}: {', '.join(lms)}.", "")
    rep.add(
        "### If-Modified-Since",
        "",
        "Same stream requested again with `If-Modified-Since` = its `Last-Modified`, "
        "and with one hour earlier.",
        "",
    )
    rep.table(["house", "kind", "IMS = Last-Modified", "IMS = LM - 1 h", "Last-Modified"], ims_rows)

    rep.add("### Row shape", "")
    shape_rows = []
    for (house, kind), st in stats.items():
        tl = ", ".join(f"{k} {_pct(v)}" for k, v in time_left_shares(st.time_left).items())
        shape_rows.append(
            (
                house,
                kind,
                ", ".join(f"{k} ({_pct(st.share(k))})" for k in sorted(st.row_keys)),
                ", ".join(f"{k} ({_pct(st.share(k, on_item=True))})" for k in sorted(st.item_keys)),
                tl,
                st.max_quantity,
                st.quantity_not_one,
                len(st.item_ids),
                st.distinct_auction_ids == st.rows,
            )
        )
    rep.table(
        [
            "house",
            "kind",
            "row keys (share of rows)",
            "item keys (share of rows)",
            "time_left",
            "max quantity",
            "rows with quantity != 1",
            "distinct items",
            "auction ids unique",
        ],
        shape_rows,
    )

    rep.add("### Items in both streams", "")
    both_rows = []
    for house in houses:
        a, c = stats.get((house, "auctions")), stats.get((house, "commodities"))
        if a and c:
            common = sorted(a.item_ids & c.item_ids)
            both_rows.append((house, len(common), ", ".join(map(str, common[:20]))))
    rep.table(["house", "item ids in both", "first 20"], both_rows)

    # 4. ruleset id in the path
    rep.add("## 4. Ruleset id in the path", "")
    rs_rows = []
    for rid in (1, 2):
        f, r = _fetch(client, f"/data/wow/ruleset/{rid}/auctions/{houses[0]}", DYNAMIC)
        n = len(r.json().get("auctions") or []) if f.status == 200 else 0
        rs_rows.append((rid, houses[0], f.status, n, _ts(f.last_modified)))
    rep.table(["ruleset id", "house", "status", "rows", "Last-Modified"], rs_rows)

    # 5. static items
    rep.add("## 5. Static item endpoint", "")
    first = houses[0]
    pool = stats[(first, "auctions")].item_ids | stats[(first, "commodities")].item_ids
    sample = sample_item_ids(pool, 20)
    item_rows = []
    item_keys: Counter[str] = Counter()
    found_examples: list[tuple[int, Any]] = []
    missing_example: tuple[int, int, bytes] | None = None
    for item_id in sample:
        f, r = _fetch(client, f"/data/wow/item/{item_id}", STATIC)
        if f.status == 200:
            body = r.json()
            item_keys.update(body.keys())
            if len(found_examples) < 3:
                found_examples.append((item_id, body))
            item_rows.append(
                (
                    item_id,
                    200,
                    pick_name(body.get("name")),
                    body.get("sell_price"),
                    body.get("purchase_price"),
                )
            )
        else:
            if missing_example is None:
                missing_example = (item_id, f.status, r.body)
            item_rows.append((item_id, f.status, "", "", ""))
    found = sum(1 for row in item_rows if row[1] == 200)
    rep.add(f"{found} of {len(sample)} sampled item ids found.", "")
    rep.table(["item id", "status", "name", "sell_price", "purchase_price"], item_rows)
    rep.add(
        "Keys on found items (count of items): "
        + ", ".join(f"`{k}` ({v})" for k, v in sorted(item_keys.items())),
        "",
    )
    # Three item fixtures: two found and one 404, or three found if none was missing.
    n_found = 2 if missing_example else 3
    for item_id, body in found_examples[:n_found]:
        fx.write(f"item_{item_id}.json", body)
    if missing_example:
        mid, mstatus, mbody = missing_example
        stored: Any = orjson.loads(mbody) if mbody.strip().startswith(b"{") else mbody.decode()
        fx.write(f"item_{mid}_{mstatus}.json", {"item_id": mid, "status": mstatus, "body": stored})

    # 6. professions and recipes
    rep.add("## 6. Professions and recipes", "")
    f, r = _fetch(client, "/data/wow/profession/index", STATIC)
    rep.add(f"`GET {f.path}` -> HTTP {f.status}", "")
    if f.status == 200:
        index = r.json()
        fx.write("profession_index.json", index)
        profs = index.get("professions", [])
        rep.add(
            f"Index keys `{_keys(index)}`; entry keys `{_keys(profs[0]) if profs else []}`.", ""
        )
        rep.table(["id", "name"], [(p.get("id"), pick_name(p.get("name"))) for p in profs])
        recipe_ids: list[int] = []
        for p in sorted(profs, key=lambda p: (p.get("id") != 164, p.get("id"))):
            f, r = _fetch(client, f"/data/wow/profession/{p.get('id')}", STATIC)
            if f.status != 200:
                continue
            prof = r.json()
            tiers = prof.get("skill_tiers") or []
            if not tiers:
                continue
            fx.write(f"profession_{p.get('id')}.json", prof)
            rep.add(
                f"Profession {p.get('id')} {pick_name(prof.get('name'))}: keys "
                f"`{_keys(prof)}`; skill tiers: "
                + ", ".join(f"{t.get('id')} {pick_name(t.get('name'))}" for t in tiers),
                "",
            )
            tier = tiers[0]
            f, r = _fetch(
                client, f"/data/wow/profession/{p.get('id')}/skill-tier/{tier.get('id')}", STATIC
            )
            if f.status == 200:
                tier_body = r.json()
                fx.write(
                    f"skill_tier_{p.get('id')}_{tier.get('id')}.json", trim_skill_tier(tier_body)
                )
                cats = tier_body.get("categories") or []
                n_recipes = sum(len(c.get("recipes") or []) for c in cats)
                rep.add(
                    f"Skill tier {tier.get('id')}: keys `{_keys(tier_body)}`, "
                    f"{len(cats)} categories, {n_recipes} recipes.",
                    "",
                )
                for c in cats:
                    for rec in c.get("recipes") or []:
                        if isinstance(rec.get("id"), int):
                            recipe_ids.append(rec["id"])
            else:
                rep.add(f"Skill tier {tier.get('id')}: HTTP {f.status}.", "")
            break
        recipe_rows: list[tuple[object, ...]] = []
        for rid in recipe_ids[:3]:
            f, r = _fetch(client, f"/data/wow/recipe/{rid}", STATIC)
            if f.status == 200:
                rec = r.json()
                fx.write(f"recipe_{rid}.json", rec)
                recipe_rows.append(
                    (
                        rid,
                        pick_name(rec.get("name")),
                        f"`{_keys(rec)}`",
                        len(rec.get("reagents") or []),
                        "yes" if rec.get("crafted_item") else "no",
                    )
                )
            else:
                recipe_rows.append((rid, f"HTTP {f.status}", "", "", ""))
        rep.table(["recipe", "name", "keys", "reagents", "crafted_item"], recipe_rows)

    for kind, payload in payloads_111.items():
        fx.write(f"{kind}_{houses[0]}.json", payload)

    rep.add(
        "## 7. Fixtures written", "", ", ".join(f"`{n}`" for n in sorted(fx.written)) or "none", ""
    )
    text = rep.text()
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(text, encoding="utf-8")
    print(text)
    return text
