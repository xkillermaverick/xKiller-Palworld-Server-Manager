"""What the app does about a server of another game on its own: it lets an empty one sleep, and looks for new versions.

One that sleeps is closed, and the app keeps its ports (``door``). Whoever wants to join wakes it. That only works when
it is known who plays: to the app an empty server and one that tells nothing look the same.
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

from .. import steamcmd
from ..events import Kind
from ..steamcmd import SteamError
from ..tasks import Cancelled, Task
from ..text import count
from . import door

if TYPE_CHECKING:
    from .server import GameServer

logApp = logging.getLogger(__name__)

# How the games of Minecraft's own protocol are called in the list. Their players see what goes on.
MINECRAFT = ("minecraft-java", "mohist", "ketting")
_AGAIN = 60.0  # Seconds before it tries again to get its ports.
_LOOK_EVERY = 3600.0
_WARNED = 600.0  # Seconds the players get before an update.


class Care:
    """Looks after one server."""

    def __init__(self, objServer: GameServer) -> None:
        """Nothing is due yet."""
        self._objServer, self._objOwn = objServer, objServer.objOwn
        self._objDoor: door.Door | None = None
        # When somebody was there last, when the door was tried last, and when Steam was asked last.
        self.dblBusy = self._dblLooked = time.time()
        self._dblTried = 0.0
        # A build that is newer than the one here, and the last one that was told or brought.
        self.strNewer = self._strTold = self._strBrought = ""

    # Sleeping

    @property
    def tells(self) -> bool:
        """Says if it is known who plays. A log counts once it has named somebody, and only from its first line on."""
        objServer = self._objServer
        return objServer.objNow is not None or (
            objServer.from_start and bool(objServer.objGame.says("in")) and bool(objServer.objLadder.best())
        )

    def off(self, dblNow: float) -> None:
        """It sleeps: waits at its door, and wakes it when somebody means it."""
        if not self._objOwn.blnAsleep:
            return
        if self._objDoor is not None:
            if self._objDoor.blnKnocked:
                self._objServer.want(True)
            return
        if dblNow < self._dblTried + _AGAIN:
            return
        self._dblTried = dblNow
        objServer = self._objServer
        fncTold = objServer.objEngine.told
        tupWords = (
            fncTold("This server sleeps. Join to wake it."),
            fncTold("The server wakes up. Try again in a minute."),
            objServer.most,
        )
        try:
            self._objDoor = door.Door(objServer.doors(), tupWords if objServer.objGame.strId in MINECRAFT else None)
            objServer.strProblem = ""
        except OSError:
            objServer.strProblem = "Another program uses one of its ports, so nobody can wake it."

    def on(self, dblNow: float) -> None:
        """It runs: counts how long it has been empty, and looks for what is new."""
        intMinutes = self._objOwn.intSleep
        if not intMinutes or self._objServer.players or not self.tells:
            self.dblBusy = dblNow
        elif dblNow - self.dblBusy >= intMinutes * 60:
            self.dblBusy = dblNow
            self._objServer.begin("Stopping", self._rest)
            return
        self._renew(dblNow)

    def _rest(self, objTask: Task) -> None:
        """Ends it. It is still one that somebody wants to run."""
        self._objServer.end(objTask, f"Nobody played for {count(self._objOwn.intSleep, 'minute')}.")
        self._objOwn.blnAsleep = True
        self._objServer.objEngine.save_settings()

    def wake(self) -> None:
        """It starts, or somebody wants it off: its ports are free again."""
        self.close()
        self.dblBusy = time.time()
        if self._objOwn.blnAsleep:
            self._objOwn.blnAsleep = False
            self._objServer.objEngine.save_settings()

    def close(self) -> None:
        """Gives the ports back."""
        objDoor, self._objDoor, self._dblTried = self._objDoor, None, 0.0
        if objDoor is not None:
            objDoor.close()

    # New versions

    def _renew(self, dblNow: float) -> None:
        """Looks every hour, and brings what is new when that bothers nobody."""
        objServer, strDo = self._objServer, self._objOwn.strNewVersion
        if not strDo or not objServer.objGame.steam or objServer.objGame.elsewhere:
            return
        if self.strNewer and strDo != "tell" and self.tells and not objServer.players:
            self._strBrought, self.strNewer = self.strNewer, ""
            objServer.update()
        elif self.strNewer and strDo == "always":
            self._strBrought, self.strNewer = self.strNewer, ""
            objServer.close_at(dblNow + _WARNED, "update")
        elif dblNow >= self._dblLooked + _LOOK_EVERY:
            self._dblLooked = dblNow
            objServer.objEngine.background(self._look, "game-newer", blnHeavy=True)

    def _look(self) -> None:
        """Asks Steam for the newest build."""
        objServer, objGame = self._objServer, self._objServer.objGame
        strHere, _strBranch = steamcmd.installed(objServer.root, objGame.steam)
        if not strHere:
            return
        try:
            with objServer.objPart.lckSteam:
                objSteam = objServer.objEngine.steamcmd
                strThere = objSteam.latest_build(Task("Looking for updates"), objGame.steam, self._objOwn.strBranch)
        except (SteamError, Cancelled, OSError) as excError:
            logApp.info("Steam did not say what is new for %s: %s", self._objOwn.strName, excError)
            return
        # One that was brought and is still another one does not come again every hour.
        if not strThere or strThere in (strHere, self._strBrought):
            return
        self.strNewer = strThere
        if self._strTold != strThere:
            self._strTold = strThere
            strTitle = f"There is a new version for {self._objOwn.strName}"
            objServer.announce(Kind.UPDATE_AVAILABLE, strTitle, objGame.strName)
