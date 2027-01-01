"""Everything that is done with customers: taking them on, changing their plan, pausing them, letting them go.

The page of the control panel and the owner's shop both come here, so the same rules count for both.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from .customers import ROLE, Customer, CustomerError, Customers

if TYPE_CHECKING:
    from ..site.host import Host
    from ..site.people import Member

LONGEST_AHEAD = 20 * 366 * 86400.0


class Desk:
    """Works with the book of customers and with the accounts of the website."""

    def __init__(self, objHost: Host) -> None:
        """``objHost`` knows both."""
        self._objHost, self._objShares = objHost, objHost.objShares

    @property
    def book(self) -> Customers:
        """The book, for as long as this part of the app is on."""
        objBook = self._objHost.objCustomers
        if objBook is None:
            raise CustomerError("Turn on Customers in the app first.")
        return objBook

    def account(self, strCustomer: str) -> Member | None:
        """The account of the customer. The friends of the customer have another role."""
        lstAll = self._objHost.objPeople.of_customer(strCustomer)
        return next((objOne for objOne in lstAll if objOne.strRole == ROLE), None)

    def now(self) -> None:
        """What changed counts at once instead of at the next round."""
        if (objRenting := self._objHost.objEngine.objFeatures.get("customers")) is not None:
            objRenting.look_soon()

    # Looking

    def rows(self) -> list[dict[str, Any]]:
        """Every customer, in the form a page can show."""
        return [self.row(objOne) for objOne in self.book.everyone()]

    def row(self, objCustomer: Customer) -> dict[str, Any]:
        """One customer."""
        objAccount = self.account(objCustomer.strId)
        return {
            "id": objCustomer.strId,
            "name": objCustomer.strName,
            "servers": [{"id": strId, "name": self._objShares.title(strId)} for strId in objCustomer.lstServers],
            "players": objCustomer.intPlayers,
            "people": objCustomer.intPeople,
            "email": objCustomer.strEmail,
            "limits": objCustomer.limits,
            "until": objCustomer.dblUntil,
            "paused": objCustomer.pause,
            "stopped": objCustomer.blnPaused or bool(objCustomer.strOwed),
            "waiting": objCustomer.intWaiting,
            "order": objCustomer.strOrder,
            "invited": objAccount is not None and not objAccount.strProof,
            "seen": objAccount.dblSeen if objAccount is not None else 0,
        }

    def servers(self) -> list[dict[str, str]]:
        """Every server, and who rents it."""
        objServers, objBook = self._objShares.servers, self.book
        lstAll = []
        for strId in objServers.ids() if objServers is not None else [self._objShares.strOwn]:
            objOwner = objBook.owner_of(strId)
            lstAll.append(
                {"id": strId, "name": self._objShares.title(strId), "customer": objOwner.strId if objOwner else ""}
            )
        return lstAll

    # Doing

    def _checked(self, dicWith: dict[str, Any]) -> dict[str, Any]:
        """Stops here when a plan has a server or a date that cannot be."""
        setKnown = {dicOne["id"] for dicOne in self.servers()}
        if not set(dicWith.get("lstServers", ())) <= setKnown:
            raise CustomerError("This server is not in the list any more.")
        dblUntil = float(dicWith.get("dblUntil", 0))
        if dblUntil and not 0 < dblUntil < time.time() + LONGEST_AHEAD:
            raise CustomerError("Choose another date.")
        return dicWith

    def take_on(self, strName: str, *, strOrder: str = "", **dicWith: Any) -> tuple[Customer, str]:
        """Writes down a customer and makes the account. Gives the invitation, once."""
        from ..site.people import SiteError

        objBook = self.book
        self._checked(dicWith)
        objCustomer = objBook.add(strName, dicWith.pop("lstServers", ()), strOrder=strOrder)
        try:
            objCustomer = objBook.change(objCustomer.strId, **dicWith)
            _objMember, strInvite = self._objHost.objPeople.add(objCustomer.strName, ROLE, strCustomer=objCustomer.strId)
        except (SiteError, CustomerError):
            objBook.remove(objCustomer.strId)
            raise
        self.now()
        self.write("welcome", objCustomer, strInvite)
        return objCustomer, strInvite

    def write(self, strKind: str, objCustomer: Customer, strInvite: str) -> bool:
        """Sends the customer the link. Says if an email is on its way."""
        objRenting = self._objHost.objEngine.objFeatures.get("customers")
        strLink = f"{self._objHost.outside}/control#invite={strInvite}"
        return objRenting is not None and objRenting.objMail.send(strKind, objCustomer, link=strLink)

    def change(self, strId: str, **dicWith: Any) -> Customer:
        """Changes the plan."""
        objCustomer = self.book.change(strId, **self._checked(dicWith))
        self.now()
        return objCustomer

    def pause(self, strId: str, strWhy: str = "") -> Customer:
        """Stops the servers and keeps them off. The customer can still sign in and see why."""
        return self.change(strId, blnPaused=True, strWhy=strWhy)

    def resume(self, strId: str) -> Customer:
        """Starts them again, also when it was the shop that stopped them. It has no effect on a time that is over."""
        return self.change(strId, blnPaused=False, strWhy="", strOwed="")

    def joined(self, strId: str) -> bool:
        """Says if the customer has chosen a password."""
        objAccount = self.account(strId)
        return objAccount is not None and bool(objAccount.strProof)

    def invite(self, strId: str) -> tuple[Customer, str]:
        """A new invitation for a customer who lost the first one, or the password."""
        objCustomer, objAccount = self.book.find(strId), self.account(strId)
        if objAccount is not None:
            return objCustomer, self._objHost.objPeople.invite_again(objAccount.strId)
        return objCustomer, self._objHost.objPeople.add(objCustomer.strName, ROLE, strCustomer=strId)[1]

    def remove(self, strId: str) -> Customer:
        """Lets a customer go, with every account that belongs to them. The servers and their worlds stay."""
        objCustomer = self.book.remove(strId)
        for objMember in self._objHost.objPeople.of_customer(strId):
            self._objHost.objPeople.remove(objMember.strId)
        self.now()
        return objCustomer
