"""Halo servers that tell of cheats by themselves. One line to their remote control stays open while they run.

Two projects have that: Project Reclaimer for The Master Chief Collection, and OpenCE. Everything else is heard in the log.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import threading
from collections.abc import Callable
from typing import Any

from .talking import HALO

logApp = logging.getLogger(__name__)

_LOCAL = "127.0.0.1"


def told(dicSaid: dict[str, Any]) -> list[tuple[str, str, bool]]:
    """Who cheats, what was seen, and if the server itself was so sure that it threw them out."""
    strDone = str(dicSaid.get("action") or "")
    blnSure, strAfter = strDone == "kicked", f" ({strDone})" if strDone else ""
    if dicSaid.get("event") == "cheat" and (strName := str(dicSaid.get("name") or "").strip()):
        strSeen = f"{dicSaid.get('category') or ''} {dicSaid.get('detail') or ''}".strip() or "cheat"
        return [(strName, strSeen[:180] + strAfter, blnSure)]
    if dicSaid.get("event") != "speed_hack":
        return []
    varNames = dicSaid.get("names")
    lstNames = varNames if isinstance(varNames, list) else str(varNames or "").split(",")
    strSeen = f"speed x{dicSaid.get('rate') or '?'}{strAfter}"
    return [(str(varOne).strip(), strSeen, blnSure) for varOne in lstNames if str(varOne).strip()]


class Ear:
    """The open line to one server."""

    def __init__(
        self,
        strTalk: str,
        intPort: int,
        strPassword: str,
        fncHeard: Callable[[str, str, bool], None],
        fncChat: Callable[[str, str], None] = lambda _strName, _strText: None,
    ) -> None:
        """Opens it in a thread of its own. ``fncHeard`` gets each name, what was seen, and if it is sure. ``fncChat``
        gets what somebody wrote.
        """
        self._fncChat = fncChat
        self._strTalk, self._intPort, self._strPassword, self._fncHeard = strTalk, intPort, strPassword, fncHeard
        self._objLoop: asyncio.AbstractEventLoop | None = None
        self._objTask: asyncio.Task[None] | None = None
        self._thrEar = threading.Thread(target=self._run, name="game-ear", daemon=True)
        self._thrEar.start()

    @property
    def open(self) -> bool:
        """Says if somebody still listens. It ends when the server hangs up, and then a new one is needed."""
        return self._thrEar.is_alive()

    def close(self) -> None:
        """Hangs up."""
        if self._objLoop is not None and self._objTask is not None:
            with contextlib.suppress(RuntimeError):
                self._objLoop.call_soon_threadsafe(self._objTask.cancel)

    def _run(self) -> None:
        """The thread. Whatever goes wrong ends it, and the next look at the server opens a new line."""

        async def main() -> None:
            """Keeps what close needs."""
            self._objLoop, self._objTask = asyncio.get_running_loop(), asyncio.current_task()
            await self._listen()

        try:
            asyncio.run(main())
        except asyncio.CancelledError:
            return
        except Exception as excError:
            # aiohttp has errors of its own, and its import is not at the top.
            logApp.info("The line to a Halo server ended: %s", excError)

    async def _listen(self) -> None:
        """Signs in, and hands on what the server tells. What it repeats from before does not count again."""
        import aiohttp

        strPath, strWay, _strKey = HALO[self._strTalk]
        async with (
            aiohttp.ClientSession(trust_env=False) as objSession,
            objSession.ws_connect(
                f"ws://{_LOCAL}:{self._intPort}{strPath}", protocols=(strWay,), heartbeat=30, max_msg_size=4_000_000
            ) as objLine,
        ):
            await objLine.send_json({"type": "auth", "password": self._strPassword, "by": "xKiller Outpost"})
            async for objSaid in objLine:
                if objSaid.type is not aiohttp.WSMsgType.TEXT:
                    continue
                try:
                    dicSaid = json.loads(objSaid.data)
                except ValueError:
                    continue
                if not isinstance(dicSaid, dict):
                    continue
                if dicSaid.get("type") == "auth":
                    if dicSaid.get("ok") is not True:
                        return
                    if self._strTalk == "opence":
                        await objLine.send_json({"type": "subscribe", "events": ["moderation", "chat"]})
                elif dicSaid.get("type") == "event" and not dicSaid.get("replay"):
                    for tupOne in told(dicSaid):
                        self._fncHeard(*tupOne)
                    if dicSaid.get("event") == "chat":
                        varText = dicSaid.get("text") or dicSaid.get("message")
                        self._fncChat(str(dicSaid.get("name") or dicSaid.get("player") or ""), str(varText or ""))
