"""P18: the in-game addon as a download (spec 12 section 11).

The zip is made from the addon's folder at each request: no list of its files stands here,
and nothing in a request can name another path.
"""

from __future__ import annotations

import io
import logging
import re
import zipfile
from pathlib import Path

from fastapi import Request
from fastapi.responses import Response

from fah.api.common import ApiError
from fah.api.market import _st
from fah.api.routes import private

log = logging.getLogger(__name__)

NAME = "ForeverAHTrader"  # the addon's folder in the game; its `.toc` has the same name
# The version becomes part of a file name, so nothing but these characters may be in it.
VERSION = re.compile(r"^## Version:[ \t]*([0-9A-Za-z.-]+)[ \t]*$", re.MULTILINE)


def version(folder: Path) -> str:
    """The version in the addon's `.toc`, the one the game shows."""
    found = VERSION.search((folder / f"{NAME}.toc").read_text("utf-8"))
    if found is None:
        raise ValueError(f"{NAME}.toc names no version")
    return found[1]


def pack(folder: Path) -> bytes:
    """The addon's folder as a zip, hidden files left out. The order, time and rights of the
    files do not come from the disk, so the same files always give the same bytes."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for path in sorted(folder.rglob("*")):
            inside = path.relative_to(folder)
            if not path.is_file() or any(part.startswith(".") for part in inside.parts):
                continue
            entry = zipfile.ZipInfo(f"{NAME}/{inside.as_posix()}")  # dated 1980-01-01
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16  # zipfile's own default is 0600: for the owner only
            zf.writestr(entry, path.read_bytes())
    return out.getvalue()


@private.get("/addon/download")
def download(request: Request) -> Response:
    folder = _st(request).settings.addon_dir / NAME
    try:
        filename = f"{NAME}-{version(folder)}.zip"
        body = pack(folder)
    except (OSError, ValueError) as exc:
        # The server was installed without the addon. Its paths are for the log only.
        log.error("no addon to download in %s: %s", folder, exc)
        raise ApiError(404, "the addon is not on this server") from exc
    return Response(
        body,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
