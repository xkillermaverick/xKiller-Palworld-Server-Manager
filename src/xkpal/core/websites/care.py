"""Keeps each WordPress up to date: itself, its plug-ins, its themes and its languages. Old ones get broken into.

WordPress does the work with its own functions, which check every download. The app makes a backup first, looks at the
website like a visitor afterwards, and goes back when an update broke it. That version is then left out until there is a
newer one.
"""

from __future__ import annotations

import contextlib
import json
import logging
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from ..files import read_json, write_json
from ..hosting.helper import Helper
from ..hosting.kit import KitError
from ..paths import asset
from ..settings import WebsiteSettings
from ..tasks import Task
from . import fastcgi, kinds
from .copies import Copy
from .house import House

logApp = logging.getLogger(__name__)

_SCRIPT = "wordpress-care.php"
_MARK = "<<care>>"
_LONGEST = 900  # Seconds. WordPress with many plug-ins on a slow line.
_NOTES = "care.json"
_DAY = 86400


@dataclass(frozen=True, slots=True)
class Owner:
    """Who a new WordPress belongs to, and how it is called."""

    strTitle: str
    strUser: str
    strEmail: str
    strPassword: str
    # The time zone of this computer, as Europe/Berlin. Empty leaves it at the one of Greenwich.
    strZone: str = ""


@dataclass(slots=True)
class Notes:
    """What the app remembers about looking after one WordPress."""

    dblAt: float = 0.0
    strVersion: str = ""
    # Versions that broke the website, by what they belong to.
    dicSkip: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class Result:
    """What was updated, and what was not, each with its name, its version and why."""

    lstWell: list[dict[str, Any]] = field(default_factory=list)
    lstBad: list[dict[str, Any]] = field(default_factory=list)


def words_for(lstDone: list[dict[str, Any]]) -> str:
    """What was updated, in one line."""
    return ", ".join(f"{dicOne['name']} {dicOne['version']}" for dicOne in lstDone)


def fits(objSite: WebsiteSettings) -> bool:
    """Says if this is a WordPress that is set up, and can be updated."""
    return (
        bool(objSite.strPhp and objSite.strDatabase)
        and not objSite.blnSetup
        and kinds.look(Path(objSite.strFolder)).strName == kinds.WORDPRESS.strName
    )


