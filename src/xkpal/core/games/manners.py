"""House rules for the servers of every game: a slow line, standing idle, uneven teams, the rank, and people to watch.

These are the rules the old server tools of Halo 2 had. Each one counts only where the game tells what it needs: the ping,
the points or the team of a player. Somebody is warned first and removed only when it goes on. The team is left alone.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from ..settings import GameServerSettings
from ..text import count
from .asking import Player
from .ladder import Standing
from .rating import TOP

TELL, WARN, KICK = "tell", "warn", "kick"
# So many looks in a row must show a slow line. Everybody has a bad moment.
_SLOW_LOOKS = 3
# Seconds between a warning and what follows, and how long somebody is not told the same again.
_PATIENCE, _QUIET = 45.0, 600.0
# Seconds after somebody came in which the rank matters. Whoever rises in the middle of a game may finish it.
_COMES = 150.0
# The rounds after which the rank of somebody new says something.
_NEW_ROUNDS = 10


@dataclass(slots=True)
class _Trail:
    """What is known about one player while there."""

    intSlow: int = 0
    intPoints: int | None = None
    dblMoved: float = 0.0
    strTeam: str = ""
    dblCame: float = 0.0
    dicSaid: dict[str, float] = field(default_factory=dict)


@dataclass(slots=True)
class Order:
    """What to do about somebody: tell it, warn or kick. The words are for the player, the title for the owner."""

    strDo: str
    strWho: str
    strTitle: str
    strWords: str = ""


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

    def look(self, lstNow: Sequence[Player], strMap: str, dblNow: float) -> None:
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
                self._dicHere[strKey] = _Trail(0, objOne.intPoints, dblNow, objOne.strTeam, dblNow)
                if strKey in setWatched:
                    self._fncDo(Order(TELL, objOne.strName, f"{objOne.strName}, whom you watch, joined {objOwn.strName}"))
                continue
            if strKey in setTeam:
                objTrail.strTeam = objOne.strTeam
                continue
            self._slow(objTrail, objOne, dblNow)
            self._rank(objTrail, objOne, dblNow)
            if blnSame and objOne.strTeam != objTrail.strTeam and objTrail.strTeam:
                self._uneven(objTrail, objOne, dicTeams, dblNow)
            objTrail.strTeam = objOne.strTeam
            if objOne.intPoints != objTrail.intPoints or not blnSame:
                blnPlayed = blnPlayed or objOne.intPoints != objTrail.intPoints
                objTrail.intPoints, objTrail.dblMoved = objOne.intPoints, dblNow
        self._dicHere = {strKey: objTrail for strKey, objTrail in self._dicHere.items() if strKey in dicNow}
        self._idle(dicNow, setTeam, blnPlayed, dblNow)
        self._dblLooked = dblNow

    def _slow(self, objTrail: _Trail, objOne: Player, dblNow: float) -> None:
        """A line that stays too slow."""
        intMost = self._objOwn.intPing
        if not intMost or objOne.intPing is None or objOne.intPing <= intMost:
            objTrail.intSlow = 0
            return
        objTrail.intSlow += 1
        if objTrail.intSlow >= _SLOW_LOOKS:
            self._act(
                objTrail,
                "ping",
                self._objOwn.strPingThen,
                objOne.strName,
                f"{objOne.strName} has a ping of {objOne.intPing} on {self._objOwn.strName}",
                f"{objOne.strName}, your ping is {objOne.intPing}. At most {intMost} is allowed here.",
                dblNow,
            )

    def _rank(self, objTrail: _Trail, objOne: Player, dblNow: float) -> None:
        """Somebody came whose rank is not among those that may play here."""
        intLow, intHigh = sorted((self._objOwn.intRankLow or 1, self._objOwn.intRankHigh or TOP))
        if (intLow, intHigh) == (1, TOP) or not self._objOwn.blnLadder or dblNow - objTrail.dblCame > _COMES:
            return
        objHis = self._fncStanding(objOne.strName)
        intRank = max(objHis.intRank, 1) if objHis else 1
        blnNew = objHis is None or objHis.intRated < _NEW_ROUNDS
        if intLow <= intRank <= intHigh or (intRank < intLow and blnNew and self._objOwn.blnNewcomers):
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
            )

    def _act(
        self, objTrail: _Trail, strRule: str, strThen: str, strWho: str, strTitle: str, strWords: str, dblNow: float
    ) -> None:
        """Tells or warns once, and removes somebody only when a warning changed nothing."""
        dblSince = dblNow - objTrail.dicSaid.get(strRule, -_QUIET)
        if strThen == KICK and _PATIENCE <= dblSince < _QUIET:
            objTrail.dicSaid.pop(strRule, None)
            self._fncDo(Order(KICK, strWho, strTitle, strWords))
        elif dblSince >= _QUIET:
            objTrail.dicSaid[strRule] = dblNow
            self._fncDo(Order(TELL if strThen == TELL else WARN, strWho, strTitle, strWords))
