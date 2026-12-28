"""Command line: `fah <command>`."""

from __future__ import annotations

import argparse
import logging
import sys
import time
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from fah.config import ConfigError, Settings, load_settings


def _cmd_migrate(args: argparse.Namespace) -> int:
    from fah.db import connect
    from fah.db.migrate import migrate

    settings = load_settings()
    from fah.db import users

    with connect(settings) as conn:
        applied = migrate(conn)
        if users.bootstrap_admin(conn, settings.app_password_hash.get(), settings.admin_username):
            print("admin account: password set from APP_PASSWORD_HASH")
    print(f"applied {len(applied)} migration(s): {applied}" if applied else "up to date")
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    from fah.blizzard import BlizzardClient
    from fah.verify import run_verify

    settings = load_settings()
    with BlizzardClient.from_settings(settings) as client:
        run_verify(
            client,
            report_path=Path(args.report),
            fixtures_dir=Path(args.fixtures) if args.fixtures else None,
            houses=tuple(args.houses or settings.houses),
        )
    return 0


def _discord_notice(settings: Settings) -> None:
    """Once at the start of the worker and the api: DISCORD_WEBHOOK_URL is no longer
    used, so an install that still has only that one hears why Discord stays silent."""
    notice = settings.discord_notice()
    if notice:
        logging.getLogger("fah").warning(notice)


def _cmd_worker(args: argparse.Namespace) -> int:
    from fah.worker import Worker

    settings = load_settings()
    _discord_notice(settings)
    return Worker(settings).run()


def _cmd_poll_once(args: argparse.Namespace) -> int:
    from fah.blizzard import BlizzardClient
    from fah.collector.poller import poll_all
    from fah.db import connect
    from fah.db.migrate import migrate
    from fah.pipeline.run import peak_rss_mb

    settings = load_settings()
    settings.require_blizzard()
    with connect(settings) as conn, BlizzardClient.from_settings(settings) as client:
        migrate(conn)
        outcomes = poll_all(
            conn,
            client,
            root=settings.data_dir / "raw",
            ruleset_id=settings.ruleset_id,
            houses=tuple(args.houses or settings.houses),
        )
    failed = 0
    for o in outcomes:
        print(f"{o.house}/{o.kind}: {o.status} {o.ts or ''} {o.error or ''}".rstrip())
        for r in o.results:
            t = " ".join(f"{k}={v:.2f}s" for k, v in r.timings.items())
            print(
                f"    {r.ts} {r.status}: {r.n_rows:,} rows, {r.n_skus:,} skus, "
                f"{r.n_levels:,} levels, new skus {r.new_skus:,}; {t}"
            )
        failed += o.status in ("error", "drift")
    print(f"peak memory {peak_rss_mb():.0f} MB")
    return 1 if failed else 0


def _cmd_status(args: argparse.Namespace) -> int:
    import orjson

    from fah.db import connect
    from fah.status import gather, render

    settings = load_settings()
    with connect(settings) as conn:
        data = gather(conn, settings)
    if args.json:
        print(orjson.dumps(data, option=orjson.OPT_INDENT_2, default=str).decode())
    else:
        print(render(data))
    return 0


def _cmd_discord_test(args: argparse.Namespace) -> int:
    """Send one test message to the admins' Discord channel, or with `--user NAME` to
    that user's channel. No database is needed; a webhook is never printed."""
    from fah.alerts import engine

    settings = load_settings()
    channel = engine.channels_for(settings).of(args.user)
    where = f"the Discord channel of {args.user}" if args.user else "the admins' Discord channel"
    if channel is None:
        missing = (
            f"DISCORD_USER_WEBHOOKS has no entry for {args.user}"
            if args.user
            else "DISCORD_ADMIN_WEBHOOK_URL is not set"
        )
        print(f"nothing sent: {missing}", file=sys.stderr)
        return 1
    if not channel.send(f"Test message from Forever AH Trader for {where} (fah discord-test)."):
        print(f"Discord did not accept the message for {where}; see the log", file=sys.stderr)
        return 1
    print(f"sent to {where}")
    return 0


def _cmd_backup(args: argparse.Namespace) -> int:
    import orjson

    from fah.db import connect
    from fah.db.backup import BackupError, run_backup

    settings = load_settings()
    rewrite = date.fromisoformat(args.rewrite_from) if args.rewrite_from else None
    try:
        with connect(settings) as conn:
            detail = run_backup(conn, settings, rewrite_from=rewrite)
    except BackupError as exc:
        print(f"backup failed: {exc}", file=sys.stderr)
        return 1
    print(orjson.dumps(detail, option=orjson.OPT_INDENT_2, default=str).decode())
    return 0


