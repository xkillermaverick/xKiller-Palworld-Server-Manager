"""Two people for dangerous things. One asks, a second one agrees, and then the first one can do it for a day.

Nothing about it is written to a file. After a restart of the app, somebody simply asks again. Customers decide about
their own servers alone, and whoever sits at this computer could do everything in the app anyway.
"""

from __future__ import annotations

import secrets
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from .people import SiteError

if TYPE_CHECKING:
    from .answers import Route
    from .host import Caller, Host

DAY = 86400.0
MOST = 50  # What can wait at once.
WAITS = "This waits for a second person."


@dataclass(slots=True)
class Waiting:
    """One dangerous thing somebody wants to do."""

    strMember: str
    strName: str
    strServer: str
    objRoute: Route
    dicAsked: dict[str, Any]
    strWhat: str
    strId: str = field(default_factory=lambda: secrets.token_hex(8))
    dblAt: float = field(default_factory=time.time)
    # Who agreed. Empty until then.
    strAgreed: str = ""


class Second:
    """The list of what waits for a second person."""

    def __init__(self, objHost: Host) -> None:
        """Nothing waits yet."""
        self._objHost = objHost
        self._lckGuard = threading.Lock()
        self._lstWaiting: list[Waiting] = []

    def _now(self) -> list[Waiting]:
        """What still waits. After a day it is forgotten."""
        dblOld = time.time() - DAY
        self._lstWaiting = [objOne for objOne in self._lstWaiting if objOne.dblAt > dblOld]
        return self._lstWaiting

    def waits(self, objCaller: Caller, objRoute: Route, strServer: str, dicAsked: Mapping[str, Any]) -> bool:
        """Says if this has to wait, and puts it on the list. What somebody agreed to can be done once."""
        objMember = objCaller.objMember
        if not self._objHost.options.blnSecond or objRoute.fncSecond is None:
            return False
        if objCaller.linked or objCaller.here or objMember.strCustomer:
            return False
        dicWanted = dict(dicAsked)
        strWhat = objRoute.fncSecond(self._objHost, strServer, dicWanted)
        with self._lckGuard:
            for objOne in self._now():
                tupSame = (objOne.strMember, objOne.strServer, objOne.objRoute.strPath, objOne.dicAsked)
                if tupSame == (objMember.strId, strServer, objRoute.strPath, dicWanted):
                    if objOne.strAgreed:
                        self._lstWaiting.remove(objOne)
                        return False
                    return True
            if len(self._lstWaiting) >= MOST:
                raise SiteError("Too many things wait for a second person already.")
            self._lstWaiting.append(Waiting(objMember.strId, objMember.strName, strServer, objRoute, dicWanted, strWhat))
        self._objHost.note(objCaller, "Waits for a second person", strWhat)
        return True

    def _may(self, objCaller: Caller, objOne: Waiting) -> bool:
        """Says if somebody has the same right on the same server, and so may agree."""
        objMember = objCaller.objMember
        if objCaller.linked or objMember.strCustomer or objMember.strId == objOne.strMember:
            return False
        return objOne.objRoute.strRight in self._objHost.objShares.on(objMember, objOne.strServer).setRights

    def rows(self, objCaller: Caller) -> list[dict[str, Any]]:
        """What waits, for somebody who asked for it or may agree. Only the first gets what to ask for again."""
        strOwn = self._objHost.objShares.strOwn
        with self._lckGuard:
            lstNow = list(self._now())
        return [
            {
                "id": objOne.strId,
                "what": objOne.strWhat,
                "who": objOne.strName,
                "at": objOne.dblAt,
                "agreed": objOne.strAgreed,
                "mine": blnMine,
                "server": "" if objOne.strServer == strOwn else objOne.strServer,
                "ask": {"path": objOne.objRoute.strPath, "with": objOne.dicAsked} if blnMine else None,
            }
            for objOne in lstNow
            if (blnMine := objOne.strMember == objCaller.objMember.strId)
            or (not objOne.strAgreed and self._may(objCaller, objOne))
        ]

    def answer(self, objCaller: Caller, strId: str, *, blnYes: bool) -> str:
        """Agrees, refuses, or takes one's own wish back."""
        with self._lckGuard:
            objOne = next((objOne for objOne in self._now() if objOne.strId == strId), None)
            if objOne is None:
                raise SiteError("This does not wait any more.")
            if objOne.strMember == objCaller.objMember.strId:
                if blnYes:
                    raise SiteError("Somebody else has to agree.")
                self._lstWaiting.remove(objOne)
                return "Taken back."
            if not self._may(objCaller, objOne):
                raise SiteError("You do not have permission to do that.")
            if not blnYes:
                self._lstWaiting.remove(objOne)
            # Otherwise somebody could invite a second account of their own and agree with it.
            elif time.time() - objCaller.objMember.dblChanged < DAY:
                raise SiteError("Your account or its role is new. You can agree a day later.")
            else:
                objOne.strAgreed = objCaller.objMember.strName
        self._objHost.note(objCaller, f"{objOne.strName} may go on" if blnYes else "Refused", objOne.strWhat)
        return "Agreed." if blnYes else "Refused."
