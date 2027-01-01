"""Who plays how much and how well on one server: time, rounds, points, wins, and a level from 1 to 50.

It only adds up what the game tells about its players (``asking``). Many games tell no points, and then time alone counts.
Nobody has an account here, so somebody is known by name, and whoever takes another name begins anew.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from ..files import from_row, read_json, to_row, write_json
from ..sheet import moment, write_sheet
from .asking import Player

TOP = 50
_MOST = 2000
_SAVE_EVERY = 60.0
# Somebody who was not in one answer may be in the next one. After this long they left.
_GONE = 40.0
_LONGEST_STEP = 60.0


@dataclass(slots=True)
class Standing:
    """What somebody did on this server so far."""

    strName: str = ""
    dblFirst: float = 0.0
    dblLast: float = 0.0
    dblPlayed: float = 0.0
    intVisits: int = 0
    intRounds: int = 0
    intWins: int = 0
    intPoints: int = 0
    intBest: int = 0

    @property
    def worth(self) -> int:
        """One for each minute, ten for each round to its end, and fifteen more for winning it."""
        return int(self.dblPlayed // 60) + 10 * self.intRounds + 15 * self.intWins

    @property
    def level(self) -> int:
        """From 1 to 50. Each one takes longer than the one before."""
        return min(TOP, int((self.worth / 12) ** 0.5) + 1)


class Ladder:
    """The standings of one server."""

    def __init__(self, pthFile: Path) -> None:
        """Takes them over from ``pthFile``, which also keeps them."""
        self._pthFile = pthFile
        self._dicAll: dict[str, Standing] = {}
        varRows = read_json(pthFile)
        for varRow in varRows if isinstance(varRows, list) else ():
            try:
                objOne = from_row(Standing, varRow)
                # Somebody may have changed the file by hand.
                objOne.strName.casefold(), objOne.level, objOne.dblLast + objOne.dblFirst + objOne.intPoints
            except (AttributeError, TypeError, ValueError):
                continue
            if objOne.strName:
                self._dicAll[objOne.strName.casefold()] = objOne
        # Who plays in this round, with the points at the last look.
        self._dicRound: dict[str, Player] = {}
        self._strMap = ""
        self._dblLooked = self._dblSaved = 0.0
        self._blnNew = False

    def best(self, intMost: int = 100) -> list[Standing]:
        """The best ones first."""
        return sorted(self._dicAll.values(), key=lambda objOne: (-objOne.worth, -objOne.intPoints, objOne.strName))[:intMost]

    def look(self, lstNow: Sequence[Player], strMap: str, dblNow: float) -> list[Standing]:
        """Adds what happened since the last look. Gives those who reached another level."""
        # No map means that the game did not say it this time.
        strMap = strMap or self._strMap
        dicLevels = {strKey: objOne.level for strKey, objOne in self._dicAll.items()}
        dicNow = {objOne.strName.casefold(): objOne for objOne in lstNow if objOne.strName}
        if self._ended(dicNow, strMap):
            self.end()
        dblStep = min(dblNow - self._dblLooked, _LONGEST_STEP) if self._dblLooked else 0.0
        for strKey, objOne in dicNow.items():
            objHis = self._dicAll.setdefault(strKey, Standing(objOne.strName, dblNow))
            blnBack = dblNow - objHis.dblLast > _GONE
            objHis.intVisits += blnBack
            objHis.dblPlayed += 0.0 if blnBack else dblStep
            objHis.strName, objHis.dblLast = objOne.strName, dblNow
            objBefore = self._dicRound.get(strKey)
            if objBefore is not None and (objBefore.intPoints or 0) > (objOne.intPoints or 0) and blnBack:
                # Whoever comes back into the same round starts at nothing again.
                self._bank(objHis, objBefore)
        self._dicRound |= dicNow
        self._strMap, self._dblLooked = strMap, dblNow
        self._blnNew = self._blnNew or bool(dicNow)
        if self._blnNew and dblNow - self._dblSaved > _SAVE_EVERY:
            self._dblSaved = dblNow
            self.save()
        return [self._dicAll[strKey] for strKey in dicNow if self._dicAll[strKey].level > dicLevels.get(strKey, 1)]

    def _ended(self, dicNow: dict[str, Player], strMap: str) -> bool:
        """Says if another round began: another map, or everybody has fewer points than before.

        shortcut: a round in which nobody made three points is not noticed on the same map. It counts with the next one.
        """
        if not self._dicRound:
            return False
        if strMap != self._strMap:
            return True
        lstBoth = [
            (self._dicRound[strKey].intPoints, dicNow[strKey].intPoints) for strKey in dicNow.keys() & self._dicRound.keys()
        ]
        lstBoth = [(intWas, intIs) for intWas, intIs in lstBoth if intWas is not None and intIs is not None]
        return (
            bool(lstBoth)
            and all(intIs <= max(intWas, 0) for intWas, intIs in lstBoth)
            and sum(intWas for intWas, _intIs in lstBoth) - sum(intIs for _intWas, intIs in lstBoth) >= 3
        )

    @staticmethod
    def _bank(objHis: Standing, objThen: Player) -> None:
        """Adds the points of a round."""
        intPoints = max(objThen.intPoints or 0, 0)
        objHis.intPoints += intPoints
        objHis.intBest = max(objHis.intBest, intPoints)

    def end(self) -> None:
        """The round is over. Somebody wins it only against somebody else, and only when the game tells points."""
        lstAll = [objOne for objOne in self._dicRound.values() if objOne.intPoints is not None]
        dicTeams: dict[str, int] = {}
        for objOne in lstAll:
            dicTeams[objOne.strTeam] = dicTeams.get(objOne.strTeam, 0) + (objOne.intPoints or 0)
        blnTeams = len(dicTeams) > 1
        lstSums = sorted(dicTeams.values() if blnTeams else [objOne.intPoints or 0 for objOne in lstAll], reverse=True)
        intMost = lstSums[0] if len(lstSums) > 1 and lstSums[0] > max(lstSums[1], 0) else None
        for strKey, objOne in self._dicRound.items():
            objHis = self._dicAll.get(strKey)
            if objHis is None:
                continue
            self._bank(objHis, objOne)
            objHis.intRounds += 1
            intHis = dicTeams.get(objOne.strTeam) if blnTeams else objOne.intPoints
            objHis.intWins += intMost is not None and objOne.intPoints is not None and intHis == intMost
        self._dicRound.clear()
        self._blnNew = True

    def close(self) -> None:
        """The server ends. What was played counts, but nobody wins a round that was broken off."""
        for strKey, objOne in self._dicRound.items():
            if strKey in self._dicAll:
                self._bank(self._dicAll[strKey], objOne)
        self._dicRound.clear()
        self._dblLooked = 0.0
        self.save()

    def save(self) -> None:
        """Keeps them. When there are too many, those who were not here for the longest time go."""
        if not self._blnNew:
            return
        self._blnNew = False
        if len(self._dicAll) > _MOST:
            lstLast = sorted(self._dicAll.items(), key=lambda tupOne: -tupOne[1].dblLast)
            self._dicAll = dict(lstLast[:_MOST])
        write_json(self._pthFile, [to_row(objOne) for objOne in self._dicAll.values()])

    def forget(self) -> None:
        """Begins anew, for example for a new season."""
        self._dicAll.clear()
        self._dicRound.clear()
        self._blnNew = True
        self.save()


def write_standings(objLadder: Ladder, pthTarget: Path) -> None:
    """Writes everybody into a table for a spreadsheet."""
    write_sheet(
        pthTarget,
        ("Player", "Level", "Hours", "Visits", "Rounds", "Wins", "Points", "Best round", "First seen", "Last seen"),
        (
            (
                objOne.strName,
                objOne.level,
                round(objOne.dblPlayed / 3600, 1),
                objOne.intVisits,
                objOne.intRounds,
                objOne.intWins,
                objOne.intPoints,
                objOne.intBest,
                moment(objOne.dblFirst),
                moment(objOne.dblLast),
            )
            for objOne in objLadder.best(_MOST)
        ),
    )
