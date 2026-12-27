"""Lets players type commands in the game's chat, without any mod."""

from __future__ import annotations

import logging
import secrets
from dataclasses import dataclass

from .. import access, actions, chat
from ..access import Person
from ..engine import PROBLEMS, Engine, Link
from ..events import Kind, Level
from ..features import BaseRuntime
from ..guard import GuardClient
from ..logs import LogTail
from ..rest import Player
from ..tasks import Task

logApp = logging.getLogger(__name__)

# How long one player waits between two commands, and how long a code counts.
PAUSE = 4.0
CODE_LASTS = 60.0
WAIT_FOR_JOB = 900.0
# A code is asked for before anything that players would notice.
SERIOUS = frozenset({"power", "update", "ban", "settings", "command", "kick"})


@dataclass(slots=True)
class Waiting:
    """A command that waits until the player repeats its code."""

    strCode: str
    strLine: str
    dblUntil: float


class ChatCommands(BaseRuntime):
    """Reads the chat and does what allowed players ask for."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without having read anything."""
        super().__init__(objEngine)
        self._objTail = LogTail()
        self._blnFirst = True
        self._dicLast: dict[str, float] = {}
        self._dicWaiting: dict[str, Waiting] = {}

    def start(self) -> None:
        """Asks for the player list, because a name alone proves nothing."""
        self.objEngine.watch_players("chat", True)

    def stop(self) -> None:
        """The player list is no longer needed for this."""
        self.objEngine.watch_players("chat", False)

    def tick(self, dblNow: float) -> None:
        """Reads the new lines."""
        objProcess = self.objEngine.objProcess
        objGuard = self.objEngine.guard_on_duty()
        if objProcess is None:
            return
        if objProcess.blnKept:
            objProcess.freshen_log()
        pthLog = (objGuard.newest_log() if objGuard else None) or objProcess.pthLogFile
        blnFresh, lstLines = self._objTail.read(pthLog)
        # What was written before the app looked is over. It must not be done again.
        if self._blnFirst or (blnFresh and self.objEngine.objSnapshot.enmLink is Link.READY):
            self._blnFirst = False
            return
        lstOnline = self.objEngine.objSnapshot.tupPlayers or ()
        strMark = self.objEngine.settings.objChat.strMark or "!"
        for strLine in lstLines:
            fncRead = chat.from_guard if "[Chat::" in strLine else chat.from_server
            objSaid = fncRead(strLine, lstOnline)
            if objSaid is not None and objSaid.strText.startswith(strMark):
                self._heard(objSaid.objPlayer, objSaid.strText.removeprefix(strMark).strip(), dblNow)

    def person(self, objPlayer: Player) -> Person:
        """Who this player is, and what they may do here."""
        objOptions = self.objEngine.settings.objChat
        setRights = access.rights(
            objOptions.dicPeople.get(objPlayer.strUserId, ""), self.objEngine.settings.objAccess.lstRoles
        )
        if objOptions.blnAnyoneCanView:
            setRights |= {"view"}
        return Person(f"{objPlayer.strName}, in the game", setRights)

    def _heard(self, objPlayer: Player, strLine: str, dblNow: float) -> None:
        """One command. Too many in a row are left out, and a stranger hears nothing back."""
        objPerson = self.person(objPlayer)
        if not objPerson.setRights or dblNow - self._dicLast.get(objPlayer.strUserId, 0) < PAUSE:
            return
        if len(self._dicLast) > 500:
            self._dicLast.clear()
        self._dicLast[objPlayer.strUserId] = dblNow
        objWaiting = self._dicWaiting.pop(objPlayer.strUserId, None)
        if objWaiting and dblNow < objWaiting.dblUntil and secrets.compare_digest(strLine, objWaiting.strCode):
            strLine, blnSure = objWaiting.strLine, True
        else:
            blnSure = False
        strId, dicWith = actions.split(strLine)
        if strId in ("help", "commands"):
            self._later(objPlayer, lambda: self._help(objPerson))
            return
        objAction = actions.BY_ID.get(strId)
        if objAction is None or not objPerson.may(objAction.strRight):
            return
        if not blnSure and objAction.strRight in SERIOUS and self._asks_twice():
            strCode = f"{secrets.randbelow(9000) + 1000}"
            self._dicWaiting[objPlayer.strUserId] = Waiting(strCode, strLine, dblNow + CODE_LASTS)
            strMark = self.objEngine.settings.objChat.strMark
            self._later(objPlayer, lambda: f"Type {strMark}{strCode} within a minute to go on with {objAction.strId}.")
            return

        def work() -> str:
            """Does it, and waits for the end of a longer job."""
            varResult = actions.perform(self.objEngine, objPerson, strId, dicWith)
            self.objEngine.announce_event(Kind.CHAT, f"{objPlayer.strName} typed {strId} in the game", strLine[:200])
            if not isinstance(varResult, Task) or objAction.strRight != "save":
                return actions.answer(objAction, varResult)
            varResult.objFinished.wait(WAIT_FOR_JOB)
            return varResult.strProblem or "Done."

        self._later(objPlayer, work)

    def _help(self, objPerson: Person) -> str:
        """The commands somebody may use, short enough for the chat."""
        strMark = self.objEngine.settings.objChat.strMark
        return ", ".join(f"{strMark}{objAction.strId}" for objAction in actions.ACTIONS if objPerson.may(objAction.strRight))

    def _asks_twice(self) -> bool:
        """Says if a code can and should be asked for."""
        return self.objEngine.settings.objChat.blnCheckTwice and self._line() is not None

    def _line(self) -> GuardClient | None:
        """The way to write to one player alone. Only PalDefender has one."""
        objGuard = self.objEngine.guard_on_duty()
        return objGuard.client() if objGuard is not None and objGuard.line_open() else None

    def _later(self, objPlayer: Player, fncWork) -> None:
        """Does something on a thread of its own and tells the player how it went."""

        def run() -> None:
            """The work with its answer."""
            try:
                strAnswer = fncWork()
            except (*actions.TROUBLE, ValueError) as excError:
                strAnswer = str(excError)
            try:
                self._tell(objPlayer, strAnswer)
            except PROBLEMS as excError:
                logApp.info("Could not answer %s: %s", objPlayer.strUserId, excError)

        self.objEngine.background(run, "chat command")

    def _tell(self, objPlayer: Player, strText: str) -> None:
        """Answers the player alone when that is possible, otherwise everybody sees it."""
        objLine = self._line()
        if objLine is None:
            self.objEngine.say(" / ".join(strText.splitlines())[: actions.MESSAGE_LIMIT])
            return
        for strLine in strText.splitlines()[:8]:
            objLine.whisper(objPlayer.strUserId, strLine[: actions.MESSAGE_LIMIT])


def create(objEngine: Engine) -> ChatCommands:
    """Makes this feature for the engine."""
    if objEngine.objSnapshot.running and objEngine.settings.objServer.objLaunch.blnJsonLog and not objEngine.guard_on_duty():
        objEngine.announce_event(
            Kind.NOTE,
            "Chat commands cannot read the JSON log",
            "Turn off the JSON log under Server setup, or install PalDefender.",
            Level.WARNING,
        )
    return ChatCommands(objEngine)