def _cmd_restore(args: argparse.Namespace) -> int:
    from fah.db import backup
    from fah.db.backup import BackupError

    settings = load_settings()
    # `--drop-after` drops the target whatever the restore does (P15: a test restore that
    # stopped on an error left its copy, as large as the live database, on the same
    # disk). Only a target this command makes or was told to replace is dropped.
    ours = False
    try:
        try:
            dump = backup.latest_dump(settings) if args.dump == "latest" else Path(args.dump)
            backups = Path(args.backups_dir) if args.backups_dir else None
            if not args.no_disk_check:
                backup.check_room_for_copy(settings, args.into, replace=args.replace)
            if args.drop_after:
                ours = args.replace or not backup.database_exists(settings, args.into)
            print(f"restoring {dump} into database {args.into} ...", flush=True)
            result = backup.restore(
                settings,
                dump,
                args.into,
                backups_dir=backups,
                replace=args.replace,
                apply_migrations=args.migrate,
            )
        finally:
            if ours:
                backup.drop_database(settings, args.into)
    except BackupError as exc:
        print(f"restore failed: {exc}", file=sys.stderr)
        if ours:
            print(f"database {args.into} dropped again", file=sys.stderr)
        return 1
    print(f"{'table':<20} {'in backup':>12} {'restored':>12}")
    for table, c in result["counts"].items():
        exp = "-" if c["expected"] is None else f"{c['expected']:,}"
        got = "-" if c["restored"] is None else f"{c['restored']:,}"
        mark = "" if c["expected"] == c["restored"] else "  MISMATCH"
        print(f"{table:<20} {exp:>12} {got:>12}{mark}")
    print(
        f"{result['hourly_files']} hourly files, {result['hourly_rows']:,} sku_hour rows,"
        f" {result['daily_files']} daily files, {result['daily_rows']:,} sku_day rows,"
        f" {result['seconds']} s"
    )
    if result["hourly_skipped"]:
        print(
            f"{result['hourly_skipped']} hourly files of days before the oldest sku_hour"
            " piece were not loaded"
        )
    if result["after_dump_files"] or result["after_dump_rows"]:
        print(
            f"not the newest dump: {result['after_dump_files']} day files after its last"
            f" snapshot were not loaded, {result['after_dump_rows']:,} later sku_hour rows"
            " deleted, the last two days rolled up again"
        )
    if result.get("set_aside_files"):
        print(
            f"{result['set_aside_files']} files of the state that was replaced (day files"
            f" and newer dumps) are now in data/backups/{result['set_aside_dir']}/; nothing"
            " was deleted (to go back to a newer dump, copy them back first)"
        )
    print("restore OK: every count matches" if result["ok"] else "restore check FAILED")
    if result.get("backup_held"):
        print(
            "the worker writes no backup of this database until a live restore ends with"
            " 'restore OK', or until you delete restore-unfinished.json in data/backups/"
        )
    if args.migrate:
        applied = result["migrated"]
        print(f"migrations applied to the copy: {applied or 'none pending'}")
    if args.drop_after:
        print(f"database {args.into} dropped again")
    return 0 if result["ok"] else 1


def _cmd_maintenance(args: argparse.Namespace) -> int:
    import orjson

    from fah.collector.maintenance import run_daily
    from fah.db import connect

    settings = load_settings()
    with connect(settings) as conn:
        detail = run_daily(conn, settings)
    print(orjson.dumps(detail, option=orjson.OPT_INDENT_2, default=str).decode())
    return 0


def _metadata_waits() -> None:
    """Said by `fah items backfill` and `fah items tooltips` when they have to wait."""
    print(
        "another metadata run is at work: waiting for it to end (the worker's stops before"
        " its next poll, within about 3 minutes; the worker then leaves the queue to this"
        " command until it is done)",
        flush=True,
    )


def _cmd_items_backfill(args: argparse.Namespace) -> int:
    import httpx
    import orjson

    from fah.blizzard import BlizzardClient
    from fah.db import connect
    from fah.db.jobs import job
    from fah.db.migrate import migrate
    from fah.metadata import job as metadata
    from fah.metadata.coverage import coverage, render
    from fah.metadata.wowhead import WowheadClient

    settings = load_settings()
    settings.require_blizzard()
    with (
        connect(settings) as conn,
        BlizzardClient.from_settings(settings) as client,
        WowheadClient() as wowhead,
        httpx.Client(timeout=20.0, follow_redirects=True) as http,
    ):
        migrate(conn)
        if args.vendors:
            from fah.metadata import vendor

            print(orjson.dumps(vendor.load(conn, client)).decode())
        print(f"queue: {metadata.queue_size(conn):,} items due")
        budget = metadata.Budget(blizzard=args.max_blizzard, wowhead=args.max_wowhead)
        with metadata.lock(conn, wait=True, waiting=_metadata_waits), job(conn, "metadata") as jr:
            jr.detail = metadata.run(
                conn, client, wowhead, http, settings.data_dir / "icons", budget
            )
        print(orjson.dumps(jr.detail, option=orjson.OPT_INDENT_2).decode())
        print(render(coverage(conn)))
    return 0


def _cmd_items_tooltips(args: argparse.Namespace) -> int:
    """One-off tooltip backfill (P08): bonus-key tooltips, then every named item's, until
    nothing is due or the Wowhead call cap is reached (one call a second)."""
    import orjson

    from fah.db import connect
    from fah.db.jobs import job
    from fah.db.migrate import migrate
    from fah.metadata import job as metadata
    from fah.metadata.wowhead import WowheadClient

    settings = load_settings()
    with connect(settings) as conn, WowheadClient() as wowhead:
        migrate(conn)
        print(
            f"due: {len(metadata.due_bonus_keys(conn, 100_000)):,} bonus keys,"
            f" {len(metadata.due_tooltips(conn, 100_000)):,} items"
        )
        budget = metadata.Budget(blizzard=0, wowhead=args.max_wowhead)
        c = metadata.Counters()
        with metadata.lock(conn, wait=True, waiting=_metadata_waits), job(conn, "metadata") as jr:
            metadata.run_suffixes(conn, wowhead, budget, c, lambda: False)
            metadata.run_tooltips(conn, wowhead, budget, c, lambda: False)
            jr.detail = c.as_dict()
        print(orjson.dumps(jr.detail, option=orjson.OPT_INDENT_2).decode())
    return 0


