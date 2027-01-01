"""A channel on Discord for one server of another game, with a stand-in for both sides."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from test_games_server import _run, _wait, games, mine  # noqa: F401 - the fixtures are used by their names
from xkpal.core.games.server import ON


def test_news_and_chat_wait_for_the_channel(bench, mine) -> None:  # noqa: F811
    """Without a channel nothing is kept. What came from Discord does not go back."""
    _run(mine)
    assert mine.news() == []
    mine.objOwn.strChannel = "777"
    mine.objRunner.press("join Mia")
    mine.objRunner.press("raw <Mia> hello there")
    assert _wait(mine, lambda: len(mine.lstNews) == 2)
    assert mine.news() == [("", "Mia joined My world"), ("Mia", "hello there")] and mine.news() == []
    mine.say_for("Olive", "see you at nine")
    mine.objRunner.press("raw <Server> Olive: see you at nine")
    mine.objRunner.press("raw <Mia> fine")
    assert _wait(mine, lambda: mine.lstNews and mine.lstNews[-1] == ("Mia", "fine"))
    assert mine.news() == [("Mia", "fine")]
    assert any("Olive: see you at nine" in strLine for strLine in mine.lstLines)
    mine.objOwn.blnChannelNews = mine.objOwn.blnChannelChat = False
    mine.objRunner.press("leave Mia")
    mine.objRunner.press("raw <Ben> quiet")
    assert _wait(mine, lambda: any("quiet" in strLine for strLine in mine.lstLines))
    assert mine.news() == []


def test_the_bot_joins_a_channel_with_a_server(bench, mine, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """The bot may only read messages when somebody wants that, and only those of this channel count."""
    from xkpal.core.parts import bot

    bench.objEngine.settings.objBot.strServerId = "55"
    mine.objOwn.strChannel = "777"
    lstSent: list[tuple[int, str]] = []
    lstGame: list[str] = []
    monkeypatch.setattr(mine, "say", lstGame.append)
    assert not bot.reads_back(bench.objEngine)
    mine.objOwn.blnChannelBack = True
    assert bot.reads_back(bench.objEngine)

    def channel(intId: int) -> Any:
        """A channel that notes what is written."""

        async def send(strWords: str) -> None:
            """Discord shows it."""
            lstSent.append((intId, strWords))

        return SimpleNamespace(guild=SimpleNamespace(id=55), send=send)

    def message(strText: str, intChannel: int) -> Any:
        """Something somebody wrote."""
        return SimpleNamespace(
            author=SimpleNamespace(id=7, bot=False, display_name="Annie"),
            channel=SimpleNamespace(id=intChannel),
            guild=SimpleNamespace(id=55),
            clean_content=strText,
        )

    async def talk() -> None:
        """Both ways once."""
        objClient = bot._Client(bench.objEngine, lambda *_lstMore, **_dicMore: None)
        assert objClient.intents.message_content
        monkeypatch.setattr(objClient, "get_channel", channel)
        mine.lstNews.extend([("", "My world crashed\nIt ended"), ("Mia", "https://evil.example **x**")])
        await objClient._show_games()
        await objClient._show_games()
        mine.strState = ON
        await objClient.on_message(message("hello", 777))
        await objClient.on_message(message("elsewhere", 778))
        mine.objOwn.blnChannelBack = False
        await objClient.on_message(message("off", 777))
        await objClient.close()

    asyncio.run(talk())
    assert len(lstSent) == 1 and lstSent[0][0] == 777
    assert "crashed" in lstSent[0][1] and "https://" not in lstSent[0][1] and "**Mia**: " in lstSent[0][1]
    assert lstGame == ["Annie: hello"]
