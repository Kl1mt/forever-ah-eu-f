"""Icon files under `data/icons/` (spec 01 section 5).

Each icon is downloaded once, as `{icon}.jpg`. Blizzard serves icons by file data id
(`render.worldofwarcraft.com/.../{id}.jpg`), Wowhead by name (`wow.zamimg.com`); both
stems share the directory without clashing (numbers vs names). `placeholder.jpg` stands
in for items without an icon.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import shutil
from pathlib import Path

import httpx

from fah.metadata.wowhead import ICON_URL, USER_AGENT

log = logging.getLogger(__name__)

PLACEHOLDER = "placeholder"
PLACEHOLDER_SOURCE = "inv_misc_questionmark"
_SAFE = re.compile(r"^[A-Za-z0-9_\-]{1,100}$")


def icon_path(icons_dir: Path, icon: str) -> Path:
    if not _SAFE.match(icon):
        raise ValueError(f"unsafe icon name {icon!r}")
    return icons_dir / f"{icon}.jpg"


def fetch(http: httpx.Client, icons_dir: Path, icon: str, url: str | None = None) -> str:
    """Download `icon` unless it is already there. 'ok': the file exists. 'missing': the
    host has no such icon (or the name is unsafe). 'failed': no answer, 429 or a server
    error, which may pass, so the icon is worth another try."""
    try:
        path = icon_path(icons_dir, icon)
    except ValueError as exc:  # a name from a third party that can never be a file
        log.warning("icon: %s", exc)
        return "missing"
    if path.exists():
        return "ok"
    url = url or ICON_URL.format(icon=icon)
    try:
        r = http.get(url, headers={"User-Agent": USER_AGENT})
    except (httpx.TransportError, httpx.TimeoutException) as exc:
        log.warning("icon %s: %s", icon, type(exc).__name__)
        return "failed"
    if r.status_code == 429 or r.status_code >= 500:
        log.warning("icon %s: HTTP %d from %s", icon, r.status_code, url)
        return "failed"
    if r.status_code != 200 or not r.content.startswith(b"\xff\xd8"):
        log.info("icon %s: HTTP %d from %s", icon, r.status_code, url)
        return "missing"
    icons_dir.mkdir(parents=True, exist_ok=True)
    # A name of its own: the worker and `fah items backfill` may fetch the same icon at
    # the same time, and a shared name let one rename the file the other was writing.
    tmp = path.with_name(f"{icon}.{os.getpid()}-{secrets.token_hex(4)}.tmp")
    try:
        tmp.write_bytes(r.content)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)
    return "ok"


def download(http: httpx.Client, icons_dir: Path, icon: str, url: str | None = None) -> bool:
    """`fetch`, as True when the file exists after."""
    return fetch(http, icons_dir, icon, url) == "ok"


def ensure_placeholder(http: httpx.Client, icons_dir: Path) -> bool:
    path = icon_path(icons_dir, PLACEHOLDER)
    if path.exists():
        return True
    if not download(http, icons_dir, PLACEHOLDER_SOURCE):
        return False
    shutil.copyfile(icon_path(icons_dir, PLACEHOLDER_SOURCE), path)
    return True
