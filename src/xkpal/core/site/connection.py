"""One connection to the site, before anything was asked. Whoever opens too many, or never says a word, is cut off."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

from .shield import plain

if TYPE_CHECKING:
    from .server import Server

MOST_CONNECTIONS = 600
MOST_EACH = 60  # Connections of one address. A browser uses about six for each tab.
PATIENCE = 20.0  # Seconds until a connection has to have asked something.


class Connection(asyncio.Protocol):
    """One connection. Turns away what comes in too large a number, or never says what it wants."""

    def __init__(self, objServer: Server, objInner: Any) -> None:
        """``objInner`` is the part of aiohttp that does the talking."""
        self._objServer, self._objInner = objServer, objInner
        self._strFrom = ""
        self._objPatience: asyncio.TimerHandle | None = None
        self._bytBegin = b""

    def connection_made(self, objTransport: Any) -> None:
        """Counts the connection, and closes it at once when there are too many."""
        self._strFrom = str((objTransport.get_extra_info("peername") or ("",))[0])
        dicCount = self._objServer.dicConnections
        dicCount[self._strFrom] += 1
        # A program that passes visitors on brings all of them from one address.
        blnPassing = self._objServer.trusted(plain(self._strFrom)) or self._objServer.at_door(objTransport)
        blnMany = dicCount[self._strFrom] > MOST_EACH and not blnPassing
        self._objInner.connection_made(objTransport)
        if blnMany or sum(dicCount.values()) > MOST_CONNECTIONS:
            objTransport.abort()
            return
        self._objPatience = asyncio.get_running_loop().call_later(PATIENCE, objTransport.abort)

    def data_received(self, bytData: bytes) -> None:
        """Passes on what arrived. Once the first question is complete, the time is no longer counted."""
        if self._objPatience is not None:
            self._bytBegin = (self._bytBegin + bytData)[-20000:]
            if b"\r\n\r\n" in self._bytBegin:
                self._objPatience.cancel()
                self._objPatience, self._bytBegin = None, b""
        self._objInner.data_received(bytData)

    def eof_received(self) -> bool | None:
        """The other side has nothing more to say."""
        return self._objInner.eof_received()

    def pause_writing(self) -> None:
        """The other side reads slower than this writes."""
        self._objInner.pause_writing()

    def resume_writing(self) -> None:
        """There is room again."""
        self._objInner.resume_writing()

    def connection_lost(self, excError: BaseException | None) -> None:
        """The connection is over."""
        if self._objPatience is not None:
            self._objPatience.cancel()
        dicCount = self._objServer.dicConnections
        dicCount[self._strFrom] -= 1
        if dicCount[self._strFrom] <= 0:
            del dicCount[self._strFrom]
        self._objInner.connection_lost(excError)
