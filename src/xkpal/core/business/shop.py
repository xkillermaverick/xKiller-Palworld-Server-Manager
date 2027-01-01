"""Orders from the owner's shop: a paid order becomes a customer, and one that is not paid any more is paused.

Every shop speaks another language. Each has a small file that turns its messages into the few things below, so another
shop never needs changes here. Nothing works twice: an order that arrives again finds what the first one made.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ..events import Kind, Level
from .customers import NAME_LIMIT, Customer, CustomerError, Customers, is_email
from .desk import Desk

if TYPE_CHECKING:
    from ..site.host import Host

logApp = logging.getLogger(__name__)

NOT_PAID = "The payment is missing."
ENDED = "The subscription has ended."
MOST_SERVERS = 20
SAME_NAMES = 200


@dataclass(slots=True)
class Order:
    """What somebody bought."""

    strOrder: str
    strName: str
    intServers: int = 1
    intPlayers: int = 32
    intPeople: int = 5
    # Until when it is paid, or 0 when the shop says when it ends.
    dblUntil: float = 0.0
    # A secret only the shop and the buyer know, such as the number of the checkout.
    strProof: str = ""
    dblAt: float = 0.0
    # What each server may use, by the names of the settings behind it.
    dicLimits: dict[str, int] = field(default_factory=dict)
    strEmail: str = ""


@dataclass(slots=True)
class Heard:
    """The last message of a shop, so that the owner sees if it is set up right."""

    dblAt: float
    strProblem: str = ""


def claim_of(strProof: str) -> str:
    """How the secret of a buyer is kept, so that the file alone lets nobody in."""
    return hashlib.sha256(strProof.encode()).hexdigest() if strProof else ""


class Shop:
    """Does what a shop asks for. Whoever calls this has already checked that it really is the shop."""

    def __init__(self, objHost: Host) -> None:
        """``objHost`` knows the customers and their accounts."""
        self._objHost = objHost

    @property
    def _objDesk(self) -> Desk:
        """The desk where customers are managed."""
        return self._objHost.objDesk

    @property
    def objBook(self) -> Customers:
        """The book of customers."""
        return self._objDesk.book

    def _find(self, strOrder: str) -> Customer:
        """The customer of an order."""
        objCustomer = self.objBook.ordered(strOrder)
        if objCustomer is None:
            raise CustomerError("There is no such order.")
        return objCustomer

    def tell(self, strTitle: str, strDetail: str = "", enmLevel: Level = Level.INFO) -> None:
        """Writes it down for the owner."""
        self._objHost.objEngine.announce_event(Kind.PERSON, strTitle, strDetail, enmLevel)

    # What a shop can ask for

    def create(self, objOrder: Order) -> tuple[Customer, str]:
        """Makes the customer of an order. Gives an invitation for as long as nobody has answered one."""
        if not objOrder.strOrder.strip():
            raise CustomerError("The order has no number.")
        objBook = self.objBook
        if objBook.ended(objOrder.strOrder):
            raise CustomerError("This order has ended.")
        if objCustomer := objBook.ordered(objOrder.strOrder):
            return objCustomer, self.invite(objCustomer)
        objCustomer, strInvite = self._take_on(objOrder)
        self.tell(f"New customer: {objCustomer.strName}", f"From your shop, order {objOrder.strOrder}.")
        self.hand_out()
        objCustomer = objBook.find(objCustomer.strId)
        if objCustomer.intWaiting:
            self.tell(
                f"{objCustomer.strName} waits for a server",
                "Every server is taken. Add one on the Customers page, and it is handed out by itself.",
                Level.WARNING,
            )
        return objCustomer, strInvite

    def _take_on(self, objOrder: Order) -> tuple[Customer, str]:
        """Finds a free name, because two buyers can be called the same, and makes the account."""
        strPlain = " ".join(objOrder.strName.split())[: NAME_LIMIT - 4] or f"Order {objOrder.strOrder}"[:NAME_LIMIT]
        if len(strPlain) < 2:
            strPlain = f"Customer {strPlain}"
        setTaken = {objOne.strName.casefold() for objOne in self._objHost.objPeople.everyone()}
        setTaken |= {objOne.strName.casefold() for objOne in self.objBook.everyone()}
        for intAt in range(1, SAME_NAMES):
            strName = strPlain if intAt == 1 else f"{strPlain} {intAt}"
            if strName.casefold() not in setTaken:
                return self._objDesk.take_on(
                    strName,
                    strOrder=objOrder.strOrder,
                    intPlayers=objOrder.intPlayers,
                    intPeople=objOrder.intPeople,
                    **objOrder.dicLimits,
                    strEmail=objOrder.strEmail if is_email(objOrder.strEmail) else "",
                    dblUntil=objOrder.dblUntil,
                    intWaiting=max(1, min(MOST_SERVERS, objOrder.intServers)),
                    strClaim=claim_of(objOrder.strProof),
                    dblHeard=objOrder.dblAt,
                )
        raise CustomerError("Too many customers have this name.")

    def joined(self, objCustomer: Customer) -> bool:
        """Says if the buyer has chosen a password."""
        return self._objDesk.joined(objCustomer.strId)

    def invite(self, objCustomer: Customer) -> str:
        """An invitation for somebody who has not chosen a password yet. Whoever has one signs in with it."""
        return "" if self.joined(objCustomer) else self._objDesk.invite(objCustomer.strId)[1]

    def pause(self, strOrder: str, strWhy: str = "", dblAt: float = 0.0) -> Customer:
        """The servers go off, because the shop says so."""
        return self._owed(strOrder, strWhy.strip() or NOT_PAID, dblAt)

    def resume(self, strOrder: str, dblAt: float = 0.0) -> Customer:
        """Paid again. What the owner paused stays paused."""
        return self._owed(strOrder, "", dblAt)

    def _owed(self, strOrder: str, strWhy: str, dblAt: float) -> Customer:
        """Writes down what the shop says, unless something newer is known."""
        objCustomer = self._find(strOrder)
        if dblAt and dblAt < objCustomer.dblHeard:
            return objCustomer
        strBefore = objCustomer.strOwed
        objCustomer = self._objDesk.change(objCustomer.strId, strOwed=strWhy[:200], dblHeard=dblAt or objCustomer.dblHeard)
        if strBefore != objCustomer.strOwed:
            strTitle = f"Customer paused: {objCustomer.strName}" if strWhy else f"Customer resumed: {objCustomer.strName}"
            self.tell(strTitle, strWhy)
        return objCustomer

    def change(self, strOrder: str, **dicWith: Any) -> Customer:
        """Another plan. More servers are handed out, fewer are only told to the owner: worlds are in them."""
        objCustomer, dicMore = self._find(strOrder), {}
        if (intServers := dicWith.pop("intServers", None)) is not None:
            intMore = max(1, min(MOST_SERVERS, intServers)) - len(objCustomer.lstServers)
            dicMore["intWaiting"] = max(0, intMore)
            if intMore < 0:
                self.tell(f"{objCustomer.strName} pays for fewer servers", "Choose which one ends.", Level.WARNING)
        objCustomer = self._objDesk.change(objCustomer.strId, **dicWith, **dicMore)
        self.tell(f"Plan changed: {objCustomer.strName}", "From your shop.")
        self.hand_out()
        return self.objBook.find(objCustomer.strId)

    def remove(self, strOrder: str) -> None:
        """The contract is over: the accounts go, the servers stop, and their worlds stay until the owner deletes them."""
        objCustomer = self._find(strOrder)
        self._objDesk.remove(objCustomer.strId)
        self.tell(
            f"Customer removed: {objCustomer.strName}",
            "The servers are closed. Give them a new world before somebody else gets them.",
            Level.WARNING,
        )
        if (objServers := self._objHost.objShares.servers) is None:
            return

        def close() -> None:
            """Asks each of them, in the background. One that is off already says so, and that is fine."""
            for strId in objCustomer.lstServers:
                try:
                    objServers.ask(strId, "POST", "/api/act", {"action": "stop", "with": {"minutes": 1}})
                except (OSError, RuntimeError, ValueError) as excError:
                    logApp.info("A server of an ended order was not stopped: %s", excError)

        self._objHost.objEngine.background(close, "shop")

    def look(self, strOrder: str) -> Customer:
        """How an order is doing."""
        return self._find(strOrder)

    def hand_out(self) -> None:
        """Gives free servers to whoever waits for one."""
        for objCustomer in self.objBook.hand_out():
            self.tell(f"{objCustomer.strName} got a server")
        self._objDesk.now()

    # Somebody who just paid

    def claim(self, strProof: str) -> tuple[Customer, str] | None:
        """Lets a buyer in who comes back from the checkout. Nothing means the shop has not said anything yet."""
        objCustomer = self.objBook.claimed_by(claim_of(strProof)) if len(strProof) >= 24 else None
        return (objCustomer, self.invite(objCustomer)) if objCustomer is not None else None
