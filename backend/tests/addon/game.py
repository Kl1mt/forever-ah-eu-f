"""The addon inside the fake client (`client/*.lua`), run by Lua 5.1."""

from __future__ import annotations

import base64
import json
import zlib
from pathlib import Path
from typing import Any

from lupa.lua51 import LuaRuntime

from fah.addon.chunks import Part, read_parts

ADDON = Path(__file__).parents[3] / "addon" / "ForeverAHTrader"
CLIENT = Path(__file__).parent / "client"


def _compress(text: bytes, method: int = 0, level: int = 0) -> bytes:
    # the game's methods: 0 raw Deflate (its default), 1 zlib, 2 gzip
    packer = zlib.compressobj(wbits={0: -15, 1: 15, 2: 31}[method])
    return packer.compress(text) + packer.flush()


def items(table: Any) -> list[Any]:
    """The entries of a Lua list in their order."""
    return [table[i] for i in range(1, len(table) + 1)]


def link(item: int, bonus: int | None = None) -> str:
    """The item string of goods in the fake client."""
    return f"item:{item}::::::::29:1485::{f'1:1:{bonus}' if bonus else ''}:::::"


class Game:
    """One client with the addon loaded and the player logged in.

    Strings of the Lua side are bytes, because compressed data is no text."""

    def __init__(self, setup: str = "", runtime: Any = LuaRuntime) -> None:
        self._lua: Any = runtime(encoding=None, unpack_returned_tuples=True)
        load = self._lua.eval(
            b"function(code, name, ...) return assert(loadstring(code, name))(...) end"
        )
        self.state = load((CLIENT / "game.lua").read_bytes(), b"@game.lua")
        self.mail = load((CLIENT / "mailbox.lua").read_bytes(), b"@mailbox.lua", self.state)
        for name in ("merchant.lua", "crafts.lua"):
            load((CLIENT / name).read_bytes(), f"@{name}".encode(), self.state)
        self._lua.globals()[b"C_EncodingUtil"] = self._lua.table_from(
            {b"CompressString": _compress, b"EncodeBase64": base64.b64encode}
        )
        toc = (ADDON / "ForeverAHTrader.toc").read_text("utf-8").splitlines()
        files = [line for line in toc if line and not line.startswith("#")]
        self.version = next(line for line in toc if line.startswith("## Version:"))[11:].strip()
        self.state[b"version"] = self.version.encode()
        self.state[b"files"] = self._lua.table_from(
            self._lua.table_from({b"name": name.encode(), b"code": (ADDON / name).read_bytes()})
            for name in files
        )
        self.do("math.randomseed(1)")  # Lua 5.1 shares its random numbers between clients
        self.do(setup)
        self.do("game.start()")

    def do(self, code: str, **options: Any) -> Any:
        """Runs Lua code that plays the player or the server through `game` and `mail`."""
        run = self._lua.eval(b"function(code, ...) return assert(loadstring(code))(...) end")
        table = self._lua.table_from({k.encode(): v for k, v in options.items()})
        return run(
            b"local game, mail, options = ... " + code.encode(), self.state, self.mail, table
        )

    @property
    def db(self) -> Any:
        """The addon's saved table as it is now."""
        return self._lua.globals()[b"ForeverAHTraderDB"]

    @property
    def saved(self) -> bytes:
        """The saved file as of the last /reload or logout."""
        text: bytes = self.state[b"saved"]
        return text

    @property
    def now(self) -> int:
        return int(self.state[b"now"])

    @property
    def errors(self) -> list[str]:
        """Errors nobody caught, and calls an addon must not make."""
        return [text.decode() for text in items(self.state[b"errors"])]

    @property
    def chat(self) -> list[str]:
        """Every line the player has seen in the chat."""
        return [text.decode() for text in items(self.state[b"chat"])]

    def upload(self) -> list[Part]:
        """What the server reads out of the saved file. It must take every record."""
        parts = [part for part in read_parts(self.saved, self.now) if part is not None]
        assert not any(part.skipped for part in parts)
        return parts

    def holds(self) -> dict[str, dict[str, Any]]:
        """What every character holds, by GUID, as the server reads it after a /reload."""
        self.do("game.reload()")
        [states] = [part.states for part in self.upload() if part.states]
        return states

    def records(self, *kinds: str) -> list[dict[str, Any]]:
        """What the addon has recorded so far, the oldest first."""
        out: list[dict[str, Any]] = []
        for part in items(self.db[b"parts"]):
            out += json.loads(zlib.decompress(base64.b64decode(part[b"data"][6:])))["r"]
        out += [json.loads(text) for text in items(self.db[b"open"])]
        return [r for r in out if not kinds or r["k"] in kinds]

    def fields(self, *kinds: str) -> list[dict[str, Any]]:
        """The same without session, number and time."""
        return [{k: v for k, v in r.items() if k not in "snt"} for r in self.records(*kinds)]
