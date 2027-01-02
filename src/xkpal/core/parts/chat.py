"""Lets players type commands in the game's chat, without any mod: in Palworld, and on the servers of other games.

Palworld proves who wrote something. Of the other games only some write the account beside the name, and only there
somebody can do more than ask (``games.profiles.proven``). A name alone proves nothing.
"""

from __future__ import annotations

import logging
import secrets
import time
from dataclasses import dataclass
from types import SimpleNamespace
from typing import TYPE_CHECKING

from .. import access, actions, chat
from ..access import Person
from ..engine import PROBLEMS, Engine
from ..events import Kind, Level
from ..features import BaseRuntime
from ..games import votes
from ..games.talking import TalkError
from ..rest import Player
from ..tasks import Task

if TYPE_CHECKING:
    from ..games.server import GameServer

logApp = logging.getLogger(__name__)

# How long one player waits between two commands, and how long a code counts.
PAUSE = 4.0
CODE_LASTS = 60.0
WAIT_FOR_JOB = 900.0
# A code is asked for before anything that players would notice.
SERIOUS = frozenset({"power", "update", "ban", "settings", "command", "kick"})
# On the servers of other games: what everybody may ask, and what whoever may look after them can do.
LOOKS = ("status", "players", "next", "top")
DOES = ("restart", "stop", "update", "backup", "say", "kick", "ban", "unban")


@dataclass(slots=True)
class Waiting:
    """A command that waits until the player repeats its code."""

    strCode: str
    strLine: str
    dblUntil: float


class PalworldPlace:
    """Palworld, for the votes that the servers of every game have."""

    def __init__(self, objEngine: Engine) -> None:
        """There is no next map here."""
        self.objEngine = objEngine
        self.objGame = SimpleNamespace(actions=(), text=lambda _strKey: "kick")

    @property
    def objOwn(self) -> SimpleNamespace:
        """What the host allows. Nobody who has a role here is voted out."""
        objChat = self.objEngine.settings.objChat
        lstTeam = [objOne.strName for objOne in self._players if objChat.dicPeople.get(objOne.strUserId)]
        return SimpleNamespace(
            strVotes=votes.ABOUT_KICK if objChat.blnVotes else "",
            intVotePart=objChat.intVotePart,
            lstTrusted=lstTeam,
            strName="Palworld",
        )

    @property
    def _players(self) -> tuple[Player, ...]:
        """Who plays."""
        return tuple(self.objEngine.objSnapshot.tupPlayers or ())

    @property
    def names(self) -> list[str]:
        """Their names."""
        return [objOne.strName for objOne in self._players]

    def act(self, _strWhat: str, strName: str) -> None:
        """Kicks somebody."""
        lstFits = [objOne for objOne in self._players if objOne.strName == strName]
        try:
            if len(lstFits) == 1:
                self.objEngine.kick(lstFits[0], "The others voted for that.", blnOurs=True)
        except PROBLEMS as excError:
            raise TalkError(str(excError)) from excError

    def say_as(self, _strId: str, _strName: str, strUsual: str, _dicMore: dict[str, object]) -> None:
        """Says it in the game."""
        self.say_quietly(self.objEngine.told(strUsual))

    def say_quietly(self, strText: str) -> None:
        """Says something, and lets it be when that does not work."""
        try:
            self.objEngine.say(strText)
        except PROBLEMS as excError:
            logApp.info("The game did not say it: %s", excError)

    def announce(self, strKind: str, strTitle: str, strDetail: str = "", strLevel: str = Level.INFO) -> None:
        """Tells the owner."""
        self.objEngine.announce_event(strKind, strTitle, strDetail, strLevel)


