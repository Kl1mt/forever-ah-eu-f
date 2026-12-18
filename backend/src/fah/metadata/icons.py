"""Icon files under `data/icons/` (spec 01 section 5).

Each icon is downloaded once, as `{icon}.jpg`. Blizzard serves icons by file data id
(`render.worldofwarcraft.com/.../{id}.jpg`), Wowhead by name (`wow.zamimg.com`); both
stems share the directory without clashing (numbers vs names). `placeholder.jpg` stands
in for items without an icon.
"""

from __future__ import annotations

import logging
import re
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


def download(http: httpx.Client, icons_dir: Path, icon: str, url: str | None = None) -> bool:
    """Download `icon` unless it is already there. True when the file exists after."""
    try:
        path = icon_path(icons_dir, icon)
    except ValueError as exc:  # a name from a third party that can never be a file
        log.warning("icon: %s", exc)
        return False
    if path.exists():
        return True
    url = url or ICON_URL.format(icon=icon)
    try:
        r = http.get(url, headers={"User-Agent": USER_AGENT})
    except (httpx.TransportError, httpx.TimeoutException) as exc:
        log.warning("icon %s: %s", icon, type(exc).__name__)
        return False
    if r.status_code != 200 or not r.content.startswith(b"\xff\xd8"):
        log.info("icon %s: HTTP %d from %s", icon, r.status_code, url)
        return False
    icons_dir.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(r.content)
    tmp.replace(path)
    return True


def ensure_placeholder(http: httpx.Client, icons_dir: Path) -> bool:
    path = icon_path(icons_dir, PLACEHOLDER)
    if path.exists():
        return True
    if not download(http, icons_dir, PLACEHOLDER_SOURCE):
        return False
    shutil.copyfile(icon_path(icons_dir, PLACEHOLDER_SOURCE), path)
    return True
