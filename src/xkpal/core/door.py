"""Lets the other windows of this app on this computer look after this server too.

A window that wants in leaves an empty file in this server's folder. Only the same user can do that. Then this app opens
a control panel that only this computer can reach, on a free port, and writes its key beside it. It closes by itself when
nobody has used it for a while. Nothing of it is loaded before somebody asks.
"""

from __future__ import annotations

import contextlib
import logging
import os
from typing import TYPE_CHECKING, Any

from .files import write_json

if TYPE_CHECKING:
    from .engine import Engine

logApp = logging.getLogger(__name__)

ASK = "door.ask"
KEY = "door.json"
LOCK = "app.lock"  # There while the app is open for this server.
CLOSES_AFTER = 60.0


class Door:
    """The way in for other windows of this app."""

    def __init__(self, objEngine: Engine) -> None:
        """Nothing is open yet."""
        self._objEngine = objEngine
        self._pthAsk, self._pthKey = objEngine.objPaths.pthRoot / ASK, objEngine.objPaths.pthRoot / KEY
        self._objServer: Any = None
        self._dblUsed = 0.0

    @property
    def open(self) -> bool:
        """Says if other windows can come in now."""
        return self._objServer is not None

    def tick(self, dblNow: float) -> None:
        """Looks if somebody asked, and closes the door when nobody is left."""
        if self._pthAsk.exists():
            self._pthAsk.unlink(missing_ok=True)
            self._dblUsed = dblNow
            self.close()
            self._open()
        elif self._objServer is not None:
            if self._objServer.dicConnections:
                self._dblUsed = dblNow
            elif dblNow - self._dblUsed > CLOSES_AFTER:
                self.close()

    def _open(self) -> None:
        """Opens the door and writes down how to come in."""
        from .site.door import DoorHost
        from .site.server import Server

        objHost = DoorHost(self._objEngine)
        objServer = Server(objHost)
        objServer.start()
        if objServer.strProblem:
            logApp.warning("Other windows cannot look after this server: %s", objServer.strProblem)
            objServer.stop()
            return
        self._objServer = objServer
        objManagers = objHost.objManagers
        write_json(
            self._pthKey,
            {
                "port": objServer.intPort,
                "id": objManagers.objOwner.strId,
                "key": objManagers.strKey,
                "process": os.getpid(),
            },
            blnPrivate=True,
        )

    def close(self) -> None:
        """Closes the door. The key is worth nothing after that."""
        if self._objServer is not None:
            self._objServer.stop()
            self._objServer = None
        with contextlib.suppress(OSError):
            self._pthKey.unlink(missing_ok=True)