class ChatCommands(BaseRuntime):
    """Reads the chat and does what allowed players ask for."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without having read anything."""
        super().__init__(objEngine)
        self._objEar = chat.Ear(objEngine)
        self._dicLast: dict[str, float] = {}
        self._dicWaiting: dict[str, Waiting] = {}
        self._objVotes = votes.Votes(PalworldPlace(objEngine))

    def start(self) -> None:
        """Asks for the player list, because a name alone proves nothing."""
        self.objEngine.watch_players("chat", True)

    def stop(self) -> None:
        """The player list is no longer needed for this."""
        self.objEngine.watch_players("chat", False)

    def tick(self, dblNow: float) -> None:
        """Reads what is new."""
        strMark = self.objEngine.settings.objChat.strMark or "!"
        for objSaid in self._objEar.heard():
            if self._objVotes.heard(objSaid.objPlayer.strName, objSaid.strText):
                continue
            if objSaid.strText.startswith(strMark):
                self._heard(objSaid.objPlayer, objSaid.strText.removeprefix(strMark).strip(), dblNow)
        self._objVotes.look(dblNow)

    def person(self, objPlayer: Player) -> Person:
        """Who this player is, and what they may do here."""
        objOptions = self.objEngine.settings.objChat
        setRights = access.rights(
            objOptions.dicPeople.get(objPlayer.strUserId, ""), self.objEngine.settings.objAccess.lstRoles
        )
        if objOptions.blnAnyoneCanView:
            setRights |= {"view"}
        return Person(f"{objPlayer.strName}, in the game", setRights)

    def orders(self, objPlayer: Player, strLine: str, objServer: GameServer | None = None) -> bool:
        """Does what somebody said to the assistant, as if they had typed the command. Says if they may."""
        strId, _, _strRest = strLine.partition(" ")
        objPerson = self.person(objPlayer)
        if objServer is not None:
            if not objPerson.may("games"):
                return False
            strMark = self.objEngine.settings.objChat.strMark or "!"
            self.heard_in(objServer, objPlayer.strName, f"{strMark}{strLine}", objPlayer.strUserId)
            return True
        objAction = actions.BY_ID.get(strId)
        if objAction is None or not objPerson.may(objAction.strRight):
            return False
        self._heard(objPlayer, strLine, time.time())
        return True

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

    # Other games

    def heard_in(self, objServer: GameServer, strName: str, strText: str, strAccount: str) -> None:
        """A command on the server of another game. Everybody there reads the answer."""
        strMark = self.objEngine.settings.objChat.strMark or "!"
        if not strText.startswith(strMark):
            return
        strWord, _, strRest = strText.removeprefix(strMark).strip().partition(" ")
        strId, objPerson = strWord.casefold(), self.person(Player(strName, strAccount))
        blnDoes = strId in DOES and objPerson.may("games")
        if not blnDoes and not (strId in (*LOOKS, "help", "commands") and objPerson.may("view")):
            return
        # A name can be anybody's, so whoever only asks waits for everybody who asked before.
        strWho, dblNow = f"{objServer.objOwn.strId} {strAccount if blnDoes else ''}", time.time()
        if dblNow - self._dicLast.get(strWho, 0) < PAUSE:
            return
        self._dicLast[strWho] = dblNow

        def run() -> None:
            """The work with its answer."""
            try:
                if blnDoes:
                    strAnswer = self._do_in(objServer, strId, strRest.strip())
                    self.objEngine.announce_event(Kind.CHAT, f"{strName} typed {strId} in the game", strText[:200])
                else:
                    strAnswer = self._look_in(objServer, strId, objPerson)
            except (actions.ActionError, TalkError) as excError:
                strAnswer = str(excError)
            for strLine in strAnswer.splitlines():
                objServer.say_quietly(self.objEngine.told(strLine))

        self.objEngine.background(run, "chat command")

    @staticmethod
    def _do_in(objServer: GameServer, strId: str, strRest: str) -> str:
        """Does something with one of them."""
        if strId in actions.GAME_DO:
            return actions.do_with(objServer, strId)
        if not strRest:
            return "Add the words." if strId == "say" else "Add the name of a player."
        if strId == "say":
            objServer.say(strRest)
            return ""
        objServer.act(strId, strRest)
        return "Done."

    def _look_in(self, objServer: GameServer, strId: str, objPerson: Person) -> str:
        """What everybody may know about one of them, in one line."""
        objOwn = objServer.objOwn
        match strId:
            case "status":
                return f"{objServer.players} of {objServer.most} players"
            case "players":
                return ", ".join(objServer.names[:20]) or "Nobody is playing right now."
            case "next":
                return f"Restarts every day at {objOwn.strRestartAt}" if objOwn.strRestartAt else "No restart is planned."
            case "top":
                lstBest = [objOne for objOne in objServer.objLadder.best(5) if objOne.intRank] if objOwn.blnLadder else []
                return ", ".join(f"{objOne.strName} ({objOne.rank})" for objOne in lstBest) or "Nobody has a rank yet."
        strMark = self.objEngine.settings.objChat.strMark
        tupMore = ("rank",) if objOwn.blnLadder else ()
        return ", ".join(f"{strMark}{strOne}" for strOne in (*LOOKS, *tupMore, *(DOES if objPerson.may("games") else ())))

    def _help(self, objPerson: Person) -> str:
        """The commands somebody may use, short enough for the chat."""
        strMark = self.objEngine.settings.objChat.strMark
        return ", ".join(f"{strMark}{objAction.strId}" for objAction in actions.ACTIONS if objPerson.may(objAction.strRight))

    def _asks_twice(self) -> bool:
        """Says if a code can and should be asked for."""
        return self.objEngine.settings.objChat.blnCheckTwice and self.objEngine.private_line() is not None

    def _later(self, objPlayer: Player, fncWork) -> None:
        """Does something on a thread of its own and tells the player how it went."""

        def run() -> None:
            """The work with its answer."""
            try:
                strAnswer = fncWork()
            except (*actions.TROUBLE, ValueError) as excError:
                strAnswer = str(excError)
            try:
                self.objEngine.tell(objPlayer, self.objEngine.told(strAnswer))
            except PROBLEMS as excError:
                logApp.info("Could not answer %s: %s", objPlayer.strUserId, excError)

        self.objEngine.background(run, "chat command")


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
