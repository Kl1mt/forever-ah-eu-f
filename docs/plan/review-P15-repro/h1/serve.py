"""Start the real API (uvicorn, one process, as `fah api` does) on 127.0.0.1:<port> against
the review database. Usage: uv run python serve.py <port> [fresh]"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import h1common as H
import uvicorn

from fah.api.app import create_app

port = int(sys.argv[1])
if len(sys.argv) > 2 and sys.argv[2] == "fresh":
    H.fresh_db().close()
app = create_app(H.settings(Path(tempfile.mkdtemp()), cookie_secure=False))
uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", proxy_headers=False, server_header=False, access_log=False)
