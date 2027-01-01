"""What the bots can do with servers of other games."""

from __future__ import annotations

import pytest

from conftest import Bench
from test_commands import OWNER
from test_games_server import _run, _wait, games, mine  # noqa: F401 - the fixtures are used by their names
from xkpal.core import actions
from xkpal.core.games.server import OFF, ON


def test_the_bots_look_after_them(bench: Bench, mine) -> None:  # noqa: F811
    """Typed the way people type it on Discord, Telegram or in the chat of the game."""

    def typed(strLine: str) -> str:
        """One line, and what comes back."""
        strId, dicWith = actions.split(strLine)
        return str(actions.perform(bench.objEngine, OWNER, strId, dicWith))

    assert typed("games") == "My world: Off"
    assert typed('game "My world" stop') == "The server is not running."
    assert typed("game world start") == "Started."
    assert _wait(mine, lambda: mine.strState == ON and mine.objTask is None)
    mine.objRunner.press("join Olive")
    assert _wait(mine, lambda: mine.players == 1)
    assert typed("games") == "My world: Running, 1 player"
    assert typed("game_say world Event tonight at nine") == "Message sent."
    assert _wait(mine, lambda: "[Server] Event tonight at nine" in mine.objRunner.pthLog.read_text("utf-8"))
    assert typed("game world stop") == "Started."
    assert _wait(mine, lambda: "[Server] The server closes in 1 minute." in mine.objRunner.pthLog.read_text("utf-8"))
    mine.tick(mine._tupClosing[0] + 1)
    assert _wait(mine, lambda: mine.strState == OFF)
    for strLine in ("game other start", "game world dance", "game world"):
        with pytest.raises(actions.ActionError):
            typed(strLine)


def test_two_that_fit_are_not_guessed(bench: Bench, games, mine, tmp_path) -> None:  # noqa: F811
    """A whole name is always meant as it is."""
    from test_games_server import add_standin

    objOther = add_standin(games, tmp_path / "other")
    objOther.objOwn.strName = "My world 2"
    assert actions.find_game(bench.objEngine, "my world") is mine
    with pytest.raises(actions.ActionError):
        actions.find_game(bench.objEngine, "world")
