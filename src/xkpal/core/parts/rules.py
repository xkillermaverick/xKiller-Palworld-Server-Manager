"""Looks after the player rules: hears the chat, follows who is online, and does what the user chose."""

from __future__ import annotations

from collections import Counter

from .. import chat
from ..engine import PROBLEMS, Engine, Link
from ..events import Kind, Level
from ..features import BaseRuntime
from ..rest import Player
from ..rules import words
from ..rules.conduct import Conduct
from ..settings import RuleSettings
from ..whom import asked_by

ASKED_BY = "Player rules"
# The same rule is not acted on twice within this time, because the list of players comes every few seconds.
REPEAT = 60.0
WARNINGS_LAST = 3600.0
_VERBS = {"has": "have", "is": "are"}


class PlayerRules(BaseRuntime):
    """Judges names, messages and movements, and warns, kicks or bans where the user wants that."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without knowing anybody."""
        super().__init__(objEngine)
        self._objEar = chat.Ear(objEngine)
        self._objConduct = Conduct()
        # When a rule was last acted on, by player and rule.
        self._dicActed: dict[tuple[str, str], float] = {}
        # When each player was warned.
        self._dicWarned: dict[str, list[float]] = {}
        # Who already answered for something that does not change while they play.
        self._setKnown: set[tuple[str, str]] = set()
        self._varSeen: object = None

    def start(self) -> None:
        """Asks for the player list."""
        self.objEngine.watch_players("rules", True)

    def stop(self) -> None:
        """The player list is no longer needed for this."""
        self.objEngine.watch_players("rules", False)

    @property
    def _rules(self) -> RuleSettings:
        """The rules as they are now."""
        return self.objEngine.settings.objRules

    def _team(self, objPlayer: Player) -> bool:
        """Says if somebody belongs to the team and is left alone."""
        return self._rules.blnSpareTeam and bool(self.objEngine.settings.objChat.dicPeople.get(objPlayer.strUserId))

    def tick(self, dblNow: float) -> None:
        """Hears what was written, then looks at everybody who is online."""
        lstSaid = self._objEar.heard()
        objSnapshot = self.objEngine.objSnapshot
        if objSnapshot.enmLink is not Link.READY or objSnapshot.tupPlayers is None:
            return
        # The list is the same object until the server was asked again.
        if objSnapshot.tupPlayers is not self._varSeen:
            self._varSeen = objSnapshot.tupPlayers
            self._look(objSnapshot.tupPlayers, dblNow)
        for objSaid in lstSaid:
            self._hear(objSaid, dblNow)

    # Judging

    def _look(self, tupOnline: tuple[Player, ...], dblNow: float) -> None:
        """Everything that can be seen in the list of players."""
        objRules = self._rules
        self._objConduct.look(tupOnline, dblNow)
        setHere = {objPlayer.strUserId for objPlayer in tupOnline}
        self._setKnown = {tupKnown for tupKnown in self._setKnown if tupKnown[0] in setHere}
        for objPlayer in tupOnline:
            if self._team(objPlayer):
                continue
            strFound = words.in_name(objPlayer.strName, objRules.lstNames)
            if strFound:
                self._act(objPlayer, "name", objRules.strNamesThen, "has a name that is not wanted here", strFound, dblNow)
            if objRules.blnValues:
                self._values(objPlayer, dblNow)
        if objRules.intPerAddress:
            self._addresses(tupOnline, dblNow)
        self._twice(tupOnline)
        if objRules.intAwayMinutes:
            self._away(tupOnline, dblNow)

    def _values(self, objPlayer: Player, dblNow: float) -> None:
        """Levels and speeds that the game itself does not allow."""
        objRules = self._rules
        # The question is asked at every look, because it counts.
        blnFast = self._objConduct.too_fast(objPlayer, objRules.intTopSpeed)
        if objPlayer.intLevel > objRules.intTopLevel:
            strWhat = f"is level {objPlayer.intLevel}, and the game ends at {objRules.intTopLevel}"
            self._act(objPlayer, "level", objRules.strValuesThen, strWhat, "", dblNow, blnOnce=True)
        if blnFast:
            strWhat = f"moved at {self._objConduct.speed(objPlayer):.0f} metres per second for a while"
            self._act(objPlayer, "speed", objRules.strValuesThen, strWhat, "", dblNow)

    def _addresses(self, tupOnline: tuple[Player, ...], dblNow: float) -> None:
        """More players behind one address than allowed. Whoever came last answers for it."""
        dicCount: Counter[str] = Counter()
        for objPlayer in tupOnline:
            if not objPlayer.strIp:
                continue
            dicCount[objPlayer.strIp] += 1
            if dicCount[objPlayer.strIp] > self._rules.intPerAddress and not self._team(objPlayer):
                strWhat = f"is player number {dicCount[objPlayer.strIp]} from the same internet connection"
                self._act(objPlayer, "address", self._rules.strAddressThen, strWhat, "", dblNow, blnOnce=True)

    def _twice(self, tupOnline: tuple[Player, ...]) -> None:
        """One ID that is online twice was copied by somebody. It cannot be said which of the two is real."""
        for strId, intTimes in Counter(objPlayer.strUserId for objPlayer in tupOnline if objPlayer.strUserId).items():
            if intTimes > 1 and (strId, "twice") not in self._setKnown:
                self._setKnown.add((strId, "twice"))
                strNames = " and ".join(objPlayer.strName for objPlayer in tupOnline if objPlayer.strUserId == strId)
                self.objEngine.announce_event(
                    Kind.PLAYER_RULE,
                    f"{strNames} are online with the same ID",
                    f"{strId}. One of them copied it.",
                    Level.WARNING,
                )

    def _away(self, tupOnline: tuple[Player, ...], dblNow: float) -> None:
        """Gives the place of somebody who has not moved for long to others."""
        objRules, objMetrics = self._rules, self.objEngine.objSnapshot.objMetrics
        if objRules.blnAwayFull and (objMetrics is None or len(tupOnline) < max(1, objMetrics.intMaxPlayers - 1)):
            return
        for objPlayer in tupOnline:
            dblAway = self._objConduct.away(objPlayer, dblNow)
            if dblAway >= objRules.intAwayMinutes * 60 and not self._team(objPlayer):
                self._act(objPlayer, "away", "kick", f"did not move for {objRules.intAwayMinutes} minutes", "", dblNow)

    def _hear(self, objSaid: chat.Said, dblNow: float) -> None:
        """Judges one message."""
        objPlayer, objRules = objSaid.objPlayer, self._rules
        self._objConduct.said(objPlayer, objSaid.strText, dblNow)
        if self._team(objPlayer):
            return
        strFound = words.in_message(objSaid.strText, objRules.lstWords)
        if strFound:
            self._act(objPlayer, "word", objRules.strWordsThen, "wrote something that is not wanted here", strFound, dblNow)
        if objRules.intMessages:
            strHow = self._objConduct.floods(objPlayer, objRules.intMessages, objRules.intSeconds, dblNow)
            if strHow:
                self._act(objPlayer, "messages", objRules.strMessagesThen, strHow, "", dblNow)

    # Acting

    def _act(
        self,
        objPlayer: Player,
        strRule: str,
        strThen: str,
        strWhat: str,
        strFound: str,
        dblNow: float,
        *,
        blnOnce: bool = False,
    ) -> None:
        """Does what the user chose for this rule, once for as long as it is the same breach."""
        tupKey = (objPlayer.strUserId, strRule)
        # Somebody who was only reported or warned is not reported again for the same thing while they play.
        blnLasting = (blnOnce or strRule == "name") and strThen in ("tell", "warn")
        # A bad word is worth a warning each time.
        blnAgain = strRule == "word" and strThen == "warn"
        if not blnAgain and (tupKey in self._setKnown or dblNow - self._dicActed.get(tupKey, -REPEAT) < REPEAT):
            return
        self._dicActed = {tupOld: dblAt for tupOld, dblAt in self._dicActed.items() if dblNow - dblAt < REPEAT}
        self._dicActed[tupKey] = dblNow
        if blnLasting:
            self._setKnown.add(tupKey)
        if strThen == "warn" and self._warned_enough(objPlayer, dblNow):
            strThen, strWhat = "kick", f"{strWhat}, after {self._rules.intWarnings} warnings"
        self._do(objPlayer, strThen, strWhat, strFound)

    def _warned_enough(self, objPlayer: Player, dblNow: float) -> bool:
        """Counts a warning. Says if there were already as many as allowed, and then begins again."""
        lstWarned = [dblAt for dblAt in self._dicWarned.get(objPlayer.strUserId, []) if dblNow - dblAt < WARNINGS_LAST]
        blnEnough = bool(self._rules.intWarnings) and len(lstWarned) >= self._rules.intWarnings
        self._dicWarned[objPlayer.strUserId] = [] if blnEnough else [*lstWarned, dblNow]
        return blnEnough

    def _do(self, objPlayer: Player, strThen: str, strWhat: str, strFound: str) -> None:
        """Warns, kicks or bans, away from the loop because the server may answer slowly."""
        # The player is told the reason, but never which entry of the list it was.
        strReason = f"{ASKED_BY}: {objPlayer.strName} {strWhat}."

        def run() -> None:
            """Acts, and tells the owner. Kicks and bans are told by the engine. A refusal is told here too."""
            strDone, strLevel = "Nothing was done, because you only want to know.", Level.INFO
            with asked_by(ASKED_BY):
                try:
                    if strThen == "kick":
                        self.objEngine.kick(objPlayer, strReason)
                        return
                    if strThen == "ban":
                        self.objEngine.ban(objPlayer, strReason, self._rules.dblBanHours)
                        return
                    if strThen == "warn":
                        self.objEngine.tell(objPlayer, f"{objPlayer.strName}, please stop: you {_to_you(strWhat)}.")
                        strDone = "The player was warned."
                except PROBLEMS as excError:
                    strDone, strLevel = f"This could not be done: {excError}", Level.WARNING
                strEntry = f' From your list: "{strFound}".' if strFound else ""
                self.objEngine.announce_event(
                    Kind.PLAYER_RULE, f"{objPlayer.strName} {strWhat}", f"{strDone}{strEntry}", strLevel
                )

        self.objEngine.background(run, "player rule")


def _to_you(strWhat: str) -> str:
    """The same words said to the player: "has a name" becomes "have a name"."""
    strFirst, _, strRest = strWhat.partition(" ")
    return f"{_VERBS.get(strFirst, strFirst)} {strRest}"


create = PlayerRules
