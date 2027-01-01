"""One rank for each player on all servers of the same game, like a matchmaking rating that follows them.

The servers of this app share it here. With an xKiller account the website adds up what each computer tells it, so the
same rank counts on the other computers too, and on all servers of a clan that are linked there. Only changes are sent,
in numbered parcels: one that did not arrive goes again, and the website takes each number once.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..files import from_row, read_json, to_row, write_json
from . import rating

# Names for games whose servers are the same to a player.
_SAME = {"halo-pc": "halo-1", "halo-ce": "halo-1", "halo-opence": "halo-1", "halo-2-lan": "halo-2"}
_MOST = 5000
# The most names in one parcel.
_PARCEL = 200


def group(strGame: str) -> str:
    """The name under which the servers of a game share their ranks."""
    return _SAME.get(strGame, strGame)


@dataclass(slots=True)
class Rated:
    """Somebody with a rank."""

    strName: str = ""
    intXp: int = 0
    intRank: int = 0
    dblLast: float = 0.0
    # The rounds that counted for it.
    intRounds: int = 0


class Ranks:
    """The ranks of everybody in one game."""

    def __init__(self, pthFile: Path) -> None:
        """Takes them over from ``pthFile``, which also keeps them."""
        self._pthFile, self._lckAll = pthFile, threading.RLock()
        varSaved = read_json(pthFile)
        dicSaved = varSaved if isinstance(varSaved, dict) else {}
        self._dicAll: dict[str, Rated] = {}
        varRows = dicSaved.get("players")
        for varRow in varRows if isinstance(varRows, list) else ():
            try:
                objOne = from_row(Rated, varRow)
                objOne.intXp, objOne.intRank = max(int(objOne.intXp), 0), min(max(int(objOne.intRank), 1), rating.TOP)
                objOne.intRounds = max(int(objOne.intRounds), 0)
                self._dicAll[objOne.strName.casefold()] = objOne
            except (AttributeError, TypeError, ValueError):
                continue
        # Which ranks of the website these are, what it does not know yet, and the parcel that is on its way.
        self._strMark = str(dicSaved.get("mark") or "")
        self._intParcel = _whole(dicSaved.get("parcel"))
        self._dicNew = _changes(dicSaved.get("new"))
        self._dicSent = _changes(dicSaved.get("sent"))
        self._blnAnew = dicSaved.get("anew") is True

    def of(self, strName: str) -> Rated | None:
        """What is known about somebody."""
        return self._dicAll.get(strName.casefold())

    def play(self, strName: str, intChange: int, intXp: int) -> Rated:
        """Adds what a round changed. ``intXp`` is what somebody had who is not known here yet."""
        with self._lckAll:
            strKey = strName.casefold()
            objHis = self._dicAll.setdefault(strKey, Rated(strName, intXp, rating.rank(intXp, 1)))
            objHis.intXp = max(objHis.intXp + intChange, 0)
            objHis.intRank = rating.rank(objHis.intXp, objHis.intRank)
            objHis.strName, objHis.dblLast = strName, time.time()
            objHis.intRounds += 1
            lstNew = self._dicNew.setdefault(strKey, [0, 0])
            lstNew[0] += intChange
            lstNew[1] += 1
            self._save()
            return objHis

    def _save(self) -> None:
        """Keeps them. When there are too many, those who did not play for the longest time go."""
        if len(self._dicAll) > _MOST:
            lstLast = sorted(self._dicAll.items(), key=lambda tupOne: -tupOne[1].dblLast)
            self._dicAll = dict(lstLast[:_MOST])
        write_json(
            self._pthFile,
            {
                "players": [to_row(objOne) for objOne in self._dicAll.values()],
                "mark": self._strMark,
                "parcel": self._intParcel,
                "new": self._dicNew,
                "sent": self._dicSent,
                "anew": self._blnAnew,
            },
        )

    def forget(self) -> None:
        """Everybody begins anew, here and in one's own ranks on the website. Those of a clan only begin anew there."""
        with self._lckAll:
            self._dicAll.clear()
            self._dicNew.clear()
            self._dicSent.clear()
            self._blnAnew = True
            self._save()

    # The website

    def parcel(self, itrHere: Iterable[str]) -> dict[str, Any]:
        """What the website is told: every change since the last time, and who plays now, whose rank it may know better."""
        with self._lckAll:
            if not self._dicSent and self._dicNew:
                self._intParcel += 1
                lstFirst = list(self._dicNew)[:_PARCEL]
                self._dicSent = {strKey: self._dicNew.pop(strKey) for strKey in lstFirst}
                self._save()
            dicHere = {strName.casefold(): strName for strName in itrHere if strName}
            return {
                "no": self._intParcel,
                "mark": self._strMark,
                "anew": self._blnAnew,
                "gains": [[*self._known(strKey, strKey), *lstNew] for strKey, lstNew in self._dicSent.items()],
                "here": [self._known(strKey, strName) for strKey, strName in list(dicHere.items())[:_PARCEL]],
            }

    def _known(self, strKey: str, strName: str) -> list[Any]:
        """A name, the experience and the rounds somebody has here, without what a later parcel will bring."""
        objHis, lstNew = self._dicAll.get(strKey), self._dicNew.get(strKey, [0, 0])
        if objHis is None:
            return [strName, 0, 0]
        return [objHis.strName, max(objHis.intXp - lstNew[0], 0), max(objHis.intRounds - lstNew[1], 0)]

    def heard(self, dicParcel: dict[str, Any], dicAnswer: dict[str, Any]) -> None:
        """Takes over what the website has after this parcel. What was played meanwhile still comes on top."""
        varXp = dicAnswer.get("xp")
        with self._lckAll:
            blnMoved = dicAnswer.get("mark") != self._strMark
            if dicAnswer.get("anew") is True and not self._blnAnew:
                # Somebody let all of them begin anew on the website.
                self._dicAll.clear()
                self._dicNew.clear()
            if dicParcel["no"] == self._intParcel:
                self._dicSent = {}
            self._blnAnew = self._blnAnew and not dicParcel["anew"]
            self._strMark = str(dicAnswer.get("mark") or "")[:80]
            dicXp = varXp if isinstance(varXp, dict) else {}
            for strName, varOne in list(dicXp.items())[: 2 * _PARCEL]:
                strKey = str(strName).casefold()
                objHis = self._dicAll.setdefault(strKey, Rated(str(strName)[:80], 0, 1, time.time()))
                (intXp, intRounds), lstNew = _two(varOne), self._dicNew.get(strKey, [0, 0])
                objHis.intXp, objHis.intRounds = max(intXp + lstNew[0], 0), max(intRounds + lstNew[1], 0)
                objHis.intRank = rating.rank(objHis.intXp, objHis.intRank)
            if dicXp or blnMoved or dicParcel["gains"] or dicParcel["anew"]:
                self._save()


def _whole(varIs: object) -> int:
    """A whole number out of a file or from the website."""
    return int(varIs) if isinstance(varIs, int | float) and not isinstance(varIs, bool) and abs(varIs) < 1e7 else 0


def _two(varIs: object) -> list[int]:
    """Experience and rounds."""
    return [_whole(varOne) for varOne in varIs] if isinstance(varIs, list) and len(varIs) == 2 else [0, 0]


def _changes(varIs: object) -> dict[str, list[int]]:
    """The changes that were not sent yet, with the number of rounds."""
    return {str(strKey): _two(varOne) for strKey, varOne in varIs.items()} if isinstance(varIs, dict) else {}
