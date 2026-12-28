"""Messages from the website's owner to everybody, and a wish on holidays. Both end up in the notifications.

The messages are in the website's signed answer, so nobody else can send one. They are plain words and a picture, and
nothing in them can be pressed, opened or run. ``doubt.py`` reads the words, and ``webpicture.py`` checks the picture and
paints it again. The app has wishes of its own for some holidays. A message with the same name, such as
``christmas-2026``, takes the place of the app's.
"""

from __future__ import annotations

import contextlib
import logging
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import services
from . import language, webpicture
from .download import DownloadError
from .events import Kind
from .files import read_json, write_json

if TYPE_CHECKING:
    from .engine import Engine

logApp = logging.getLogger(__name__)

MOST = 20  # Messages at the same time.
_rgxName = re.compile(r"[a-z0-9][a-z0-9-]{0,59}")
_rgxDay = re.compile(r"\d{4}-\d{2}-\d{2}")
rgxPicture = re.compile(r"[0-9a-f]{64}")
_RETRY = 3600  # Seconds until a picture that did not arrive is tried again.
_TRIES = 3
_A_DAY = 3  # However many there are, nobody gets more than these on one day.


@dataclass(frozen=True, slots=True)
class Message:
    """One thing to tell. The days are those of whoever reads it, so Christmas comes when it is Christmas there."""

    strId: str
    strTitle: str
    strText: str = ""
    # The fingerprint of a picture on the website, or one of the app's own icons with its color.
    strPicture: str = ""
    strFrom: str = ""
    strUntil: str = ""

    def due(self, strToday: str) -> bool:
        """Says if it belongs on this day. Without days it counts as long as the website has it."""
        return self.strFrom <= strToday and (not self.strUntil or strToday <= self.strUntil)


# What the website sends


def _words(varText: Any, intMost: int) -> str:
    """Plain text on one line. It can be written in several languages, and English stands in for a missing one."""
    if isinstance(varText, dict):
        varText = varText.get(language.current()) or varText.get(language.ENGLISH)
    return " ".join(varText.split())[:intMost] if isinstance(varText, str) else ""


def read(varList: Any) -> list[Message]:
    """The messages in the website's answer. One that makes no sense is left out."""
    lstMessages = []
    for varOne in varList[:MOST] if isinstance(varList, list) else []:
        dicOne = varOne if isinstance(varOne, dict) else {}
        strId, strPicture, strFrom, strUntil = (
            str(dicOne.get(strName) or "") for strName in ("id", "picture", "from", "until")
        )
        strTitle = _words(dicOne.get("title"), 80)
        blnDays = all(not strDay or _rgxDay.fullmatch(strDay) for strDay in (strFrom, strUntil))
        if not _rgxName.fullmatch(strId) or not strTitle or not blnDays:
            logApp.info("A message of the website was left out: %.80r", dicOne)
            continue
        strPicture = strPicture if rgxPicture.fullmatch(strPicture) else ""
        lstMessages.append(Message(strId, strTitle, _words(dicOne.get("text"), 300), strPicture, strFrom, strUntil))
    return lstMessages


# The app's own wishes


