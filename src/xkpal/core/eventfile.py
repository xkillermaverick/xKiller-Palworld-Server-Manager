"""The event log to keep: for each month the plain data, and beside it a text file to read that is drawn from it.

The data has one event on each line, with a seal in front: the SHA-256 of the seal before it in this month and of the line itself. Whoever
changes, adds or removes a line afterwards breaks that. The text is only a picture of the data. It is drawn again every day
and with every new design, so writing something into it changes nothing.

Somebody could write a whole month anew, with new seals. So alerts carry the newest seal out of this computer, and such a
seal is no longer in a log that was written anew.
"""

from __future__ import annotations

import hashlib
import json
import logging
import platform
import threading
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

from .eventlook import Look, Row, plain
from .events import Event
from .files import write_atomic

logApp = logging.getLogger(__name__)

PROGRAM = "xKiller Palworld Server Manager"
_MONTHS = "[0-9][0-9][0-9][0-9]-[0-9][0-9]"
# So many signs of a seal are enough to find it again, and short enough for a message.
WITNESS = 16


def row(objEvent: Event) -> Row:
    """What is kept of an event."""
    return Row(
        round(objEvent.dblAt, 3),
        plain(objEvent.strBy),
        plain(objEvent.strTitle),
        plain(objEvent.strDetail),
        str(objEvent.strLevel),
    )


def facts(strServer: str) -> dict[str, str]:
    """What stands at the top of a file."""
    lstWhere = [strServer, platform.node(), f"{platform.system()} {platform.release()}"]
    return {"program": PROGRAM, "where": ", ".join(strOne for strOne in lstWhere if strOne.strip())}


def written(lstEvents: Iterable[Event], strServer: str, dicDesign: dict[str, Any]) -> str:
    """The same look for events that somebody picked, without seals."""
    return Look(dicDesign, facts(strServer)).whole(((row(objEvent), "") for objEvent in lstEvents), blnEnded=True)


def seal(strBefore: str, strLine: str) -> str:
    """The seal of a line, which holds everything before it as well."""
    return hashlib.sha256(f"{strBefore}{strLine}".encode()).hexdigest()


def _rows(pthData: Path) -> Iterator[tuple[Row, str, str]]:
    """Every event of a month with its seal, and the line itself."""
    try:
        strAll = pthData.read_text("utf-8", "replace")
    except FileNotFoundError:
        return
    for strOne in strAll.split("\n"):
        strSeal, _, strLine = strOne.partition(" ")
        try:
            dblAt, strWho, strWhat, strMore, strLevel = json.loads(strLine)
            yield Row(float(dblAt), str(strWho), str(strWhat), str(strMore), str(strLevel)), strSeal, strLine
        except (ValueError, TypeError):
            continue  # A damaged line. The seal of the next one tells that something is missing here.


def changed(pthFolder: Path) -> list[str]:
    """The days whose lines are no longer as the app wrote them."""
    dicWrong = {}
    for pthData in sorted(pthFolder.glob(f"{_MONTHS}.jsonl")):
        strBefore = ""
        for objRow, strSeal, strLine in _rows(pthData):
            if strSeal != seal(strBefore, strLine):
                dicWrong[objRow.day] = True
            strBefore = strSeal
    return list(dicWrong)


def witnessed(pthFolder: Path, strWitness: str) -> float | None:
    """The moment up to which a month is as it was when an alert took this seal along, or None."""
    strWanted = strWitness.strip().lower()
    if len(strWanted) < WITNESS:
        return None
    for pthData in sorted(pthFolder.glob(f"{_MONTHS}.jsonl")):
        strBefore = ""
        for objRow, strSeal, strLine in _rows(pthData):
            if strSeal != seal(strBefore, strLine):
                break
            if strSeal.startswith(strWanted):
                return objRow.dblAt
            strBefore = strSeal
    return None


class EventFile:
    """Writes every event into the files of its month."""

    def __init__(
        self,
        pthFolder: Path,
        fncServer: Callable[[], str],
        fncOn: Callable[[], bool],
        fncDesign: Callable[[], dict[str, Any]],
    ) -> None:
        """Remembers where the files are. Nothing is read or written before the first event."""
        self.pthFolder = pthFolder
        self._fncServer, self._fncOn, self._fncDesign = fncServer, fncOn, fncDesign
        self._lckGuard = threading.Lock()
        self._objLast: Row | None = None
        self._strSeal = ""

    @property
    def witness(self) -> str:
        """The start of the newest seal, for a message that leaves this computer."""
        return self._strSeal[:WITNESS] if self._fncOn() else ""

    def add(self, objEvent: Event) -> None:
        """Writes one event down."""
        if not self._fncOn():
            return
        with self._lckGuard:
            try:
                self._write(row(objEvent))
            except OSError:
                self._objLast = None
                logApp.warning("Could not write the event log", exc_info=True)

    def _write(self, objRow: Row) -> None:
        """Adds a line to the data and to the text. The text is drawn anew with the first event of each day."""
        objBefore, pthData = self._objLast, self.pthFolder / f"{objRow.day[:7]}.jsonl"
        if objBefore is None or objBefore.day[:7] != objRow.day[:7]:
            # Each month has seals of its own, so a clock that was wrong for a while breaks nothing.
            self.pthFolder.mkdir(parents=True, exist_ok=True)
            self._strSeal = ""
            for _objRow, self._strSeal, _strLine in _rows(pthData):
                pass
        strLine = json.dumps(list(objRow), ensure_ascii=False)
        strSeal = seal(self._strSeal, strLine)
        with pthData.open("a", encoding="utf-8", newline="\n") as filData:
            filData.write(f"{strSeal} {strLine}\n")
        self._objLast, self._strSeal = objRow, strSeal
        if objBefore is None or objBefore.day != objRow.day:
            if objBefore is not None and objBefore.day[:7] != objRow.day[:7]:
                self._draw(objBefore.day[:7], blnEnded=True)
            self._draw(objRow.day[:7], blnEnded=False)
            return
        with pthData.with_suffix(".log").open("a", encoding="utf-8") as filText:
            filText.write(self._look().event(objRow, objBefore))

    def _look(self) -> Look:
        """The chosen design."""
        return Look(self._fncDesign(), facts(self._fncServer()))

    def _draw(self, strMonth: str, *, blnEnded: bool) -> None:
        """Draws the text of a month from its data."""
        lstRows = [(objRow, strSeal) for objRow, strSeal, _strLine in _rows(self.pthFolder / f"{strMonth}.jsonl")]
        strText = self._look().whole(lstRows, blnEnded=blnEnded)
        write_atomic(self.pthFolder / f"{strMonth}.log", strText.encode("utf-8"))

    def draw_all(self) -> None:
        """Draws every month anew, because there is another design, language or name."""
        with self._lckGuard:
            lstMonths = [pthData.stem for pthData in sorted(self.pthFolder.glob(f"{_MONTHS}.jsonl"))]
            for strMonth in lstMonths:
                self._draw(strMonth, blnEnded=strMonth != lstMonths[-1])