def _cmd_items_show(args: argparse.Namespace) -> int:
    import orjson

    from fah.db import connect

    settings = load_settings()
    with connect(settings) as conn:
        cur = conn.execute(
            "SELECT item_id, name, quality, class_name, subclass_name, item_level,"
            " required_level, inventory_type, vendor_sell, vendor_list_price,"
            " purchase_quantity, max_stack, is_stackable, is_commodity, icon, icon_status,"
            " source, status, first_seen, fetched_at, retry_at FROM item WHERE item_id = %s",
            (args.id,),
        )
        row = cur.fetchone()
        if row is None:
            print(f"item {args.id} not seen")
            return 1
        names = [d.name for d in cur.description or []]
        data = dict(zip(names, row, strict=True))
        data["vendor_item"] = conn.execute(
            "SELECT price, note FROM vendor_item WHERE item_id = %s", (args.id,)
        ).fetchone()
        data["skus"] = conn.execute(
            "SELECT sku_id, bonus_key, suffix_name FROM sku WHERE item_id = %s ORDER BY sku_id",
            (args.id,),
        ).fetchall()
        if args.raw:
            data["raw"] = conn.execute(
                "SELECT raw FROM item WHERE item_id = %s", (args.id,)
            ).fetchone()
    print(orjson.dumps(data, option=orjson.OPT_INDENT_2, default=str).decode())
    return 0


def _cmd_items_coverage(args: argparse.Namespace) -> int:
    import orjson

    from fah.db import connect
    from fah.metadata.coverage import coverage, diagnostic_d3, render

    settings = load_settings()
    with connect(settings) as conn:
        cov = coverage(conn)
        cov["d3"] = diagnostic_d3(conn, record=False)
    if args.json:
        print(orjson.dumps(cov, option=orjson.OPT_INDENT_2).decode())
    else:
        print(render(cov))
        d3 = cov["d3"]["n_in_both"]
        print(f"D3 items in both streams now: {d3 or 'none'}")
    return 0


def _cmd_recipes_load(args: argparse.Namespace) -> int:
    import json

    from fah.blizzard import BlizzardClient
    from fah.db import connect
    from fah.db.jobs import job
    from fah.metadata import recipes

    settings = load_settings()
    with (
        BlizzardClient.from_settings(settings, max_rps=10) as bz,
        connect(settings) as conn,
        job(conn, "recipes") as jr,
    ):
        search = recipes.blizzard_class_search(
            lambda params: bz.get("/data/wow/search/item", recipes.STATIC, params=params).json()
        )
        jr.detail = recipes.load(
            conn, lambda path: bz.get_json(path, recipes.STATIC), search=search
        )
    print(json.dumps(jr.detail))
    return 0


def _cmd_recipes_coverage(args: argparse.Namespace) -> int:
    import orjson

    from fah.db import connect
    from fah.metadata import recipes

    settings = load_settings()
    with connect(settings) as conn:
        cov = recipes.coverage(conn)
    if args.json:
        print(orjson.dumps(cov, option=orjson.OPT_INDENT_2).decode())
    else:
        print(recipes.render_coverage(cov))
    return 0


def _ts_arg(value: str) -> datetime:
    """ISO date or time; without a zone it is UTC."""
    ts = datetime.fromisoformat(value)
    return ts if ts.tzinfo else ts.replace(tzinfo=UTC)


def _cmd_replay(args: argparse.Namespace) -> int:
    from fah.db import connect
    from fah.db.jobs import job
    from fah.db.migrate import migrate
    from fah.pipeline.normalize import KINDS
    from fah.pipeline.replay import replay_stream

    settings = load_settings()
    if args.all:
        streams = [(h, k) for h in settings.houses for k in KINDS]
    elif args.house is not None and args.kind is not None:
        streams = [(args.house, args.kind)]
    else:
        print("give --house and --kind, or --all", file=sys.stderr)
        return 2
    with connect(settings) as conn:
        migrate(conn)
        with job(conn, "replay") as jr:
            results = []
            for house, kind in streams:
                rr = replay_stream(
                    conn, settings.data_dir, house, kind,
                    start=args.start, end=args.end, metrics=args.metrics,
                )  # fmt: skip
                results.append(rr)
                print(
                    f"{house}/{kind}: {rr.n_snapshots} snapshots ({rr.first_ts} to"
                    f" {rr.last_ts}), {rr.n_rows:,} rows, {rr.n_seeded} read for the state"
                    f" only, {rr.n_missing} missing,"
                    f" state {'written' if rr.state_written else 'kept'}, {rr.seconds:.1f} s"
                )
            jr.detail = {"streams": [r.as_detail() for r in results]}
            rollup_days = sorted({d for r in results for d in r.days})
            if rollup_days:
                from fah.analytics.rollup import rollup_range

                n = rollup_range(conn, rollup_days[0], rollup_days[-1], pad_days=1)
                jr.detail["rollup_rows"] = n
                print(f"sku_day rebuilt from {rollup_days[0]} to {rollup_days[-1]}: {n:,} rows")
            from fah.analytics.latest import refresh_all

            jr.detail["sku_latest"] = refresh_all(conn)
            print(f"sku_latest refreshed: {jr.detail['sku_latest']}")
    return 0


