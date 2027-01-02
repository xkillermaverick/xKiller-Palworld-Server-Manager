"""House rules for the servers of every game: a slow line, standing idle, uneven teams, the rank, and people to watch.

These are the rules the old server tools of Halo 2 had. Each one counts only where the game tells what it needs: the ping,
the points or the team of a player. Somebody is warned first and removed only when it goes on. The team is left alone.
"""

from __future__ import annotations

from collections import Counter, deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from statistics import median_low

from ..settings import GameServerSettings
from ..text import count
from .asking import Player
from .houserules import BAN, KICK, TELL, WARN
from .ladder import Standing
from .rating import TOP

# Seconds in which somebody is not told the same again.
_QUIET = 600.0
# Seconds after somebody came in which the rank matters. Whoever rises in the middle of a game may finish it.
_COMES = 90.0


@dataclass(slots=True)
class _Trail:
    """What is known about one player while there."""

    # When, and which ping.
    lstSlow: deque[tuple[float, int]] = field(default_factory=deque)
    intPoints: int | None = None
    dblMoved: float = 0.0
    strTeam: str = ""
    dblCame: float = 0.0
    dicSaid: dict[str, float] = field(default_factory=dict)


@dataclass(slots=True)
class Order:
    """What to do about somebody: tell it, warn or kick. The words are for the player, the title for the owner.

    Without a title the owner does not hear of it. ``strRule`` is the sentence in ``houserules`` that the host may have
    written anew, and ``dicMore`` what only that one knows.
    """

    strDo: str
    strWho: str
    strTitle: str
    strWords: str = ""
    strRule: str = ""
    dicMore: dict[str, object] = field(default_factory=dict)


