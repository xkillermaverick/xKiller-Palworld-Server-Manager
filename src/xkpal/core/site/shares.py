"""Which servers somebody may use on this website, and what they may do on each.

Three kinds of people come here. The owner's own people have a role for the main server, and can have another role for
each of the others. A customer has the servers they rent. The friends of a customer have the same servers with a role
the customer chose, and never more than the customer.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .. import access
from ..business.customers import NEVER, ROLE, Customer
from .here import ID
from .people import Member

if TYPE_CHECKING:
    from ..linked.line import Line
    from ..parts.servers import Servers
    from .host import Host

HERE = "here:"
# These pages are about this website and this computer, so they are only there for the main server.
AT_HOME = frozenset({"files", "website", "people", "customers"})


@dataclass(frozen=True, slots=True)
class Share:
    """What one person may do on one server."""

    setRights: frozenset[str] = frozenset()
    # How many players the plan allows. 0 means there is no limit.
    intPlayers: int = 0
    # Why the server is paused. Somebody can still see it then, and nothing more.
    strPaused: str = ""


NOTHING = Share()


class Shares:
    """Works out the rights for each server. Asked again every time, so a change counts at once."""

    def __init__(self, objHost: Host) -> None:
        """``objHost`` knows the people, the customers and the roles."""
        self._objHost = objHost
        self._objEngine = objHost.objEngine
        self.strOwn = HERE + self._objEngine.objPaths.strProfile

    @property
    def servers(self) -> Servers | None:
        """The part of the app that knows the other servers. None while it is off."""
        return self._objEngine.objFeatures.get("servers")

    def _rights(self, strRole: str) -> frozenset[str]:
        """What a role allows now."""
        return access.rights(strRole, self._objEngine.settings.objAccess.lstRoles)

    def _customer(self, objMember: Member) -> Customer | None:
        """The customer an account belongs to. Nobody while customers are turned off."""
        objBook = self._objHost.objCustomers
        return objBook.get(objMember.strCustomer) if objBook is not None else None

    def main(self, objMember: Member) -> Share:
        """What an account of the owner's own people, or a linked manager, may do on the main server."""
        return Share(self._rights(objMember.strRole)) if not objMember.out else NOTHING

    def on(self, objMember: Member, strServer: str) -> Share:
        """What somebody may do on a server."""
        if objMember.out:
            return NOTHING
        if objMember.strCustomer:
            return self._rented(objMember, strServer)
        # Whoever sits at this computer can open every window here anyway.
        if strServer == self.strOwn or objMember.strId == ID:
            return self.main(objMember)
        return Share(self._rights(objMember.dicServers.get(strServer, "")))

    def _rented(self, objMember: Member, strServer: str) -> Share:
        """What a customer, or a friend of one, may do on a server."""
        objCustomer = self._customer(objMember)
        if objCustomer is None or strServer not in objCustomer.lstServers:
            return NOTHING
        setRights = self._rights(objMember.strRole) & self._rights(ROLE) - NEVER
        if strPaused := objCustomer.pause:
            # Only to look and to download. Nothing can be changed while it is paused.
            blnFetch = objCustomer.may_fetch(self._objHost.objDesk.book.rules().intFetchDays)
            return Share(
                setRights & ({"view", "save", "world"} if blnFetch else {"view"}), objCustomer.intPlayers, strPaused
            )
        return Share(setRights, objCustomer.intPlayers)

    def may_invite(self, objMember: Member) -> bool:
        """Says if somebody is a customer who may invite friends. The friends themselves cannot."""
        objCustomer = self._customer(objMember) if objMember.strRole == ROLE else None
        return objCustomer is not None and objCustomer.intPeople > 0 and not objCustomer.pause

    def ids(self, objMember: Member) -> list[str]:
        """The servers somebody may see, the main one first."""
        if objMember.strCustomer:
            objCustomer = self._customer(objMember)
            lstIds = list(objCustomer.lstServers) if objCustomer is not None else []
        elif objMember.strId == ID:
            lstIds = [self.strOwn, *(self.servers.ids() if self.servers is not None else ())]
        else:
            lstIds = [self.strOwn, *objMember.dicServers]
        return [strId for strId in dict.fromkeys(lstIds) if "view" in self.on(objMember, strId).setRights]

    def line(self, strServer: str) -> Line | None:
        """The connection to a server."""
        return self.servers.line(strServer) if self.servers is not None else None

    def title(self, strServer: str) -> str:
        """What a server is called."""
        if strServer == self.strOwn:
            return self._objHost.title
        return self.servers.title(strServer) if self.servers is not None else strServer.removeprefix(HERE)

    def rows(self, objMember: Member) -> list[dict[str, Any]]:
        """The servers of somebody, for the page: what they are called, and which pages there are for each."""
        lstRows = []
        for strId in self.ids(objMember):
            objShare = self.on(objMember, strId)
            lstPages = self._objHost.pages(access.Person(objMember.strName, objShare.setRights))
            dicClosed = self._objHost.closed()
            if strId != self.strOwn:
                objLine = self.line(strId)
                lstThere = objLine.dicMe.get("pages", lstPages) if objLine is not None else lstPages
                lstPages = [strPage for strPage in lstPages if strPage in lstThere and strPage not in AT_HOME]
                dicClosed = objLine.dicMe.get("closed", {}) if objLine is not None else {}
            lstRows.append(
                {
                    "id": strId,
                    "own": strId == self.strOwn,
                    "name": self.title(strId),
                    "pages": lstPages,
                    "closed": dicClosed,
                    "rights": sorted(objShare.setRights),
                    "paused": objShare.strPaused,
                    "until": self._until(objMember),
                }
            )
        return lstRows

    def _until(self, objMember: Member) -> float:
        """Until when a customer has paid. 0 when there is no end, and for everybody else."""
        objCustomer = self._customer(objMember) if objMember.strCustomer else None
        return objCustomer.dblUntil if objCustomer is not None else 0.0
