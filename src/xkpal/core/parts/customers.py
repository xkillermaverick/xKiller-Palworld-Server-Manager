"""Keeps the servers of customers the way their plan says: paused when it is not paid, and never with too many players."""

from __future__ import annotations

import logging
import threading

from ..access import Role
from ..business.customers import FIRST_ROLE, ROLE, Customer, Customers
from ..business.mail import Mail
from ..engine import Engine
from ..events import Kind, Level
from ..features import BaseRuntime
from ..linked.code import LinkError
from ..linked.line import Reach
from ..settings import PLAN_NAMES
from .servers import Servers

logApp = logging.getLogger(__name__)

FILE = "customers.json"
_EVERY = 20.0
_COUNT_EVERY = 300.0  # The number of players can also change with a backup or a preset, so it is looked at again.
_PLAYERS = "ServerPlayerMaxNum"


class Renting(BaseRuntime):
    """Compares every rented server with the plan of its customer."""

    def __init__(self, objEngine: Engine) -> None:
        """Opens the book."""
        super().__init__(objEngine)
        self.objBook = Customers(objEngine.objPaths.pthRoot / FILE)
        self.objMail = Mail(objEngine, self.objBook)
        self._dblLookedAt = 0.0
        self._dicCounted: dict[str, tuple[int, float]] = {}
        self._setTold: set[str] = set()
        self._lckRound = threading.Lock()

    def start(self) -> None:
        """Makes the role of a customer the first time. After that it belongs to the owner, who can change it."""
        # Customers rent servers from the list of all servers, so without it there would be nothing to give them.
        if not self.objEngine.settings.dicFeatures.get("servers"):
            self.objEngine.settings.dicFeatures["servers"] = True
            self.objEngine.save_settings()
        lstRoles = self.objEngine.settings.objAccess.lstRoles
        if all(objRole.strId != ROLE for objRole in lstRoles):
            lstRoles.append(Role(FIRST_ROLE.strId, FIRST_ROLE.strName, list(FIRST_ROLE.lstRights)))
            self.objEngine.objStore.save()

    def look_soon(self) -> None:
        """Looks at every server at the next moment instead of at the next round."""
        self._dblLookedAt = 0.0
        self._dicCounted.clear()
        self.objEngine.wake()

    def tick(self, dblNow: float) -> None:
        """Begins a round from time to time, in the background, because other computers can take long to answer."""
        if dblNow - self._dblLookedAt < _EVERY or self._lckRound.locked():
            return
        self._dblLookedAt = dblNow
        self.objEngine.background(lambda: self.look(dblNow), "customers")

    def look(self, dblNow: float) -> None:
        """One round."""
        self.objMail.look(dblNow)
        objServers: Servers | None = self.objEngine.objFeatures.get("servers")
        if objServers is None:
            return
        with self._lckRound:
            dicRented = {strId: objOne for objOne in self.objBook.everyone() for strId in objOne.lstServers}
            for strId in dict.fromkeys([*dicRented, *self.objBook.held(), *self.objBook.limited()]):
                objLine = objServers.line(strId)
                if objLine is None:
                    # Nobody can be asked any more. When it is linked again, everything begins anew.
                    if strId not in dicRented:
                        self.objBook.mark(strId, "")
                        self.objBook.mark_limited(strId, False)
                    continue
                if objLine.enmReach is not Reach.HERE:
                    continue
                try:
                    self._pause(objServers, strId, dicRented.get(strId))
                    self._count(objServers, strId, dicRented.get(strId), dblNow)
                    self._limit(objServers, strId, dicRented.get(strId), objLine.dicState.get("plan") or {})
                    self._setTold.discard(strId)
                except LinkError as excError:
                    self._failed(objServers.title(strId), strId, str(excError))

    def _pause(self, objServers: Servers, strId: str, objCustomer: Customer | None) -> None:
        """Pauses a server or ends that, once each time. When the owner starts it anyway, it stays on."""
        strWhy, strBefore = objCustomer.pause if objCustomer is not None else "", self.objBook.held().get(strId, "")
        if strWhy == strBefore:
            return
        # Without a customer it stays off. The next one should not find the world of the last one running.
        objServers.ask(strId, "POST", "/api/hold", {"why": strWhy, "start": objCustomer is not None})
        self.objBook.mark(strId, strWhy)

    def _limit(self, objServers: Servers, strId: str, objCustomer: Customer | None, dicNow: dict[str, int]) -> None:
        """Tells a server what it may use. It keeps to that by itself, also while this manager is away."""
        dicWant = objCustomer.limits if objCustomer is not None else dict.fromkeys(PLAN_NAMES, 0)
        blnAny, blnBefore = any(dicWant.values()), strId in self.objBook.limited()
        # A server of an older version says nothing about this. Without limits there is nothing to tell it. What it said
        # last can be older than what it was told, so the end of its limits never depends on that.
        if blnAny != blnBefore or any(dicWant[strName] != dicNow.get(strName, 0) for strName in PLAN_NAMES):
            objServers.ask(strId, "POST", "/api/allow", dicWant)
        self.objBook.mark_limited(strId, blnAny)

    def _count(self, objServers: Servers, strId: str, objCustomer: Customer | None, dblNow: float) -> None:
        """Lowers the number of players when it is above the plan."""
        intMost = objCustomer.intPlayers if objCustomer is not None else 0
        intBefore, dblAt = self._dicCounted.get(strId, (0, 0.0))
        if not intMost or (intBefore == intMost and dblNow - dblAt < _COUNT_EVERY):
            return
        dicAll = objServers.ask(strId, "GET", "/api/settings")
        lstRows = [dicRow for dicGroup in dicAll["groups"] for dicRow in dicGroup["settings"] if dicRow["key"] == _PLAYERS]
        if lstRows and float(lstRows[0]["value"] or 0) > intMost:
            objServers.ask(strId, "POST", "/api/settings", {"values": {_PLAYERS: intMost}})
        self._dicCounted[strId] = (intMost, dblNow)

    def _failed(self, strTitle: str, strId: str, strProblem: str) -> None:
        """Tells the owner once that a server does not do what the plan says."""
        logApp.warning("The plan of a customer could not be carried out: %s", strProblem)
        if strId not in self._setTold:
            self._setTold.add(strId)
            self.objEngine.announce_event(Kind.NOTE, f"{strTitle} does not follow its plan", strProblem, Level.WARNING)


def create(objEngine: Engine) -> Renting:
    """Makes the feature."""
    return Renting(objEngine)