def _cmd_stats(args: argparse.Namespace) -> int:
    import json

    from fah.analytics import stats_job
    from fah.db import connect
    from fah.db.jobs import job

    settings = load_settings()
    houses = (args.house,) if args.house else settings.houses
    seasonal = True if args.all or args.seasonal else None
    full = "all" if args.all else args.full
    state = settings.data_dir / "state"
    with connect(settings) as conn:
        for h in houses:
            with job(conn, "stats") as jr:
                jr.detail = {"house": h}
                jr.detail.update(stats_job.run_house(conn, h, state, seasonal=seasonal, full=full))
            print(json.dumps(jr.detail, default=str))
    return 0


def _cmd_opportunities(args: argparse.Namespace) -> int:
    import json

    from fah.db import connect
    from fah.db.jobs import job
    from fah.strategy import generate

    settings = load_settings()
    with connect(settings) as conn:
        for h in (args.house,) if args.house else settings.houses:
            with job(conn, "opportunities") as jr:
                jr.detail = {"house": h}
                jr.detail.update(generate.run_house(conn, h))
            print(json.dumps(jr.detail, default=str))
    return 0


def _cmd_crafting(args: argparse.Namespace) -> int:
    import json

    from fah.db import connect
    from fah.db.jobs import job
    from fah.strategy import craft_job, generate

    settings = load_settings()
    with connect(settings) as conn:
        for h in (args.house,) if args.house else tuple(generate.home_houses(conn)):
            with job(conn, "crafting") as jr:
                jr.detail = {"house": h}
                jr.detail.update(craft_job.run_house(conn, h))
            print(json.dumps(jr.detail, default=str))
    return 0


def _cmd_model_quality(args: argparse.Namespace) -> int:
    import json

    from fah.analytics import stats_job
    from fah.db import connect
    from fah.db.jobs import job

    settings = load_settings()
    with connect(settings) as conn:
        for h in (args.house,) if args.house else settings.houses:
            with job(conn, "model_quality") as jr:
                jr.detail = {"house": h}
                jr.detail.update(stats_job.run_quality(conn, h, settings.data_dir / "state"))
            print(json.dumps(jr.detail, default=str))
    return 0


def _cmd_latest(_: argparse.Namespace) -> int:
    from fah.analytics.latest import refresh_all
    from fah.db import connect

    settings = load_settings()
    with connect(settings) as conn:
        t0 = time.perf_counter()
        counts = refresh_all(conn)
    print(f"sku_latest refreshed in {time.perf_counter() - t0:.2f} s: {counts}")
    return 0


def _cmd_rollup(args: argparse.Namespace) -> int:
    from fah.analytics.rollup import realm_day, rollup_range
    from fah.db import connect
    from fah.db.jobs import job

    settings = load_settings()
    last = args.to or realm_day(datetime.now(UTC))
    with connect(settings) as conn, job(conn, "rollup") as jr:
        n = rollup_range(conn, args.start, last)
        jr.detail = {"rows": n, "from": str(args.start), "to": str(last)}
    print(f"sku_day {args.start} to {last}: {n:,} rows")
    return 0


def _cmd_diagnostics(args: argparse.Namespace) -> int:
    import orjson

    from fah.analytics.diagnostics import render, report
    from fah.db import connect

    settings = load_settings()
    with connect(settings) as conn:
        rep = report(conn, days=args.days)
    if args.json:
        print(orjson.dumps(rep, option=orjson.OPT_INDENT_2 | orjson.OPT_NON_STR_KEYS).decode())
    else:
        print(render(rep))
    return 0


def _cmd_addon_check(args: argparse.Namespace) -> int:
    now = int(time.time())
    try:
        lines = _addon_records(args, now) if args.file is None else _addon_file(args, now)
        for line in lines:
            # a file made by hand can hold a text with codes that a terminal obeys
            print("".join(c if c.isprintable() else "?" for c in line))
    except (OSError, ValueError) as exc:
        # not the path: it names the game account, and the user shows this to others
        print(f"addon-check: {getattr(exc, 'strerror', None) or exc}", file=sys.stderr)
        return 1
    return 0


def _addon_file(args: argparse.Namespace, now: int) -> Iterator[str]:
    from fah.addon import chunks, deposits, report
    from fah.addon.interpret import interpret

    parts = list(chunks.read_parts(Path(args.file).read_bytes(), now))
    yield from report.describe(parts, records=args.records)
    source = report.source_of((part for part in parts if part), now)
    if not any(source.records.values()):
        yield report.NOTHING
        return
    found = interpret(source)
    yield from report.lists(source, found)
    yield from report.counts(source, found)
    yield from deposits.lines(source)