class Care:
    """Looks after every WordPress, one at a time."""

    def __init__(
        self,
        objHouse: House,
        fncCopy: Callable[[WebsiteSettings, Task], Copy],
        fncBack: Callable[[WebsiteSettings, Copy, Task], None],
    ) -> None:
        """``fncCopy`` makes a backup of a website, and ``fncBack`` goes back to one."""
        self._objHouse, self._fncCopy, self._fncBack = objHouse, fncCopy, fncBack
        self._lckWork = threading.Lock()
        self._dicNotes: dict[str, Notes] = {}
        # The website that is being updated now, or nothing.
        self.strNow = ""

    # What it remembers

    def notes(self, strId: str) -> Notes:
        """The notes about a website. Damaged ones count as none."""
        if strId not in self._dicNotes:
            varRaw = read_json(self._objHouse.own(strId) / _NOTES)
            dicRaw = varRaw if isinstance(varRaw, dict) else {}
            varAt, varSkip = dicRaw.get("at"), dicRaw.get("skip")
            self._dicNotes[strId] = Notes(
                float(varAt) if isinstance(varAt, int | float) else 0.0,
                str(dicRaw.get("version") or ""),
                {str(varKey): str(varOne) for varKey, varOne in varSkip.items()} if isinstance(varSkip, dict) else {},
            )
        return self._dicNotes[strId]

    def _keep(self, strId: str) -> None:
        """Writes the notes down. Without them everything is only looked at once more."""
        objNotes, pthOwn = self.notes(strId), self._objHouse.own(strId)
        with contextlib.suppress(OSError):
            pthOwn.mkdir(parents=True, exist_ok=True)
            write_json(pthOwn / _NOTES, {"at": objNotes.dblAt, "version": objNotes.strVersion, "skip": objNotes.dicSkip})

    def due(self, objSite: WebsiteSettings) -> bool:
        """Says if it is time to look for updates of a website again."""
        return (
            bool(objSite.strKeepNew)
            and not self.strNow
            and self._objHouse.works(objSite.strId)
            and time.time() >= self.notes(objSite.strId).dblAt + _DAY
            and fits(objSite)
        )

    # Inside of the website

    def _ask(self, objSite: WebsiteSettings, dicAsked: dict[str, Any]) -> dict[str, Any]:
        """Runs the script inside the website, in a PHP of its own that has more time. The visitors' PHP goes on."""
        intMemory = max(512, objSite.intMemoryMb)
        objOwn = replace(objSite, strId=f"{objSite.strId}-care", intWorkers=2, intSeconds=_LONGEST, intMemoryMb=intMemory)
        pthOwn = self._objHouse.own(objOwn.strId)
        objHelper = Helper(f"php-{objOwn.strId}", lambda _strLine: None)
        try:
            objReady = self._objHouse.prepare(objOwn)
            pthScript = pthOwn / "temp" / _SCRIPT
            shutil.copyfile(asset(_SCRIPT), pthScript)
            objHelper.start(objReady.lstCommand, pthOwn, objReady.dicMore, blnAlone=True)
            dblEnd = time.monotonic() + 15
            while not self._objHouse.php_open(objReady.objPlace):
                if not objHelper.running or time.monotonic() > dblEnd:
                    logApp.warning("The PHP for a WordPress does not start: %s", list(objHelper.objLast)[-3:])
                    raise KitError("PHP does not start.")
                time.sleep(0.05)
            dicWords = {
                # WordPress talks to itself under this address while it updates.
                "HTTP_HOST": f"localhost:{objSite.intPort}",
                "SERVER_NAME": "localhost",
                "SERVER_PORT": str(objSite.intPort),
                "DOCUMENT_ROOT": objSite.strFolder,
            }
            dicAll = {**dicAsked, "root": Path(objSite.strFolder).resolve().as_posix()}
            strSaid = fastcgi.ask(objReady.objPlace, pthScript, dicWords, json.dumps(dicAll).encode(), _LONGEST)
        except OSError as excError:
            logApp.warning("The PHP for a WordPress does not start: %s", excError)
            raise KitError("PHP does not start.") from excError
        finally:
            objHelper.stop()
            shutil.rmtree(pthOwn, ignore_errors=True)
        try:
            dicSaid = json.loads(strSaid.split(_MARK)[1])
        except (IndexError, ValueError):
            raise KitError("WordPress gave no answer that can be read.") from None
        if strProblem := dicSaid.get("problem"):
            raise KitError(str(strProblem))
        self.notes(objSite.strId).strVersion = str(dicSaid.get("version") or "")
        return dicSaid

    def install(self, objSite: WebsiteSettings, objOwner: Owner) -> None:
        """Sets a new WordPress up, with addresses that can be read and the clock of this computer."""
        dicAsked = {
            "do": "install",
            "title": objOwner.strTitle,
            "user": objOwner.strUser,
            "email": objOwner.strEmail,
            "password": objOwner.strPassword,
            "zone": objOwner.strZone,
        }
        self._ask(objSite, dicAsked)

    # Updating

    def keep_new(self, objSite: WebsiteSettings, objTask: Task) -> Result:
        """Looks for updates and puts them in. The next look by itself is a day later, also when this one failed."""
        if not self._lckWork.acquire(blocking=False):
            raise KitError("Another WordPress is being updated.")
        try:
            self.strNow, objNotes = objSite.strId, self.notes(objSite.strId)
            objNotes.dblAt = time.time()
            objTask.update("Looking for updates")
            dicSaid = self._ask(objSite, {"do": "look", **self._wishes(objSite)})
            objResult = Result()
            if dicNewer := dicSaid.get("newer"):
                self._renew(objSite, list(dicNewer), objResult, objTask)
            return objResult
        finally:
            self._keep(objSite.strId)
            self.strNow = ""
            self._lckWork.release()

    def _wishes(self, objSite: WebsiteSettings) -> dict[str, Any]:
        """What may be updated."""
        return {"small": objSite.strKeepNew == "small", "skip": self.notes(objSite.strId).dicSkip or None}

    def _renew(self, objSite: WebsiteSettings, lstWanted: list[str], objResult: Result, objTask: Task) -> None:
        """Updates these, and goes back when the website stops working. Then each one of them gets a try of its own."""
        strBefore = self._objHouse.visit(objSite.strId)
        objCopy = self._fncCopy(objSite, objTask)
        objTask.update("Updating", blnCanCancel=False)
        try:
            dicDone = self._ask(objSite, {"do": "renew", "only": lstWanted, **self._wishes(objSite)}).get("done") or {}
        except KitError:
            if not strBefore and self._objHouse.visit(objSite.strId):
                self._fncBack(objSite, objCopy, objTask)
            raise
        strAfter = self._objHouse.visit(objSite.strId)
        # One that did not work before cannot tell if it was the update.
        if not strAfter or strBefore:
            for dicOne in dicDone.values():
                (objResult.lstWell if dicOne["well"] else objResult.lstBad).append(dicOne)
            return
        self._fncBack(objSite, objCopy, objTask)
        if len(dicDone) > 1:
            for strMark in dicDone:
                self._renew(objSite, [strMark], objResult, objTask)
            return
        for strMark, dicOne in dicDone.items():
            self.notes(objSite.strId).dicSkip[strMark] = dicOne["version"]
            objResult.lstBad.append({**dicOne, "why": strAfter})
