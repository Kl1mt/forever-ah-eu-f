"""Command line: `fah <command>`."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from fah.config import ConfigError, load_settings


def _cmd_migrate(args: argparse.Namespace) -> int:
    from fah.db import connect
    from fah.db.migrate import migrate

    settings = load_settings()
    with connect(settings) as conn:
        applied = migrate(conn)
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


def _cmd_worker(args: argparse.Namespace) -> int:
    from fah.worker import Worker

    return Worker(load_settings()).run()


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


def _cmd_maintenance(args: argparse.Namespace) -> int:
    import orjson

    from fah.collector.maintenance import run_daily
    from fah.db import connect

    settings = load_settings()
    with connect(settings) as conn:
        detail = run_daily(conn, settings)
    print(orjson.dumps(detail, option=orjson.OPT_INDENT_2, default=str).decode())
    return 0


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

    p = sub.add_parser("worker", help="run the collector loop (poll, pipeline, daily jobs)")
    p.set_defaults(func=_cmd_worker)

    p = sub.add_parser("poll-once", help="poll every stream once and process new snapshots")
    p.add_argument("--houses", type=int, nargs="*")
    p.set_defaults(func=_cmd_poll_once)

    p = sub.add_parser("status", help="latest snapshots, row counts, errors, disk use")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=_cmd_status)

    p = sub.add_parser("maintenance", help="run the daily maintenance job now")
    p.set_defaults(func=_cmd_maintenance)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        level = "DEBUG" if args.verbose else load_settings().log_level
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        result: int = args.func(args)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    return result


if __name__ == "__main__":
    sys.exit(main())
