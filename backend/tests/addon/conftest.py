from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.addon.game import Game


@pytest.fixture
def game() -> Iterator[Game]:
    """The addon in a running client. No test may end with an error nobody expected."""
    game = Game()
    yield game
    assert game.errors == []
    assert game.fields("error") == []