def _addon_records(args: argparse.Namespace, now: int) -> Iterator[str]:
    import os
    from dataclasses import replace

    from fah.addon import archive, delay, deposits, report, store
    from fah.addon.interpret import interpret
    from fah.collector.archive import archive_root
    from fah.db import connect

    if args.records:
        raise ValueError("--records prints the records of a file: name it with --file")
    os.nice(19)  # the collector and the API come first
    settings = load_settings()
    with connect(settings) as conn:
        conn.read_only = True
        with conn.transaction():
            users = conn.execute(
                "SELECT user_id FROM app_user"
                " WHERE user_id IN (SELECT user_id FROM addon_character)"
                " AND (%(name)s::text IS NULL OR lower(username) = lower(%(name)s))",
                {"name": args.user},
            ).fetchall()
            if len(users) > 1:
                raise ValueError("several users have records of the addon; name one: --user NAME")
            if not users:
                who = "no user" if args.user is None else "no user of this name"
                raise ValueError(f"{who} has uploaded records of the addon")
            [(uid,)] = users
            source = deposits.load(conn, uid, store.load(conn, uid, now))
            seen = delay.load(conn, uid)
            missing = sum(gap.records for gap in store.gaps(conn, uid, now))
    if not any(source.records.values()):
        yield report.NOTHING
        return
    # what the addon saw, not what is still to be booked
    source = replace(source, since=0, asks_house=True, decisions={}, links=(), trades={})
    found = interpret(source)
    yield from report.head(source, missing)
    yield from report.counts(source, found)
    yield from deposits.lines(source)
    yield from archive.lines(source, found, archive_root(settings.data_dir))
    yield from delay.lines(source, found, seen)


def _cmd_backtest(args: argparse.Namespace) -> int:
    import os
    from dataclasses import replace

    from fah.analytics.series import day_start
    from fah.backtest import runner
    from fah.backtest.decide import STRATEGIES
    from fah.db import connect

    os.nice(19)  # the collector and the API come first
    changed: dict[str, float] = {}
    for item in args.set or []:
        name, _, value = item.partition("=")
        try:
            changed[name.strip().lower()] = float(value)
        except ValueError:
            print(f"--set takes NAME=NUMBER, not {item!r}", file=sys.stderr)
            return 2
    if "route" in (args.strategies or ()) and not args.blackwater:
        print("cross-house trades go over Blackwater: add --blackwater", file=sys.stderr)
        return 2
    profiles = args.profile or ["conservative", "balanced", "aggressive"]

    def moment(d: date | None, days: int) -> datetime | None:
        return None if d is None else day_start(d + timedelta(days=days))

    settings = load_settings()
    req = runner.Request(
        specs=tuple(runner.RunSpec(p, changed) for p in profiles),
        strategies=tuple(args.strategies or STRATEGIES),
        home=args.home,
        budget=round(args.budget * 10000),
        start=moment(getattr(args, "from"), 0),
        end=moment(args.to, 1),
        certain_only=args.certain,
        blackwater=args.blackwater,
    )
    with connect(settings) as conn:
        try:
            if args.user is not None:
                req = replace(req, crafting=runner.user_crafting(conn, args.user or None, req.home))
            ids = runner.run(
                conn, settings.data_dir, req, fresh=args.fresh, say=lambda m: print(m, flush=True)
            )
        except (ValueError, RuntimeError) as exc:
            print(f"backtest: {exc}", file=sys.stderr)
            return 1
        for i in ids:
            for part in ("all", "pause") if not args.parts else ("all", "tune", "test", "pause"):
                print("\n" + runner.table(conn, i, part))
    return 0


def _cmd_tune(args: argparse.Namespace) -> int:
    import os

    from fah.backtest import tune
    from fah.db import connect

    os.nice(19)
    settings = load_settings()
    with connect(settings) as conn:
        for profile in args.profile or ["balanced"]:
            try:
                tune.tune(
                    conn,
                    settings.data_dir,
                    profile,
                    home=args.home,
                    budget=round(args.budget * 10000),
                    blackwater=args.blackwater,
                    say=lambda m: print(m, flush=True),
                )
            except (ValueError, RuntimeError) as exc:
                print(f"tune: {exc}", file=sys.stderr)
                return 1
    return 0


def _cmd_track_record(args: argparse.Namespace) -> int:
    from fah.backtest import track
    from fah.db import connect

    settings = load_settings()
    with connect(settings) as conn:
        if args.clear:
            print("cleared" if track.clear(conn) else "nothing was stored")
            return 0
        found = track.propose(conn, args.home, args.blackwater)
        if not found:
            print(f"no finished standard backtest for home house {args.home}")
        for profile, p in found.items():
            note = ", PRELIMINARY: sets nothing" if p["preliminary"] else ""
            print(f"{profile}, run {p['run_id']}, {p['days']:.1f} days{note}")
            for key, f in p["factors"].items():
                n = f["closed"] + f["overdue"]
                rate = f"{f['hits'] / n * 100:.0f}%" if n else "-"
                roi = "-" if f["roi"] is None else f"{f['roi'] * 100:.0f}%"
                print(
                    f"  {key:<10}{f['closed']:>6} closed and {f['overdue']:>4} overdue trades,"
                    f" {rate:>4} made money,"
                    f" return {roi:>4}: factor {f['factor']:.2f}{', OFF' if f['off'] else ''}"
                )
        if args.apply:
            done = track.apply(conn, args.home, args.blackwater)
            print(f"stored for {', '.join(done)}" if done else "nothing stored")
    return 0


