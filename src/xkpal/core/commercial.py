"""The parts of the app that need a commercial license: renting out servers with the shop that belongs to it, and an own brand.

The website's owner can make them free for everybody, with the same switches as the rest (``free.py``). A license is a product key, or an account the website gave one to. When a license
ends, these parts go on for a while, so that nobody's customers are surprised. After that they rest: no server stops,
nothing is deleted, and a license brings all of it back.
"""

from __future__ import annotations

import math
import threading
import time
from typing import TYPE_CHECKING

from . import account, free, text
from .events import Kind
from .features import BY_ID, FEATURES

if TYPE_CHECKING:
    from .engine import Engine

DAY, MINUTE = 86400, 60
GRACE = 30  # Days that a part goes on without a license.
_SOON = 14  # Days before the end of a license when the window begins to say so.
_LAST = 7  # Days before the end of the grace when it is said once more.
# What was already read, under names that go away with the next license.
_READ = "license "


def licensed(objEngine: Engine) -> bool:
    """Says if this app has a commercial license that counts now."""
    objOptions = objEngine.settings.objRemote
    return any(objSaid.blnCommercial and account.counts(objSaid) for objSaid in (objOptions.objKey, objOptions.objAccount))


def covered(objEngine: Engine) -> bool:
    """Says if nothing is missing for the commercial parts in use: there is a license, or they are free for everybody now."""
    dicOn = objEngine.settings.dicFeatures
    blnAny = any(dicOn.get(objFeature.strId) for objFeature in FEATURES if objFeature.blnCommercial)
    return licensed(objEngine) or (blnAny and not wanted(objEngine))


def used(objEngine: Engine) -> bool:
    """Says if a commercial part is turned on that is not free for everybody."""
    return bool(wanted(objEngine))


def wanted(objEngine: Engine) -> list[str]:
    """The commercial parts that are turned on and need a license."""
    return [
        objFeature.strId
        for objFeature in FEATURES
        if objFeature.blnCommercial
        and objEngine.settings.dicFeatures.get(objFeature.strId)
        and not free.is_free(objEngine, objFeature.strSwitch)
    ]


def grace_ends(objEngine: Engine, dblNow: float | None = None) -> float:
    """The moment the commercial parts stop, as long as no license comes."""
    return (objEngine.settings.objUse.dblUnlicensed or dblNow or time.time()) + GRACE * DAY


def may_use(objEngine: Engine, strFeatureId: str) -> bool:
    """Says if a commercial part works now. Without a license only one that is on already goes on, for a while."""
    strSwitch = BY_ID[strFeatureId].strSwitch
    if strSwitch in free.disabled(objEngine):
        return False
    if licensed(objEngine) or free.is_free(objEngine, strSwitch):
        return True
    return bool(objEngine.settings.dicFeatures.get(strFeatureId)) and time.time() < grace_ends(objEngine)


def left(objEngine: Engine) -> int | None:
    """How many days are left without a license. None when nothing is missing, 0 when the time is up."""
    if covered(objEngine) or not used(objEngine):
        return None
    return max(0, math.ceil((grace_ends(objEngine) - time.time()) / DAY))


class License:
    """Keeps count of the days without a license, and says in time what comes next."""

    def __init__(self, objEngine: Engine) -> None:
        """Waits for the first turn, which comes as soon as the app runs."""
        self._objEngine = objEngine
        self._dblNext = 0.0
        self._dblFile = -1.0
        self._varWas: tuple[bool, bool] | None = None
        self._lckCount = threading.Lock()

    def tick(self) -> None:
        """Looks every few seconds, which costs nothing. The key is only read again when its file has changed."""
        dblNow = time.monotonic()
        if dblNow >= self._dblNext:
            self._dblNext = dblNow + MINUTE
            try:
                dblFile = self._objEngine.objPaths.license.stat().st_mtime
            except OSError:
                dblFile = 0.0
            if dblFile != self._dblFile:
                self._dblFile = dblFile
                self._objEngine.background(self._read, "license")
        self.settle()

    def _read(self) -> None:
        """Reads the key, and lets the parts that need it know at once."""
        account.check_key(self._objEngine)
        self.settle()

    def settle(self) -> None:
        """Begins to count when a license is missing, forgets the count when there is one, and tells who is not here."""
        objEngine, objUse = self._objEngine, self._objEngine.settings.objUse
        blnChanged = blnTell = False
        with self._lckCount:
            blnCovered, blnUsed = covered(objEngine), used(objEngine)
            if blnCovered and objUse.dblUnlicensed:
                objUse.dblUnlicensed, blnChanged = 0.0, True
                objUse.lstAnswered = [strOne for strOne in objUse.lstAnswered if not strOne.startswith(_READ)]
            elif not blnCovered and blnUsed and not objUse.dblUnlicensed:
                objUse.dblUnlicensed, blnChanged, blnTell = time.time(), True, True
            varNow = blnUsed, blnUsed and (blnCovered or time.time() < grace_ends(objEngine))
            if self._varWas is not None and varNow != self._varWas:
                blnChanged = True
                # The time is up while the part is still turned on.
                blnTell = blnTell or (blnUsed and not varNow[1])
            self._varWas = varNow
        if blnTell:
            self._tell()
        if blnChanged:
            objEngine.save_settings()

    def _tell(self) -> None:
        """Puts it on record, which also reaches Discord when somebody chose that."""
        self._objEngine.announce_event(Kind.NOTE, "Commercial license", self._words())

    # What the window says

    def _stage(self) -> str:
        """What there is to say right now, under a short name. Empty when all is well."""
        intLeft = left(self._objEngine)
        if intLeft is not None:
            return f"{_READ}{'over' if not intLeft else 'last' if intLeft <= _LAST else 'missing'}"
        dblUntil = self._ends()
        return f"{_READ}{int(dblUntil)}" if dblUntil and dblUntil - time.time() < _SOON * DAY else ""

    def _ends(self) -> float:
        """The moment the license in use ends. 0 when there is none, or when one of them has no end."""
        objOptions = self._objEngine.settings.objRemote
        lstEnds = [
            objSaid.dblUntil
            for objSaid in (objOptions.objKey, objOptions.objAccount)
            if objSaid.blnCommercial and account.counts(objSaid)
        ]
        return max(lstEnds) if lstEnds and all(lstEnds) else 0.0

    def _words(self) -> str:
        """The same in words."""
        intLeft = left(self._objEngine)
        if intLeft is None:
            return f"Your commercial license ends on {text.date(self._ends())}."
        blnRenting = "customers" in wanted(self._objEngine)
        if not intLeft:
            return (
                "Customers is paused until you enter a commercial license. The servers keep running."
                if blnRenting
                else "Your brand in the app is hidden until you enter a commercial license."
            )
        return (
            f"Customers needs a commercial license. Without one it stops on {text.date(grace_ends(self._objEngine))}."
            if blnRenting
            else f"Your brand needs a commercial license. Without one it is hidden on {text.date(grace_ends(self._objEngine))}."
        )

    @property
    def notice(self) -> str:
        """What has to be read at the top of the window, until somebody put it away."""
        strStage = self._stage()
        return self._words() if strStage and strStage not in self._objEngine.settings.objUse.lstAnswered else ""

    def read(self) -> None:
        """Somebody put the notice away. The next one comes only when something changes."""
        strStage = self._stage()
        if strStage and strStage not in self._objEngine.settings.objUse.lstAnswered:
            self._objEngine.settings.objUse.lstAnswered.append(strStage)
            self._objEngine.save_settings()
