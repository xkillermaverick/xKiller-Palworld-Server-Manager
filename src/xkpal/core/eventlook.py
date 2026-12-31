"""How the event log looks as text. A design is a template without any code in it, so the website can offer newer ones.

A line of a design holds words and gaps in braces:
  {what}      what the caller fills in; {who:14} the same, filled up to 14 signs
  {=Events}   a word of this app in the language of the user
  {gap}       spaces until the line is full; {gap:=} the same with another sign. Several share the room, so two are the middle
A line in which nothing could be filled in is left out. The same rules hold in xKiller Command, so one file serves both.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any, NamedTuple

from .files import read_json, write_json
from .language import shown
from .paths import asset

logApp = logging.getLogger(__name__)

_HOLE = re.compile(r"\{(=?)([A-Za-z ]+)(?::([^{}]+))?\}")
# Without these a line would hide something.
_NEEDED = {"day": ("{date}",), "event": ("{time", "{mark}", "{who", "{what}"), "more": ("{what}",), "foot": ("{seal}",)}
_MARKS = ("self", "person", "warning", "problem")
_LINES = ("head", "day", "foot")
_LARGEST = 1024 * 1024


class Row(NamedTuple):
    """One event, the way it is kept."""

    dblAt: float
    strWho: str
    strWhat: str
    strMore: str
    strLevel: str

    @property
    def when(self) -> datetime:
        """The time on the clock of this computer."""
        return datetime.fromtimestamp(self.dblAt)

    @property
    def day(self) -> str:
        """Its day, such as 2026-12-30."""
        return self.when.date().isoformat()


def plain(strText: str) -> str:
    """A text in one line. A line break or an invisible sign in somebody's name must not make up a line of its own."""
    return " ".join("".join(" " if unicodedata.category(strOne)[0] == "C" else strOne for strOne in strText).split())


def wide(strText: str) -> int:
    """How much room a text takes. Japanese, Chinese and Korean signs are twice as wide as the others."""
    return sum(2 if unicodedata.east_asian_width(strOne) in "WF" else 1 for strOne in strText)


def _cut(strText: str, intMost: int) -> str:
    """The beginning of a text that fits."""
    while wide(strText) > max(0, intMost):
        strText = strText[:-1]
    return strText


def _wrap(strText: str, intMost: int) -> Iterator[str]:
    """A text in pieces that fit. A long word without a gap, and Japanese, are cut."""
    strNow = ""
    for strWord in strText.split():
        if strNow and wide(strNow) + 1 + wide(strWord) > intMost:
            yield strNow
            strNow = ""
        strNow += f" {strWord}" if strNow else strWord
        while wide(strNow) > intMost:
            strPiece = _cut(strNow, intMost)
            yield strPiece
            strNow = strNow[len(strPiece) :]
    if strNow:
        yield strNow


def good(varIs: Any) -> bool:
    """Says if a design is complete and harmless: only short lines of visible signs, and nothing left out."""
    if not isinstance(varIs, dict) or not isinstance(varIs.get("wide"), int) or not 60 <= varIs["wide"] <= 200:
        return False
    dicMarks, varQuiet, strBars = varIs.get("marks"), varIs.get("quiet"), varIs.get("bars")
    lstText = [varIs.get(strName) for strName in ("id", "name", "event", "more", "pause")]
    lstMarks = [dicMarks.get(strName) for strName in _MARKS] if isinstance(dicMarks, dict) else [None]
    lstLines = [varIs.get(strName) for strName in _LINES]
    if not all(isinstance(varOne, list) and len(varOne) <= 20 for varOne in lstLines) or not isinstance(varQuiet, int):
        return False
    lstText += [strLine for lstOne in lstLines for strLine in lstOne]
    if not all(isinstance(strOne, str) and len(strOne) <= 250 and strOne.isprintable() for strOne in lstText):
        return False
    if not all(isinstance(strOne, str) and len(strOne) == 1 and strOne.isprintable() for strOne in lstMarks):
        return False
    return (
        isinstance(strBars, str)
        and len(strBars) == 5
        and strBars.isprintable()
        and re.fullmatch(r"[a-z]{1,20}", varIs["id"]) is not None
        and all(strOne in "".join(varIs[strName]) for strName, tupAll in _NEEDED.items() for strOne in tupAll)
    )


