"""Who plays how much and how well on one server: time, rounds, points, wins, a level and a rank, both from 1 to 50.

The level only goes up and is for everybody who stays. The rank goes up and down and says how well somebody plays
(``rating``), so only games that tell points have it. All of it comes out of what the game tells (``asking``).
Nobody has an account here, so somebody is known by name, and whoever takes another name begins anew.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..files import from_row, read_json, to_row, write_json
from ..settings import GameServerSettings
from ..sheet import moment, write_sheet
from ..text import count
from . import rating
from .asking import Player
from .profiles import NOTHING, Profile
from .ranks import Ranks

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
    # No rank before the first round in which somebody was better than somebody else.
    intRank: int = 0
    intXp: int = 0
    # The rounds that counted for the rank, which can be fewer than all.
    intRated: int = 0
    # What the game itself or their account tells, see ``games.profiles``.
    strGameRank: str = ""
    strFrom: str = ""
    intHours: int = 0
    dblKills: float = 0.0
    strOther: str = ""

    @property
    def worth(self) -> int:
        """One for each minute, ten for each round to its end, and fifteen more for winning it."""
        return int(self.dblPlayed // 60) + 10 * self.intRounds + 15 * self.intWins

    @property
    def level(self) -> int:
        """From 1 to 50. Each one takes longer than the one before."""
        return min(TOP, int((self.worth / 12) ** 0.5) + 1)

    @property
    def rank(self) -> str:
        """The rank for a list. Before the first round that counted it is a guess, or there is none."""
        return f"{'' if self.intRated else '≈ '}{self.intRank}" if self.intRank else ""

    @property
    def about(self) -> str:
        """The rank or the level in the game itself."""
        return self.strGameRank or NOTHING

    @property
    def known(self) -> list[str]:
        """All of that in a few words, each to be translated."""
        lstAll = [self.strFrom]
        lstAll.append(f"In-game rank {self.strGameRank}" if self.strGameRank.isdecimal() else self.strGameRank)
        lstAll.append(count(self.intHours, "hour") if self.intHours else "")
        lstAll.append(f"K/D {self.dblKills:g}" if self.dblKills else "")
        lstAll.append(f"Also plays {self.strOther}" if self.strOther else "")
        return [strOne for strOne in lstAll if strOne]


class Ladder:
    """The standings of one server."""

    def __init__(
        self,
        pthFile: Path,
        fncRanks: Callable[[], Ranks | None] = lambda: None,
        objOwn: GameServerSettings | None = None,
    ) -> None:
        """Takes them over from ``pthFile``, which also keeps them. ``fncRanks`` gives the ranks it shares with others,
        and ``objOwn`` says how they count.
        """
        self._objOwn = objOwn or GameServerSettings()
        self._pthFile, self._fncRanks = pthFile, fncRanks
        self._dicAll: dict[str, Standing] = {}
        varRows = read_json(pthFile)
        for varRow in varRows if isinstance(varRows, list) else ():
            try:
                objOne = from_row(Standing, varRow)
                # Somebody may have changed the file by hand.
                objOne.strName.casefold(), objOne.level, objOne.dblLast + objOne.dblFirst + objOne.intPoints
                objOne.intRank, objOne.intXp = min(max(int(objOne.intRank), 0), rating.TOP), max(int(objOne.intXp), 0)
                objOne.intRated = max(int(objOne.intRated), 0)
                objOne.strFrom = str(objOne.strFrom)[:20]
                objOne.strGameRank, objOne.intHours = str(objOne.strGameRank)[:20], max(int(objOne.intHours), 0)
                objOne.dblKills, objOne.strOther = max(float(objOne.dblKills), 0.0), str(objOne.strOther)[:240]
            except (AttributeError, TypeError, ValueError):
                continue
            if objOne.strName:
                self._dicAll[objOne.strName.casefold()] = objOne
        # Who plays in this round, with the points at the last look.
        self._dicRound: dict[str, Player] = {}
        self._dicSince: dict[str, float] = {}
        # Who got a higher rank at the last look.
        self.lstRose: list[Standing] = []
        self._strMap = ""
        self._dblLooked = self._dblSaved = 0.0
        self._blnNew = False

    def best(self, intMost: int = 100) -> list[Standing]:
        """The best ones first: by rank where there is one that was played for, and then by what they did."""

        def place(objOne: Standing) -> tuple[bool, int, int, int, int, str]:
            """Smaller is better."""
            return not objOne.intRated, -objOne.intRank, -objOne.intXp, -objOne.worth, -objOne.intPoints, objOne.strName

        for objOne in list(self._dicAll.values()):
            self._take_over(objOne)
        return sorted(self._dicAll.values(), key=place)[:intMost]

    def of(self, strName: str) -> Standing | None:
        """What somebody did here so far."""
        objHis = self._dicAll.get(strName.casefold())
        if objHis is not None:
            self._take_over(objHis)
        return objHis

    def look(self, lstNow: Sequence[Player], strMap: str, dblNow: float) -> list[Standing]:
        """Adds what happened since the last look. Gives those who reached another level."""
        # No map means that the game did not say it this time.
        strMap = strMap or self._strMap
        dicLevels = {strKey: objOne.level for strKey, objOne in self._dicAll.items()}
        dicNow = {objOne.strName.casefold(): objOne for objOne in lstNow if objOne.strName}
        self.lstRose = []
        if self._ended(dicNow, strMap):
            self.end()
        # The clock of a computer can be set back.
        dblStep = min(max(dblNow - self._dblLooked, 0.0), _LONGEST_STEP) if self._dblLooked else 0.0
        for strKey, objOne in dicNow.items():
            objHis = self._dicAll.setdefault(strKey, Standing(objOne.strName, dblNow))
            blnBack = dblNow - objHis.dblLast > _GONE
            objHis.intVisits += blnBack
            objHis.dblPlayed += 0.0 if blnBack else dblStep
            objHis.strName, objHis.dblLast = objOne.strName, dblNow
            self._take_over(objHis)
            self._dicSince.setdefault(strKey, dblNow)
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

    def know(self, strName: str, objKnown: Profile) -> None:
        """What is known elsewhere about somebody who is here. Who never played for a rank begins with one that fits it."""
        if (objHis := self._dicAll.get(strName.casefold())) is None:
            return
        tupNew = (objKnown.strShown, objKnown.strFrom, objKnown.intHours, objKnown.dblKills, objKnown.strOther)
        if any(tupNew) and tupNew != (
            objHis.strGameRank,
            objHis.strFrom,
            objHis.intHours,
            objHis.dblKills,
            objHis.strOther,
        ):
            objHis.strGameRank, objHis.strFrom, objHis.intHours, objHis.dblKills, objHis.strOther = tupNew
            self._blnNew = True
        if self._objOwn.strNewBegin and not objHis.intRank and objKnown.begin:
            objHis.intRank, objHis.intXp = objKnown.begin, rating.begins(objKnown.begin)
            self._blnNew = True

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
        self._rate(dicTeams if blnTeams else {})
        self._dicRound.clear()
        self._dicSince.clear()
        self._blnNew = True

    def _rate(self, dicTeams: dict[str, int]) -> None:
        """Gives everybody their rank after a round. In teams the points of the team count, and friends are no opponents.

        Whoever left early is compared with what they had then. Whoever was there for a moment neither won nor lost. Many
        games tell 0 points for everybody, which says nothing.
        """
        dicSure = {
            strKey: (objOne.strTeam, dicTeams[objOne.strTeam] if dicTeams else objOne.intPoints)
            for strKey, objOne in self._dicRound.items()
            if objOne.intPoints is not None
            and strKey in self._dicAll
            and self._dicAll[strKey].dblLast - self._dicSince.get(strKey, 0.0) >= self._objOwn.intRankSeconds
        }
        if len(dicSure) < self._objOwn.intRankPlayers or len({intPoints for _strTeam, intPoints in dicSure.values()}) < 2:
            return
        dicBefore = {strKey: max(self._dicAll[strKey].intRank, 1) for strKey in dicSure}
        for strKey, (strTeam, intPoints) in dicSure.items():
            lstAgainst = [
                (dicBefore[strOther], (intPoints > intOther) - (intPoints < intOther))
                for strOther, (strOtherTeam, intOther) in dicSure.items()
                if strOther != strKey and not (dicTeams and strOtherTeam == strTeam)
            ]
            objHis, intChange = (
                self._dicAll[strKey],
                rating.change(dicBefore[strKey], lstAgainst, self._objOwn.intWinWorth, self._objOwn.intLossPart),
            )
            if objRanks := self._fncRanks():
                objRanks.play(objHis.strName, intChange, objHis.intXp)
                self._take_over(objHis)
            else:
                objHis.intXp = max(objHis.intXp + intChange, 0)
                objHis.intRank = rating.rank(objHis.intXp, dicBefore[strKey])
                objHis.intRated += 1
            if objHis.intRank > dicBefore[strKey]:
                self.lstRose.append(objHis)

    def _take_over(self, objHis: Standing) -> None:
        """A rank that is shared counts here too, also one that was won on another server."""
        objRanks = self._fncRanks()
        if objRanks is not None and (objRated := objRanks.of(objHis.strName)) is not None:
            objHis.intXp, objHis.intRank, objHis.intRated = objRated.intXp, objRated.intRank, objRated.intRounds

    def close(self) -> None:
        """The server ends. What was played counts, but nobody wins a round that was broken off."""
        for strKey, objOne in self._dicRound.items():
            if strKey in self._dicAll:
                self._bank(self._dicAll[strKey], objOne)
        self._dicRound.clear()
        self._dicSince.clear()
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
        """Begins anew, for example for a new season. Ranks that are shared begin anew on all servers that share them."""
        if objRanks := self._fncRanks():
            objRanks.forget()
        self._dicAll.clear()
        self._dicRound.clear()
        self._dicSince.clear()
        self._blnNew = True
        self.save()


def write_standings(objLadder: Ladder, pthTarget: Path) -> None:
    """Writes everybody into a table for a spreadsheet."""
    write_sheet(
        pthTarget,
        (
            "Player",
            "Rank",
            "MMR",
            "In-game rank",
            "Platform",
            "Hours in the game",
            "K/D",
            "Level",
            "Hours",
            "Visits",
            "Rounds",
            "Wins",
            "Points",
            "Best round",
            "First seen",
            "Last seen",
        ),
        (
            (
                objOne.strName,
                objOne.rank,
                objOne.intXp if objOne.intRank else "",
                objOne.about,
                objOne.strFrom or NOTHING,
                objOne.intHours or NOTHING,
                objOne.dblKills or NOTHING,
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