class Manners:
    """Watches over the rules of one server."""

    def __init__(
        self,
        objOwn: GameServerSettings,
        fncDo: Callable[[Order], None],
        fncStanding: Callable[[str], Standing | None] = lambda _strName: None,
    ) -> None:
        """``fncDo`` carries out what is decided, and ``fncStanding`` knows the rank of somebody."""
        self._objOwn, self._fncDo, self._fncStanding = objOwn, fncDo, fncStanding
        self._dicHere: dict[str, _Trail] = {}
        self._strMap = ""
        self._dblLooked = 0.0

    def look(self, lstNow: Sequence[Player], strMap: str, dblNow: float, *, blnFull: bool = False) -> None:
        """Compares everybody with the last look."""
        objOwn = self._objOwn
        setTeam = {strOne.casefold() for strOne in objOwn.lstTrusted}
        setWatched = {strOne.casefold() for strOne in objOwn.lstWatched}
        strMap = strMap or self._strMap
        blnSame, self._strMap = strMap == self._strMap, strMap
        dicNow = {objOne.strName.casefold(): objOne for objOne in lstNow if objOne.strName}
        dicTeams = Counter(objOne.strTeam for objOne in lstNow if objOne.strTeam)
        blnPlayed = False
        for strKey, objOne in dicNow.items():
            objTrail = self._dicHere.get(strKey)
            if objTrail is None:
                self._dicHere[strKey] = _Trail(deque(), objOne.intPoints, dblNow, objOne.strTeam, dblNow)
                if objOwn.dicSayings.get("welcome"):
                    self._fncDo(Order(WARN, objOne.strName, "", "", "welcome"))
                if strKey in setWatched:
                    self._fncDo(Order(TELL, objOne.strName, f"{objOne.strName}, whom you watch, joined {objOwn.strName}"))
                continue
            if strKey in setTeam:
                objTrail.strTeam = objOne.strTeam
                continue
            self._slow(objTrail, objOne, dblNow, blnFull)
            self._rank(objTrail, objOne, dblNow)
            if blnSame and objOne.strTeam != objTrail.strTeam and objTrail.strTeam:
                self._uneven(objTrail, objOne, dicTeams, dblNow)
            objTrail.strTeam = objOne.strTeam
            if objOne.intPoints != objTrail.intPoints or not blnSame:
                blnPlayed = blnPlayed or objOne.intPoints != objTrail.intPoints
                objTrail.intPoints, objTrail.dblMoved = objOne.intPoints, dblNow
        self._let_back()
        self._dicHere = {strKey: objTrail for strKey, objTrail in self._dicHere.items() if strKey in dicNow}
        self._idle(dicNow, setTeam, blnPlayed, dblNow)
        self._dblLooked = dblNow

    def _slow(self, objTrail: _Trail, objOne: Player, dblNow: float, blnFull: bool) -> None:
        """A line that stays too slow. The middle one of the last pings counts, which a single bad moment does not change."""
        intMost, intLong, lstPings = self._objOwn.intPing, self._objOwn.intPingSeconds, objTrail.lstSlow
        if objOne.intPing is None:
            return
        lstPings.append((dblNow, objOne.intPing))
        while lstPings[0][0] < dblNow - intLong:
            lstPings.popleft()
        intPing = median_low(intOne for _dblAt, intOne in lstPings)
        blnMatters = blnFull or self._objOwn.strPingWhen != "full"
        if intMost and intPing > intMost and blnMatters and dblNow - objTrail.dblCame >= intLong:
            self._act(
                objTrail,
                "ping",
                self._objOwn.strPingThen,
                objOne.strName,
                f"{objOne.strName} has a ping of {intPing} on {self._objOwn.strName}",
                f"{objOne.strName}, your ping is {intPing}. At most {intMost} is allowed here.",
                dblNow,
                {"ping": intPing, "limit": intMost},
            )

    def _rank(self, objTrail: _Trail, objOne: Player, dblNow: float) -> None:
        """Somebody came whose rank is not among those that may play here."""
        intLow, intHigh, intRank = self._rank_of(objOne.strName)
        if self._fits(objOne.strName) or dblNow - objTrail.dblCame > _COMES + self._objOwn.intGrace:
            return
        strBack = objOne.strName.casefold()
        if strBack in [strName.casefold() for strName in self._objOwn.lstRankBanned]:
            # Banned already, so there is nothing to warn of. The trail begins anew when somebody comes again.
            if "back" not in objTrail.dicSaid:
                objTrail.dicSaid["back"] = dblNow
                strWords = f"{objOne.strName}, your rank is {intRank}. This server is for ranks {intLow} to {intHigh}."
                self._fncDo(Order(KICK, objOne.strName, "", strWords, "rank"))
            return
        self._act(
            objTrail,
            "rank",
            self._objOwn.strRankThen,
            objOne.strName,
            f"{objOne.strName} came to {self._objOwn.strName} with rank {intRank}",
            f"{objOne.strName}, your rank is {intRank}. This server is for ranks {intLow} to {intHigh}.",
            dblNow,
        )

    def _rank_of(self, strName: str) -> tuple[int, int, int]:
        """The lowest and the highest rank that may play here, and that of somebody."""
        intLow, intHigh = sorted((self._objOwn.intRankLow or 1, self._objOwn.intRankHigh or TOP))
        objHis = self._fncStanding(strName)
        return intLow, intHigh, max(objHis.intRank, 1) if objHis else 1

    def _fits(self, strName: str) -> bool:
        """May somebody play here? The rank of somebody new says nothing yet, unless the host wants it to."""
        intLow, intHigh, intRank = self._rank_of(strName)
        if (intLow, intHigh) == (1, TOP) or not self._objOwn.blnLadder or intLow <= intRank <= intHigh:
            return True
        objHis = self._fncStanding(strName)
        return intRank < intLow and (objHis.intRated if objHis else 0) < self._objOwn.intNewRounds

    def _let_back(self) -> None:
        """Ends the ban of everybody whose rank fits now, wherever it changed. Without the rule nobody is banned."""
        for strName in list(self._objOwn.lstRankBanned):
            if self._objOwn.strRankThen != BAN or self._fits(strName):
                self._objOwn.lstRankBanned.remove(strName)
                self._fncDo(Order(TELL, strName, f"{strName} may play on {self._objOwn.strName} again"))

    def _uneven(self, objTrail: _Trail, objOne: Player, dicTeams: Counter[str], dblNow: float) -> None:
        """Somebody left the smaller team for the larger one."""
        intMost = self._objOwn.intUneven
        if intMost and dicTeams[objOne.strTeam] - dicTeams[objTrail.strTeam] > intMost:
            self._act(
                objTrail,
                "team",
                self._objOwn.strUnevenThen,
                objOne.strName,
                f"{objOne.strName} made the teams uneven on {self._objOwn.strName}",
                f"{objOne.strName}, please go back. The teams are uneven now.",
                dblNow,
            )

    def _idle(self, dicNow: dict[str, Player], setTeam: set[str], blnPlayed: bool, dblNow: float) -> None:
        """No points for a long time, while others make some. When nobody makes any, nobody is idle."""
        intMost = self._objOwn.intIdle
        if not blnPlayed:
            # Time in which nothing happens counts for nobody.
            for objTrail in self._dicHere.values():
                objTrail.dblMoved = min(objTrail.dblMoved + dblNow - self._dblLooked, dblNow)
        for strKey, objOne in dicNow.items() if intMost and blnPlayed else ():
            objTrail = self._dicHere[strKey]
            if strKey in setTeam or objOne.intPoints is None or dblNow - objTrail.dblMoved <= intMost * 60:
                continue
            self._act(
                objTrail,
                "idle",
                self._objOwn.strIdleThen,
                objOne.strName,
                f"{objOne.strName} probably stands idle on {self._objOwn.strName}",
                f"{objOne.strName}, are you there? No points for {count(intMost, 'minute')}.",
                dblNow,
                {"time": count(intMost, "minute")},
            )

    def _act(
        self,
        objTrail: _Trail,
        strRule: str,
        strThen: str,
        strWho: str,
        strTitle: str,
        strWords: str,
        dblNow: float,
        dicMore: dict[str, object] | None = None,
    ) -> None:
        """Tells or warns once, and removes somebody only when a warning changed nothing."""
        intGrace, dicMore = self._objOwn.intGrace, dicMore or {}
        dblSince = dblNow - objTrail.dicSaid.get(strRule, -_QUIET)
        if strThen in (KICK, BAN) and (not intGrace or intGrace <= dblSince < _QUIET):
            objTrail.dicSaid.pop(strRule, None)
            if strThen == BAN:
                self._objOwn.lstRankBanned.append(strWho)
            self._fncDo(Order(KICK, strWho, strTitle, strWords, strRule, dicMore))
        elif dblSince >= _QUIET:
            objTrail.dicSaid[strRule] = dblNow
            self._fncDo(Order(TELL if strThen == TELL else WARN, strWho, strTitle, strWords, strRule, dicMore))
