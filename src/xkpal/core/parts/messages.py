"""Welcomes players and repeats the owner's announcements in the game."""

from __future__ import annotations

import contextlib
from collections.abc import Callable

from .. import duties
from ..engine import PROBLEMS, Engine, Link
from ..events import Event, Kind
from ..features import BaseRuntime
from ..rest import RestError


class Messages(BaseRuntime):
    """Greets players, and repeats messages and commands."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts with nothing planned."""
        super().__init__(objEngine)
        self._setKnown: set[str] | None = None
        self._dblNextAt: float | None = None
        self._intIndex = 0
        self._dblCommandsAt: float | None = None
        self._fncUnsubscribe: Callable[[], None] | None = None

    def start(self) -> None:
        """Plans the first message, and listens for milestones."""
        self._fncUnsubscribe = self.objEngine.objBus.subscribe(self._heard)
        self.reload()

    def reload(self) -> None:
        """Plans again with the new settings."""
        self.objEngine.watch_players("messages", bool(self.objEngine.settings.objMessages.strWelcome.strip()))
        self._dblNextAt = None
        self._dblCommandsAt = None

    def stop(self) -> None:
        """The player list is no longer needed for this."""
        self.objEngine.watch_players("messages", False)
        if self._fncUnsubscribe:
            self._fncUnsubscribe()

    def _heard(self, varMessage: object) -> None:
        """Tells everybody about a milestone, in the language for messages."""
        if not isinstance(varMessage, Event) or varMessage.strKind != Kind.PLAYER_MILESTONE:
            return
        if self.objEngine.settings.objMessages.blnMilestones:
            self._say(self.objEngine.told(f"{varMessage.strTitle}."))

    def tick(self, dblNow: float) -> None:
        """Does what is due."""
        objSnapshot = self.objEngine.objSnapshot
        if objSnapshot.enmLink is not Link.READY:
            self._setKnown = None
            self._dblNextAt = None
            return
        objOptions = self.objEngine.settings.objMessages
        if objSnapshot.tupPlayers is not None:
            self._welcome(objOptions.strWelcome.strip())
        self._run_commands(
            dblNow,
            [strLine.strip() for strLine in objOptions.lstCommands if strLine.strip()],
            objOptions.intCommandMinutes * 60,
        )
        lstLines = [strLine.strip() for strLine in objOptions.lstLines if strLine.strip()]
        if not lstLines or objSnapshot.objMetrics is None or not objSnapshot.objMetrics.intPlayers:
            self._dblNextAt = None
            return
        if self._dblNextAt is None:
            self._dblNextAt = dblNow + objOptions.intEveryMinutes * 60
        elif dblNow >= self._dblNextAt:
            self._dblNextAt = dblNow + objOptions.intEveryMinutes * 60
            self._say(lstLines[self._intIndex % len(lstLines)])
            self._intIndex += 1

    def _run_commands(self, dblNow: float, lstCommands: list[str], dblPause: float) -> None:
        """Sends the repeating commands when it is time."""
        if not lstCommands:
            self._dblCommandsAt = None
        elif self._dblCommandsAt is None:
            self._dblCommandsAt = dblNow + dblPause
        elif dblNow >= self._dblCommandsAt:
            self._dblCommandsAt = dblNow + dblPause
            self.objEngine.background(lambda: self._send(lstCommands), "commands")

    def _send(self, lstCommands: list[str]) -> None:
        """Sends the commands one by one and stops at the first that fails."""
        for strCommand in lstCommands:
            try:
                self.objEngine.run_command(strCommand)
            except PROBLEMS as excError:
                self.objEngine.report_problem("A repeating command did not run", str(excError))
                return

    def _welcome(self, strMessage: str) -> None:
        """Greets everyone who was not there at the last look."""
        # A level of zero means the player is still loading in and would not see it.
        dicPresent = {
            objPlayer.strUserId: objPlayer.strName
            for objPlayer in self.objEngine.objSnapshot.tupPlayers or ()
            if objPlayer.intLevel
        }
        setNew = dicPresent.keys() - self._setKnown if self._setKnown is not None and strMessage else set()
        # PalDefender greets the new player alone, so a second greeting for everyone would only be noise.
        if setNew and not duties.guard_greets(self.objEngine.guard_on_duty()):
            for strUserId in setNew:
                self._say(strMessage.replace("{name}", dicPresent[strUserId]))
        self._setKnown = set(dicPresent)

    def _say(self, strMessage: str) -> None:
        """Sends a message. A server that does not answer is not worth an error here."""
        with contextlib.suppress(RestError):
            self.objEngine.say(strMessage)


def create(objEngine: Engine) -> Messages:
    """Makes this feature for the engine."""
    return Messages(objEngine)
