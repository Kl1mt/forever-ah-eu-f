"""P18: the download of the in-game addon (spec 12 section 11)."""

from __future__ import annotations

import io
import os
import re
import zipfile
from dataclasses import replace
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from fah.api import addon
from fah.api import app as api_app
from fah.config import ADDON_DIR
from tests.test_api import BASE, PASSWORD
from tests.test_onboarding import BOB_PW, _client, app_db  # noqa: F401 (fixture)

URL = "/api/addon/download"
REPO = Path(__file__).resolve().parents[2]
TOC = f"{addon.NAME}.toc"
FILES = {
    TOC: b"## Interface: 1\n## Title: Invented\n## Version: 1.2.3\n\nB.lua\nsub/A.lua\n",
    "B.lua": b"print(1)\n",
    "sub/A.lua": b"\x00\xff",
}
HIDDEN = {".DS_Store": b"x", ".idea/x.xml": b"x", "sub/.A.lua.swp": b"x"}


def _write(root: Path, files: dict[str, bytes]) -> Path:
    """`files` in the addon's folder below `root`; returns that folder."""
    folder = root / addon.NAME
    for name, content in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(content)
    return folder


def _unpack(body: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(body)) as zf:
        return {name: zf.read(name) for name in zf.namelist()}


def test_the_zip_holds_one_folder_with_the_files_and_nothing_else(tmp_path: Path) -> None:
    folder = _write(tmp_path, FILES | HIDDEN)
    (folder / "empty").mkdir()
    (tmp_path / ".luacheckrc").write_bytes(b"x")  # beside the folder, as in the repository
    (tmp_path / "notes.txt").write_bytes(b"x")
    assert _unpack(addon.pack(folder)) == {f"{addon.NAME}/{n}": c for n, c in FILES.items()}


def test_the_addon_of_the_repository_is_packed_whole() -> None:
    folder = ADDON_DIR / addon.NAME
    files = {
        path.relative_to(ADDON_DIR).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file() and not path.name.startswith(".")
    }
    assert f"{addon.NAME}/{TOC}" in files
    assert _unpack(addon.pack(folder)) == files
    assert re.fullmatch(r"\d+\.\d+\.\d+", addon.version(folder))


def test_the_same_files_give_the_same_bytes(tmp_path: Path) -> None:
    one = _write(tmp_path / "one", FILES)
    two = _write(tmp_path / "two", dict(reversed(FILES.items())))
    for n, path in enumerate(two.rglob("*"), start=1):
        os.utime(path, (n * 10**8, n * 10**8))
        path.chmod(0o700)
    body = addon.pack(one)
    assert addon.pack(two) == body
    with zipfile.ZipFile(io.BytesIO(body)) as zf:
        # The order of a folder differs from disk to disk, so it must not come from there.
        assert zf.namelist() == sorted(zf.namelist())
        assert {entry.external_attr >> 16 for entry in zf.infolist()} == {0o644}
    (two / "B.lua").write_bytes(b"print(2)\n")
    assert addon.pack(two) != body


def test_the_app_registers_the_download() -> None:
    """A route exists once its module is imported, and this file imports it. So no other
    test here would notice an app that leaves it out."""
    assert vars(api_app).get("addon") is addon


@pytest.mark.db
def test_every_user_can_download_it_and_nobody_chooses_a_path(
    app_db: tuple[Any, psycopg.Connection],  # noqa: F811
    tmp_path: Path,
) -> None:
    app, db = app_db
    with _client(app, "admin", PASSWORD) as admin:
        r = admin.get(URL)  # the default folder: the addon of the repository
        offered = addon.version(ADDON_DIR / addon.NAME)
        assert r.status_code == 200, r.text
        assert f'filename="{addon.NAME}-{offered}.zip"' in r.headers["content-disposition"]
        r = admin.post("/api/admin/users", json={"username": "bob", "password": BOB_PW})
        assert r.status_code == 201, r.text
    db.execute("UPDATE app_user SET must_change_password = false")
    folder = _write(tmp_path, FILES | HIDDEN)
    app.state.settings = replace(app.state.settings, addon_dir=tmp_path)
    with _client(app, "bob", BOB_PW) as bob:
        r = bob.get(URL)
        assert r.status_code == 200, r.text
        assert r.content == addon.pack(folder)
        assert r.headers["content-type"] == "application/zip"
        assert (
            r.headers["content-disposition"] == 'attachment; filename="ForeverAHTrader-1.2.3.zip"'
        )
        for query in ("path=../../etc/passwd", "file=B.lua", "version=9", "dir=/"):
            same = bob.get(f"{URL}?{query}")
            assert same.content == r.content, query
            assert same.headers["content-disposition"] == r.headers["content-disposition"], query
        assert bob.get(f"{URL}/B.lua").status_code == 404
        # It is made at each request, so a new version shows at once.
        _write(tmp_path, {TOC: FILES[TOC].replace(b"1.2.3", b"1.2.4")})
        assert '"ForeverAHTrader-1.2.4.zip"' in bob.get(URL).headers["content-disposition"]
    r = TestClient(app, base_url=BASE).get(URL)
    assert (r.status_code, r.json()) == (401, {"error": "not logged in"})


@pytest.mark.db
def test_a_server_without_the_addon_says_so_and_names_no_path(
    app_db: tuple[Any, psycopg.Connection],  # noqa: F811
    tmp_path: Path,
) -> None:
    def toc(content: bytes) -> dict[str, bytes]:
        return FILES | {TOC: content}

    broken = {
        "no folder": {},
        "no toc": {"B.lua": b""},
        "toc that cannot be read": {f"{TOC}/x": b""},  # a folder of that name
        "toc that is no text": toc(b"## Version: 1\n\xff\xfe"),
        "no version": toc(b"## Title: Invented\nVersion: 1\n"),
        "empty version": toc(b"## Version:\n1.2.3\n"),
        "version unfit for a file name": toc(b'## Version: 1.0"; filename="x.exe\n'),
    }
    app, _ = app_db
    with _client(app, "admin", PASSWORD) as admin:
        for n, (name, files) in enumerate(broken.items()):
            root = tmp_path / str(n)
            _write(root, files)
            app.state.settings = replace(app.state.settings, addon_dir=root)
            r = admin.get(URL)
            assert r.status_code == 404, name
            assert r.json() == {"error": "the addon is not on this server"}, name


def test_the_backend_image_holds_the_addon() -> None:
    """In the image the default folder does not exist: only this pair of lines offers the
    addon there."""
    last_stage = (REPO / "deploy" / "Dockerfile.backend").read_text().rpartition("\nFROM ")[2]
    copy = re.search(r"^COPY addon (/\S+)$", last_stage, re.MULTILINE)
    assert copy is not None
    assert re.search(rf"\bADDON_DIR={re.escape(copy[1])}$", last_stage, re.MULTILINE)
    ignored = (REPO / ".dockerignore").read_text().splitlines()
    assert not [line for line in ignored if "addon" in line and not line.startswith("#")]