def _cmd_export_dev(args: argparse.Namespace) -> int:
    from fah.db import connect
    from fah.devdata import export_dev

    settings = load_settings()
    with connect(settings) as conn:
        m = export_dev(
            conn, settings.data_dir, days=args.days, top=args.top, raw_days=args.raw_days,
            out=Path(args.out) if args.out else None,
        )  # fmt: skip
    print(f"rows {m['rows']}, {m['norm_snapshots']} normalized snapshots")
    for a in m["added"]:
        print(f"added sku {a['sku_id']} of house {a['house_id']}: {a['why']}")
    for what in m["lacking"]:
        print(f"lacks a {what}: the market has none")
    print(f"size {m['bytes'] / 2**20:.1f} MB")
    return 0


def _cmd_import_dev(args: argparse.Namespace) -> int:
    from fah.db import connect
    from fah.devdata import import_dev

    settings = load_settings()
    src = Path(args.src) if args.src else settings.data_dir / "export" / "dev"
    with connect(settings) as conn:
        counts = import_dev(conn, settings.data_dir, src, force=args.force)
    print(f"imported {counts}")
    return 0


def _cmd_api(args: argparse.Namespace) -> int:
    import uvicorn

    from fah.api.app import create_app

    settings = load_settings()
    _discord_notice(settings)
    app = create_app(settings)
    # One process: the login lockout lives in memory (spec 09 section 1).
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level=settings.log_level.lower(),
        proxy_headers=False,
        server_header=False,
        access_log=args.access_log,
    )
    return 0


def _cmd_set_password(args: argparse.Namespace) -> int:
    import getpass

    from fah.api.auth import hash_password, new_session_secret
    from fah.db import users

    if args.stdin:
        password = sys.stdin.readline().rstrip("\n")
    else:
        password = getpass.getpass("New password: ")
        if getpass.getpass("Repeat: ") != password:
            print("passwords differ; nothing changed", file=sys.stderr)
            return 1
    try:  # the rules of every other password: the login refuses one over 1024 bytes
        users.check_password(password)
    except users.UserError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print("# Put these lines in deploy/.env (single quotes keep the $ signs literal):")
    print(f"APP_PASSWORD_HASH='{hash_password(password)}'")
    if args.session_secret:
        print(f"SESSION_SECRET='{new_session_secret()}'")
    print("# Then: docker compose -f deploy/docker-compose.yml up -d api", file=sys.stderr)
    return 0


def _read_new_password(from_stdin: bool) -> str | None:
    import getpass

    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    password = getpass.getpass("New password: ")
    if getpass.getpass("Repeat: ") != password:
        print("passwords differ; nothing changed", file=sys.stderr)
        return None
    return password


