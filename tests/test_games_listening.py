"""Halo servers that tell of cheats by themselves, with a stand-in that speaks their way."""

from __future__ import annotations

import asyncio
import json
import threading
from collections.abc import Iterator
from typing import Any

import pytest

from conftest import free_port, until
from xkpal.core.games import listening
from xkpal.core.games.signs import read_rules
from xkpal.core.games.talking import HALO


class Halo:
    """The remote control of such a server."""

    def __init__(self, strTalk: str) -> None:
        """Opens it on a free port."""
        self.intPort, self.strTalk, self.lstHeard = free_port(), strTalk, list[dict[str, Any]]()
        self._objLoop, self._evtOpen = asyncio.new_event_loop(), threading.Event()
        self._lstLines: list[Any] = []
        self.dicSays: dict[str, dict[str, Any]] = {}
        threading.Thread(target=self._run, daemon=True).start()
        assert self._evtOpen.wait(10)

    def _run(self) -> None:
        """Its thread."""
        from aiohttp import web

        async def talk(objAsked: web.Request) -> web.WebSocketResponse:
            """One line."""
            objLine = web.WebSocketResponse(protocols=(HALO[self.strTalk][1],))
            await objLine.prepare(objAsked)
            self._lstLines.append(objLine)
            async for objSaid in objLine:
                dicSaid = json.loads(objSaid.data)
                self.lstHeard.append(dicSaid)
                if dicSaid["type"] == "auth":
                    await objLine.send_json({"type": "auth", "ok": dicSaid["password"] == "secret"})
                elif dicSaid["type"] == "command":
                    dicReply = self.dicSays.get(dicSaid[HALO[self.strTalk][2]], {"ok": False, "text": "No."})
                    await objLine.send_json({"type": "event", "event": "chat"})
                    await objLine.send_json({"type": "reply", "id": dicSaid["id"], "ok": True} | dicReply)
            return objLine

        async def begin() -> None:
            """Opens the door."""
            objApp = web.Application()
            objApp.router.add_get(HALO[self.strTalk][0], talk)
            objRunner = web.AppRunner(objApp)
            await objRunner.setup()
            await web.TCPSite(objRunner, "127.0.0.1", self.intPort).start()
            self._evtOpen.set()

        asyncio.set_event_loop(self._objLoop)
        self._objLoop.run_until_complete(begin())
        self._objLoop.run_forever()

    def tell(self, varWhat: Any) -> None:
        """Tells everybody on a line."""
        strText = varWhat if isinstance(varWhat, str) else json.dumps(varWhat)
        for objLine in self._lstLines:
            asyncio.run_coroutine_threadsafe(objLine.send_str(strText), self._objLoop).result(5)

    def close(self) -> None:
        """Ends it."""
        self._objLoop.call_soon_threadsafe(self._objLoop.stop)


@pytest.fixture(params=["reclaimer", "opence"])
def halo(request: pytest.FixtureRequest) -> Iterator[Halo]:
    """One of each kind."""
    objMade = Halo(request.param)
    yield objMade
    objMade.close()


def test_what_it_tells(halo: Halo) -> None:
    """Only what happens now, and only names. Nonsense in between does not end the line."""
    lstTold: list[tuple[str, str, bool]] = []
    lstChat: list[tuple[str, str]] = []
    objEar = listening.Ear(
        halo.strTalk, halo.intPort, "secret", lambda *tupOne: lstTold.append(tupOne), lambda *tupOne: lstChat.append(tupOne)
    )
    until(lambda: len(halo.lstHeard) == (2 if halo.strTalk == "opence" else 1))
    dicCheat = {"type": "event", "event": "cheat", "name": "Ben", "category": "aim", "detail": "snap", "action": "kicked"}
    halo.tell(dicCheat | {"replay": True})
    halo.tell("{")
    halo.tell([1])
    halo.tell({"type": "event", "event": "chat", "name": "Mia", "text": "!rank"})
    halo.tell(dicCheat)
    halo.tell({"type": "event", "event": "speed_hack", "names": ["Max", ""], "rate": 1.4, "action": "logged"})
    until(lambda: len(lstTold) == 2)
    assert lstChat == [("Mia", "!rank")]
    assert lstTold == [("Ben", "aim snap (kicked)", True), ("Max", "speed x1.4 (logged)", False)]
    assert objEar.open
    objEar.close()
    until(lambda: not objEar.open)


def test_a_wrong_password_ends_it(halo: Halo) -> None:
    """And nobody there too. The next look at the server tries again."""
    objEar = listening.Ear(halo.strTalk, halo.intPort, "wrong", print)
    until(lambda: not objEar.open)
    objEar = listening.Ear(halo.strTalk, free_port(), "secret", print)
    until(lambda: not objEar.open)


def test_how_much_it_counts() -> None:
    """Only somebody the server itself threw out is a certain sign."""
    dicRules = {"kinds": [{"id": "speed", "words": "speed"}], "lines": [], "sure": 3, "ban": 2, "day": 9, "month": 9}
    objRules = read_rules(dicRules)
    objSign = objRules.told("Max", "speed x2 (kicked)", True, 5)
    assert (objSign.strCheat, objSign.dblWeight) == ("a speed hack", 3)
    assert objRules.told("Max", "speed x2", False, 5).dblWeight == 1
