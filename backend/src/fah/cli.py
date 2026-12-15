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