def _cmd_users(args: argparse.Namespace) -> int:
    """`fah users list|add|reset|disable|enable|unlock` (P09B task 6; unlock: P15)."""
    from fah.api.auth import hash_password
    from fah.db import connect, users

    settings = load_settings()
    with connect(settings) as conn:
        if args.users_command == "list":
            rows = users.list_users(conn)
            print(f"{'id':>4}  {'username':<32} admin  disabled  new pw  last login")
            for u in rows:
                last = u.last_login_at.isoformat(timespec="minutes") if u.last_login_at else "-"
                print(
                    f"{u.user_id:>4}  {u.username:<32} {'yes' if u.is_admin else 'no':<5}"
                    f"  {'yes' if u.disabled else 'no':<8}"
                    f"  {'due' if u.must_change_password else '-':<6}  {last}"
                )
            return 0
        try:
            if args.users_command in ("add", "reset"):
                password = _read_new_password(args.stdin)
                if password is None:
                    return 1
                users.check_password(password)
                if args.users_command == "add":
                    u = users.create_user(
                        conn,
                        args.username,
                        hash_password(password),
                        is_admin=args.admin,
                        must_change_password=not args.keep,
                    )
                    print(f"created user {u.user_id} {u.username}")
                else:
                    found = users.find_user(conn, args.username)
                    if found is None:
                        raise users.UserError(f"no user {args.username!r}")
                    users.set_password_hash(
                        conn,
                        found.user_id,
                        hash_password(password),
                        must_change_password=not args.keep,
                    )
                    print(f"new password for {found.username}; their sessions have ended")
                if not args.keep:
                    print("they must choose a new password at their next login")
                return 0
            found = users.find_user(conn, args.username)
            if found is None:
                raise users.UserError(f"no user {args.username!r}")
            if args.users_command == "unlock":
                # The lock is in the api's memory: the api takes this request at the
                # next login for the name. Nothing is restarted.
                users.request_unlock(conn, found.user_id)
                print(
                    f"{found.username} may try again: the lock on the name, and on the"
                    " addresses its wrong passwords came from, is lifted at the next login"
                )
                return 0
            users.update_flags(conn, found.user_id, disabled=args.users_command == "disable")
            print(f"{found.username} {args.users_command}d")
            return 0
        except users.UserError as exc:
            print(str(exc), file=sys.stderr)
            return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fah", description="Forever AH Trader")
    parser.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("migrate", help="apply pending SQL migrations")
    p.set_defaults(func=_cmd_migrate)

    p = sub.add_parser("verify", help="measure the live API and write the verify report")
    p.add_argument("--report", default="../docs/plan/verify-report.md")
    p.add_argument(
        "--fixtures", default="tests/fixtures", help="write trimmed fixtures here ('' to skip)"
    )
    p.add_argument("--houses", type=int, nargs="*")
    p.set_defaults(func=_cmd_verify)

    p = sub.add_parser("api", help="serve the HTTP API (uvicorn, one process)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--access-log", action="store_true")
    p.set_defaults(func=_cmd_api)

    p = sub.add_parser("set-password", help="print the APP_PASSWORD_HASH line for deploy/.env")
    p.add_argument("--session-secret", action="store_true", help="also print a new SESSION_SECRET")
    p.add_argument("--stdin", action="store_true", help="read the password from stdin")
    p.set_defaults(func=_cmd_set_password)

    p = sub.add_parser("worker", help="run the collector loop (poll, pipeline, daily jobs)")
    p.set_defaults(func=_cmd_worker)

    p = sub.add_parser("poll-once", help="poll every stream once and process new snapshots")
    p.add_argument("--houses", type=int, nargs="*")
    p.set_defaults(func=_cmd_poll_once)

    p = sub.add_parser("status", help="latest snapshots, row counts, errors, disk use")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_status)

    p = sub.add_parser("discord-test", help="send a test message to a Discord channel")
    p.add_argument("--user", help="a login name: that user's channel, not the admins' one")
    p.set_defaults(func=_cmd_discord_test)

    p = sub.add_parser("maintenance", help="run the daily maintenance job now")
    p.set_defaults(func=_cmd_maintenance)

    p = sub.add_parser("backup", help="write a backup now (dump and hourly files, spec 10 s4)")
    p.add_argument("--rewrite-from", help="also rewrite the day files from this day")
    p.set_defaults(func=_cmd_backup)

    p = sub.add_parser("restore", help="restore a backup into a database and check counts")
    p.add_argument("dump", nargs="?", default="latest", help="dump file, or latest")
    p.add_argument("--into", required=True, help="target database (created)")
    p.add_argument("--replace", action="store_true", help="drop the target first if it exists")
    p.add_argument("--backups-dir", help="folder with hourly/ and daily/ (default data/backups)")
    p.add_argument("--migrate", action="store_true", help="then apply pending migrations")
    p.add_argument("--drop-after", action="store_true", help="drop the target after the check")
    p.add_argument(
        "--no-disk-check",
        action="store_true",
        help="restore a copy beside the live database even when it takes the disk past 80%%",
    )
    p.set_defaults(func=_cmd_restore)

    p = sub.add_parser("replay", help="recompute lifecycle flows from the normalized archive")
    p.add_argument("--house", type=int)
    p.add_argument("--kind", choices=["auctions", "commodities"])
    p.add_argument("--all", action="store_true", help="every house and kind")
    p.add_argument("--from", dest="start", type=_ts_arg, help="first snapshot (UTC)")
    p.add_argument("--to", dest="end", type=_ts_arg, help="last snapshot (UTC)")
    p.add_argument("--metrics", action="store_true", help="recompute price metrics too")
    p.set_defaults(func=_cmd_replay)

    p = sub.add_parser("rollup", help="recompute sku_day for realm days (Europe/Paris)")
    p.add_argument("--from", dest="start", type=date.fromisoformat, required=True)
    p.add_argument("--to", type=date.fromisoformat, help="last day (default today)")
    p.set_defaults(func=_cmd_rollup)

    p = sub.add_parser("diagnostics", help="D1 to D4, class shares and the spec 04 gate")
    p.add_argument("--days", type=int, default=3)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_diagnostics)

    p = sub.add_parser("addon-check", help="what the in-game addon recorded, and how it fits")
    whose = p.add_mutually_exclusive_group()
    whose.add_argument("--file", help="ForeverAHTrader.lua of a game account; needs no database")
    whose.add_argument(
        "--user", metavar="NAME", help="whose uploaded records (default: the only user with any)"
    )
    p.add_argument("--records", action="store_true", help="also print every record of the --file")
    p.set_defaults(func=_cmd_addon_check)

    p = sub.add_parser("backtest", help="replay the recorded market with the tool's advice")
    p.add_argument("--all", action="store_true", help="the default: everything recorded")
    p.add_argument("--from", type=date.fromisoformat, help="first realm day")
    p.add_argument("--to", type=date.fromisoformat, help="last realm day")
    p.add_argument(
        "--profile", nargs="+", choices=("conservative", "balanced", "aggressive"),
        help="default: all three",
    )  # fmt: skip
    p.add_argument(
        "--strategies", nargs="+", choices=("dip", "route", "vendor", "cycle", "craft"),
        help="default: all",
    )  # fmt: skip
    p.add_argument("--home", type=int, default=111, help="home house")
    p.add_argument("--budget", type=float, default=100.0, help="gold (default 100)")
    p.add_argument("--set", action="append", metavar="NAME=NUMBER", help="change a setting")
    p.add_argument(
        "--user", nargs="?", const="", metavar="NAME",
        help="craft only with this user's professions (no name: the only user with any)",
    )  # fmt: skip
    p.add_argument("--certain", action="store_true", help="sell only from certain sales")
    p.add_argument("--parts", action="store_true", help="also print the tuning and test parts")
    p.add_argument("--fresh", action="store_true", help="do not continue an interrupted run")
    p.add_argument("--blackwater", action="store_true", help="with trades on Blackwater")
    p.set_defaults(func=_cmd_backtest)

    p = sub.add_parser("tune", help="compare settings on the recorded market; changes nothing")
    p.add_argument(
        "--profile", nargs="+", choices=("conservative", "balanced", "aggressive"),
        help="default: balanced",
    )  # fmt: skip
    p.add_argument("--home", type=int, default=111, help="home house")
    p.add_argument("--budget", type=float, default=100.0, help="gold (default 100)")
    p.add_argument("--blackwater", action="store_true", help="with trades on Blackwater")
    p.set_defaults(func=_cmd_tune)

    p = sub.add_parser(
        "track-record", help="what the newest backtests say about each strategy and tier"
    )
    p.add_argument("--home", type=int, default=111, help="home house")
    p.add_argument("--apply", action="store_true", help="store it for the recommendations")
    p.add_argument("--clear", action="store_true", help="remove the stored track record")
    p.add_argument("--blackwater", action="store_true", help="from the runs that trade there")
    p.set_defaults(func=_cmd_track_record)

    p = sub.add_parser("export-dev", help="write the dev dataset to data/export/dev")
    p.add_argument("--days", type=int, default=21)
    p.add_argument("--top", type=int, default=400, help="skus per house")
    p.add_argument("--raw-days", type=int, help="days of order books (default: 48 hours)")
    p.add_argument("--out", help="output folder")
    p.set_defaults(func=_cmd_export_dev)

    p = sub.add_parser("latest", help="refresh sku_latest (market table) for every stream")
    p.set_defaults(func=_cmd_latest)

    p = sub.add_parser("stats", help="compute sku_stats (fair value, tier, seasonality, forecast)")
    p.add_argument("--house", type=int, help="one house (default: all)")
    p.add_argument(
        "--all",
        action="store_true",
        help="first full computation: seasonality and every sku's residuals",
    )
    p.add_argument("--seasonal", action="store_true", help="recompute seasonal profiles now")
    p.add_argument(
        "--full",
        choices=("ab", "all", "none"),
        help="recompute walk-forward residuals (default: the schedule)",
    )
    p.set_defaults(func=_cmd_stats)

    p = sub.add_parser("opportunities", help="regenerate opportunities now (spec 07)")
    p.add_argument("--house", type=int, help="one house (default: all)")
    p.set_defaults(func=_cmd_opportunities)

    p = sub.add_parser("crafting", help="recalculate every recipe now (spec 08)")
    p.add_argument("--house", type=int, help="house (default: the home house)")
    p.set_defaults(func=_cmd_crafting)

    p = sub.add_parser("model-quality", help="forecast skill and band coverage per tier")
    p.add_argument("--house", type=int, help="one house (default: all)")
    p.set_defaults(func=_cmd_model_quality)

    p = sub.add_parser("import-dev", help="load a dev dataset into an empty database")
    p.add_argument("--src", help="dataset folder (default data/export/dev)")
    p.add_argument("--force", action="store_true", help="replace the market tables")
    p.set_defaults(func=_cmd_import_dev)

    items = sub.add_parser("items", help="item metadata").add_subparsers(
        dest="items_command", required=True
    )
    p = items.add_parser("backfill", help="drain the metadata queue now (no hourly caps)")
    p.add_argument("--max-blizzard", type=int, default=100_000)
    p.add_argument("--max-wowhead", type=int, default=10_000)
    p.add_argument("--vendors", action="store_true", help="load vendor_items.yaml first")
    p.set_defaults(func=_cmd_items_backfill)
    p = items.add_parser("tooltips", help="fetch every missing Wowhead tooltip now (P08)")
    p.add_argument("--max-wowhead", type=int, default=20_000)
    p.set_defaults(func=_cmd_items_tooltips)
    p = items.add_parser("show", help="one item's metadata, skus and vendor price")
    p.add_argument("id", type=int)
    p.add_argument("--raw", action="store_true", help="include the stored API document")
    p.set_defaults(func=_cmd_items_show)
    p = items.add_parser("coverage", help="share of skus and listed quantity with metadata")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_items_coverage)

    recipes = sub.add_parser("recipes", help="professions and recipes (P09)").add_subparsers(
        dest="recipes_command", required=True
    )
    p = recipes.add_parser("load", help="load every recipe from the API (about 4 minutes)")
    p.set_defaults(func=_cmd_recipes_load)
    p = recipes.add_parser("coverage", help="recipe coverage per profession (spec 08)")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_recipes_coverage)
    accounts = sub.add_parser("users", help="accounts (P09B)").add_subparsers(
        dest="users_command", required=True
    )
    p = accounts.add_parser("list", help="every account")
    p.set_defaults(func=_cmd_users)
    for name, text in (
        ("add", "create an account (asks for the first password)"),
        ("reset", "set a new password (ends the user's sessions)"),
        ("disable", "refuse logins and end the user's sessions"),
        ("enable", "allow logins again"),
        ("unlock", "lift the login lock after too many wrong passwords (no restart)"),
    ):
        p = accounts.add_parser(name, help=text)
        p.add_argument("username")
        if name in ("add", "reset"):
            p.add_argument("--stdin", action="store_true", help="read the password from stdin")
            p.add_argument(
                "--keep",
                action="store_true",
                help="do not ask for a new password at the next login (your own account)",
            )
        if name == "add":
            p.add_argument("--admin", action="store_true", help="give admin rights")
        p.set_defaults(func=_cmd_users)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        level = "DEBUG" if args.verbose else load_settings().log_level
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not args.verbose:
        # One line per request would flood the worker log (metadata makes thousands).
        logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        result: int = args.func(args)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    return result


if __name__ == "__main__":
    sys.exit(main())