def read(varIs: Any) -> list[dict[str, Any]]:
    """The designs in a file or in the answer of the website. What is not right is left out."""
    lstAll = varIs.get("designs") if isinstance(varIs, dict) and varIs.get("v") == 1 else None
    return [dicOne for dicOne in lstAll[:20] if good(dicOne)] if isinstance(lstAll, list) else []


@cache
def built_in() -> tuple[dict[str, Any], ...]:
    """The designs that came with the app."""
    return tuple(read(read_json(asset("log.json"))))


def origin(dicDesign: dict[str, Any], lstOwn: list[dict[str, Any]]) -> str:
    """Where a design is from, in a word for the list. One the website only repeats is still a built-in one."""
    return "Yours" if dicDesign in lstOwn else "Built in" if dicDesign in built_in() else "DLC"


def own(pthFile: Path) -> list[dict[str, Any]]:
    """The designs that the user brought."""
    try:
        return read(read_json(pthFile))
    except (OSError, ValueError):
        return []


def bring(pthFrom: Path, pthFile: Path) -> list[dict[str, Any]]:
    """Adds the designs of a file to the ones of the user. One with a name that is there already takes its place."""
    try:
        lstNew = read(read_json(pthFrom)) if pthFrom.stat().st_size < _LARGEST else []
    except (OSError, ValueError):
        lstNew = []
    if not lstNew:
        raise ValueError("There is no design for the log in this file.")
    dicAll = {dicOne["id"]: dicOne for dicOne in (*own(pthFile), *lstNew)}
    write_json(pthFile, {"v": 1, "designs": list(dicAll.values())})
    return lstNew