def _easter(intYear: int) -> date:
    """Easter Sunday, by the calculation of the Gregorian calendar."""
    intGolden, intCentury, intRest = intYear % 19, intYear // 100, intYear % 100
    intMoon = (19 * intGolden + intCentury - intCentury // 4 - (8 * intCentury + 13) // 25 + 15) % 30
    intWeek = (32 + 2 * (intCentury % 4) + 2 * (intRest // 4) - intMoon - intRest % 4) % 7
    intLate = (intGolden + 11 * intMoon + 22 * intWeek) // 451
    intMonth, intDay = divmod(intMoon + intWeek - 7 * intLate + 114, 31)
    return date(intYear, intMonth, intDay + 1)


def _weekday(intYear: int, intMonth: int, intWeekday: int, intWhich: int) -> date:
    """Such as the fourth Thursday of a month. Monday is 0."""
    dtmFirst = date(intYear, intMonth, 1)
    return dtmFirst + timedelta((intWeekday - dtmFirst.weekday()) % 7 + 7 * (intWhich - 1))


@dataclass(frozen=True, slots=True)
class Holiday:
    """A day with a wish. The website can use the same name for one of its own."""

    strName: str
    strWish: str
    strPicture: str
    fncDay: Callable[[int], date]
    # For whoever opens the app a little early or late.
    intBefore: int = 0
    intAfter: int = 0
    # Only in these countries. Empty means everywhere.
    tupCountries: tuple[str, ...] = ()


HOLIDAYS = (
    Holiday("new-year", "Happy New Year", "party-popper:purple", lambda intYear: date(intYear, 1, 1), intAfter=1),
    Holiday("easter", "Happy Easter", "egg:yellow", _easter, intAfter=1),
    Holiday("halloween", "Happy Halloween", "ghost:orange", lambda intYear: date(intYear, 10, 31)),
    Holiday(
        "thanksgiving",
        "Happy Thanksgiving",
        "drumstick:orange",
        lambda intYear: _weekday(intYear, 11, 3, 4),
        tupCountries=("US",),
    ),
    Holiday(
        "thanksgiving",
        "Happy Thanksgiving",
        "drumstick:orange",
        lambda intYear: _weekday(intYear, 10, 0, 2),
        tupCountries=("CA",),
    ),
    Holiday("christmas", "Merry Christmas", "tree-pine:green", lambda intYear: date(intYear, 12, 25), 1, 1),
)


def wishes(dtmToday: date, strCountry: str) -> list[Message]:
    """What the app itself wishes on this day."""
    lstToday = []
    for objDay in HOLIDAYS:
        dtmDay = objDay.fncDay(dtmToday.year)
        if -objDay.intBefore <= (dtmToday - dtmDay).days <= objDay.intAfter and (
            not objDay.tupCountries or strCountry in objDay.tupCountries
        ):
            strId = f"{objDay.strName}-{dtmToday.year}"
            lstToday.append(Message(strId, objDay.strWish, "From xKiller Clan.", objDay.strPicture))
    return lstToday


# Telling


def picture(pthRoot: Path, strDigest: str) -> Path:
    """Where the picture of a message is kept."""
    return pthRoot / "message-pictures" / f"{strDigest}.png"


def _fetch(objEngine: Engine, strDigest: str) -> None:
    """Loads the picture of a message, unless it is here already."""
    pthPicture = picture(objEngine.objPaths.pthRoot, strDigest)
    if not webpicture.usable(pthPicture):
        pthPicture.parent.mkdir(exist_ok=True)
        webpicture.fetch(f"{services.PICTURES}/{strDigest}", strDigest, pthPicture, objEngine)


class Greetings:
    """Tells each message once, on its day."""

    def __init__(self, objEngine: Engine) -> None:
        """Reads what was told already."""
        self._objEngine = objEngine
        self._pthFile = objEngine.objPaths.pthRoot / "greetings.json"
        varStored = read_json(self._pthFile)
        # The names of the messages that were told, with the day.
        self._dicTold = (
            {str(strId): str(varDay) for strId, varDay in varStored.items()} if isinstance(varStored, dict) else {}
        )
        # What was looked at last: the day and the website's messages.
        self._varSeen: object = None
        self._dblRetry = 0.0
        self._dicTries: dict[str, int] = {}
        self._lckTelling = threading.Lock()

    def tick(self, dblNow: float) -> None:
        """Looks when a new day began, or when the website has other messages."""
        objWebsite = self._objEngine.objWebsite
        if not self._objEngine.settings.objInterface.blnGreetings or not objWebsite.blnAsked:
            return
        varNow = (datetime.fromtimestamp(dblNow).date(), tuple(objWebsite.lstMessages))
        if varNow == self._varSeen and not 0 < self._dblRetry <= dblNow:
            return
        self._varSeen, self._dblRetry = varNow, 0.0
        lstDue = self._due(*varNow)
        if lstDue:
            self._objEngine.background(lambda: self._tell(lstDue), "greetings")

    def _due(self, dtmToday: date, tupSent: tuple[Message, ...]) -> list[Message]:
        """What to tell now. The website's own messages count before the app's."""
        lstSent = [objMessage for objMessage in tupSent if objMessage.due(dtmToday.isoformat())]
        setNames = {objMessage.strId for objMessage in tupSent}
        lstOwn = [objWish for objWish in wishes(dtmToday, language.country()) if objWish.strId not in setNames]
        return [objMessage for objMessage in (*lstSent, *lstOwn) if objMessage.strId not in self._dicTold]

    def _tell(self, lstDue: list[Message]) -> None:
        """Loads the pictures and announces the messages. After some tries, one is told without its picture."""
        with self._lckTelling:
            for objMessage in lstDue:
                intToday = list(self._dicTold.values()).count(date.today().isoformat())
                if objMessage.strId not in self._dicTold and intToday < _A_DAY and not self._objEngine.objWebsite.hacked:
                    self._tell_one(objMessage)
            self._keep()

    def _tell_one(self, objMessage: Message) -> None:
        """Announces one message, or puts it off when its picture is not there yet."""
        strPicture = objMessage.strPicture
        if rgxPicture.fullmatch(strPicture):
            try:
                _fetch(self._objEngine, strPicture)
            except webpicture.Infected as excError:
                # The words came from the same hand as the picture.
                self._objEngine.objWebsite.go_dark(str(excError))
                return
            except (DownloadError, OSError) as excError:
                logApp.info("The picture of a message did not arrive: %s", excError)
                self._dicTries[objMessage.strId] = self._dicTries.get(objMessage.strId, 0) + 1
                if self._dicTries[objMessage.strId] < _TRIES:
                    self._dblRetry = time.time() + _RETRY
                    return
                strPicture = ""
        self._dicTold[objMessage.strId] = date.today().isoformat()
        self._objEngine.announce_event(Kind.GREETING, objMessage.strTitle, objMessage.strText, strPicture=strPicture)

    def _keep(self) -> None:
        """Writes down what was told, and removes what nobody needs any more."""
        strOld = (date.today() - timedelta(400)).isoformat()
        setSent = {objMessage.strId for objMessage in self._objEngine.objWebsite.lstMessages}
        self._dicTold = {strId: strDay for strId, strDay in self._dicTold.items() if strDay > strOld or strId in setSent}
        write_json(self._pthFile, self._dicTold)
        setShown = {objEvent.strPicture for objEvent in self._objEngine.objHistory.recent()}
        with contextlib.suppress(OSError):
            for pthOne in picture(self._objEngine.objPaths.pthRoot, "").parent.glob("*.png"):
                if pthOne.stem not in setShown:
                    pthOne.unlink()
