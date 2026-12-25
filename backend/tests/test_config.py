from __future__ import annotations

from pathlib import Path

import pytest

from fah.config import ADDON_DIR, ConfigError, Secret, load_settings, parse_env_file


def test_defaults(tmp_path: Path) -> None:
    s = load_settings({}, env_file=tmp_path / "missing.env")
    assert s.blizzard_region == "eu"
    assert s.ruleset_id == 2
    assert s.houses == (111, 114, 117)
    assert s.hourly_retention_days == 70
    assert s.raw_retention_days == 14
    assert s.addon_dir == Path(__file__).resolve().parents[2] / "addon"
    with pytest.raises(ConfigError):
        s.require_blizzard()


def test_env_file_and_override(tmp_path: Path) -> None:
    f = tmp_path / ".env"
    f.write_text(
        "# comment\n"
        "BLIZZARD_CLIENT_ID=abc\n"
        "export BLIZZARD_CLIENT_SECRET='s3cret'\n"
        'FAH_HOUSES="111, 117"\n'
        "RAW_RETENTION_DAYS=30\n"
    )
    s = load_settings({"RAW_RETENTION_DAYS": "45"}, env_file=f)
    assert s.blizzard_client_id == "abc"
    assert s.blizzard_client_secret.get() == "s3cret"
    assert s.houses == (111, 117)
    assert s.raw_retention_days == 45
    s.require_blizzard()


def test_addon_dir(tmp_path: Path) -> None:
    """An empty line in the .env must not offer the API's working directory."""
    f = tmp_path / ".env"
    f.write_text("ADDON_DIR=\n")
    assert load_settings({}, env_file=f).addon_dir == ADDON_DIR
    assert load_settings({"ADDON_DIR": "/app/addon"}, env_file=f).addon_dir == Path("/app/addon")


def test_secret_never_printed(tmp_path: Path) -> None:
    s = load_settings({"BLIZZARD_CLIENT_SECRET": "hunter2"}, env_file=tmp_path / "x")
    assert "hunter2" not in repr(s)
    assert "hunter2" not in str(s.blizzard_client_secret)
    assert Secret("a") == Secret("a")


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("HOURLY_RETENTION_DAYS", "abc"),
        ("RAW_RETENTION_DAYS", "0"),
        ("BLIZZARD_REGION", "mars"),
        ("LOG_LEVEL", "LOUD"),
        ("FAH_HOUSES", "111,x"),
        ("FAH_HOUSES", ","),  # P15 A-10: no house at all polled nothing, silently
        ("FAH_HOUSES", " , "),
        ("FAH_HOUSES", "111,111"),
        ("FAH_HOUSES", "111,0"),
        ("FAH_HOUSES", "-111"),
    ],
)
def test_bad_values(tmp_path: Path, key: str, value: str) -> None:
    with pytest.raises(ConfigError):
        load_settings({key: value}, env_file=tmp_path / "x")


def test_malformed_env_line(tmp_path: Path) -> None:
    f = tmp_path / ".env"
    f.write_text("NOT A PAIR\n")
    with pytest.raises(ConfigError):
        parse_env_file(f)