def line(strPattern: str, dicIs: Mapping[str, str], intWide: int) -> str:
    """One line of a design with everything filled in. Empty when there was nothing to fill in."""
    lstEnds, lstGaps, blnAsked, blnFound = [""], [], False, False
    intAt = 0
    for objHole in _HOLE.finditer(strPattern):
        lstEnds[-1] += strPattern[intAt : objHole.start()]
        intAt = objHole.end()
        blnWord, strName, strMore = objHole[1] == "=", objHole[2], objHole[3] or ""
        if strName == "gap" and not blnWord:
            lstGaps.append(strMore[:1] or " ")
            lstEnds.append("")
            continue
        strIs = shown(strName) if blnWord else dicIs.get(strName, "")
        blnAsked, blnFound = blnAsked or not blnWord, blnFound or bool(strIs and not blnWord)
        if strMore.isdecimal():
            strIs = _cut(strIs, int(strMore) - 1)
            strIs += " " * (int(strMore) - wide(strIs))
        lstEnds[-1] += strIs
    lstEnds[-1] += strPattern[intAt:]
    if blnAsked and not blnFound:
        return ""
    if not lstGaps:
        return lstEnds[0]
    # What does not fit is cut off at the last words before the end of the line.
    intAt = max((intOne for intOne, strOne in enumerate(lstEnds[:-1]) if strOne), default=0)
    lstEnds[intAt] = _cut(lstEnds[intAt], intWide - sum(wide(strOne) for strOne in lstEnds) + wide(lstEnds[intAt]))
    intFree, strAll = max(0, intWide - sum(wide(strOne) for strOne in lstEnds)), lstEnds[0]
    for intLeft, strGap, strEnd in zip(range(len(lstGaps), 0, -1), lstGaps, lstEnds[1:], strict=True):
        strAll += strGap * (intFree // intLeft) + strEnd
        intFree -= intFree // intLeft
    return strAll


class Look:
    """Draws rows with one design."""

    def __init__(self, dicDesign: Mapping[str, Any], dicFacts: Mapping[str, str]) -> None:
        """The facts are the name of the program and where it runs."""
        self._dicDesign, self._dicFacts = dicDesign, {strName: plain(strIs) for strName, strIs in dicFacts.items()}

    def _all(self, strPart: str, dicIs: Mapping[str, str]) -> str:
        """The lines of one part."""
        lstLines = ((strOne, line(strOne, dicIs, self._dicDesign["wide"])) for strOne in self._dicDesign[strPart])
        return "".join(f"{strIs.rstrip()}\n" for strOne, strIs in lstLines if strIs or not strOne)

    def head(self, objFirst: Row) -> str:
        """The top of the file of a month. A long name of the server or of the computer is cut where a line has no gap to give."""
        dicIs = {**self._dicFacts, "month": shown(objFirst.when.strftime("%B %Y"))}
        for strOne in self._dicDesign["head"]:
            intOver = wide(line(strOne, dicIs, 0)) - self._dicDesign["wide"]
            if "{where}" in strOne and "{gap" not in strOne and intOver > 0:
                dicIs["where"] = _cut(dicIs["where"], wide(dicIs["where"]) - intOver)
        return self._all("head", dicIs)

    def day(self, objFirst: Row) -> str:
        """The beginning of a day."""
        dtmDay = objFirst.when
        return self._all("day", {"day": shown(f"{dtmDay.strftime('%A, %b')} {dtmDay.day}"), "date": objFirst.day})

    def event(self, objRow: Row, objBefore: Row | None) -> str:
        """One event. Before it the time in which nothing happened, if the design shows that."""
        intQuiet = int(objRow.dblAt - objBefore.dblAt) // 60 if objBefore else 0
        strAll, dicDesign = "", self._dicDesign
        if dicDesign["pause"] and intQuiet >= dicDesign["quiet"] > 0:
            strPause = f"{intQuiet // 60} h {intQuiet % 60:02} min"
            strAll = f"{line(dicDesign['pause'], {'pause': strPause}, dicDesign['wide']).rstrip()}\n"
        strSign = {"error": "problem", "warning": "warning"}.get(objRow.strLevel, "person" if objRow.strWho else "self")
        dicIs = {"time": objRow.when.strftime("%H:%M:%S"), "mark": dicDesign["marks"][strSign], "who": self._who(objRow)}
        # The room for the words is what the rest of the line leaves.
        intRest = max(
            wide(line(dicDesign[strPart].replace("{gap}", ""), {**dicIs, "what": "."}, 0)) for strPart in ("event", "more")
        )
        lstWords = [
            strPiece
            for strText in (objRow.strWhat, objRow.strMore)
            if strText
            for strPiece in _wrap(plain(shown(strText)), max(20, dicDesign["wide"] - intRest + 1))
        ] or [""]
        for strPart, strPiece in zip(("event", *["more"] * len(lstWords)), lstWords, strict=False):
            strAll += f"{line(dicDesign[strPart], {**dicIs, 'what': strPiece}, dicDesign['wide']).rstrip()}\n"
        return strAll

    @staticmethod
    def _who(objRow: Row) -> str:
        """Whoever asked for it."""
        return plain(shown(objRow.strWho or "The app"))

    def foot(self, lstDay: list[Row], strSeal: str) -> str:
        """The end of a day: how much happened, who it was, at which hours, and the seal."""
        dicHours = Counter(objRow.when.hour for objRow in lstDay)
        intMost, strBars = max(dicHours.values(), default=1), self._dicDesign["bars"]
        dicWho = Counter(self._who(objRow) for objRow in lstDay)
        return self._all(
            "foot",
            {
                "events": str(len(lstDay)),
                "problems": str(sum(objRow.strLevel == "error" for objRow in lstDay)),
                "people": ", ".join(f"{strWho} {intMany}" for strWho, intMany in dicWho.most_common(6)),
                "hours": "".join(strBars[-(-dicHours[intHour] * 4 // intMost)] * 2 for intHour in range(24)),
                "seal": strSeal,
            },
        )

    def whole(self, lstRows: Iterable[tuple[Row, str]], *, blnEnded: bool) -> str:
        """A whole month, or whatever somebody picked. With each row comes its seal; the last day gets one only when it is over."""
        strAll, lstDay, strSeal = "", [], ""
        for objRow, strNext in lstRows:
            strAll = strAll or self.head(objRow)
            if not lstDay or lstDay[-1].day != objRow.day:
                strAll += (self.foot(lstDay, strSeal) if lstDay else "") + self.day(objRow)
                lstDay = []
            strAll += self.event(objRow, lstDay[-1] if lstDay else None)
            lstDay.append(objRow)
            strSeal = strNext
        return strAll + (self.foot(lstDay, strSeal) if lstDay and blnEnded else "")
