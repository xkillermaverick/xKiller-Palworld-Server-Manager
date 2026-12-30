"""The page where a customer invites friends to the servers they rent.

A friend only ever gets what the customer may do as well, on the same servers, whatever the role says.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ... import access
from ...access import Role
from ...business.customers import NEVER, ROLE, Customer
from ..people import Member, SiteError
from . import Asked, Route, text_of

if TYPE_CHECKING:
    from ..host import Caller, Host


def _customer(objHost: Host, objCaller: Caller) -> Customer:
    """The customer who asks. Nobody else gets past this."""
    objBook = objHost.objCustomers
    if objBook is None or objCaller.linked or not objHost.objShares.may_invite(objCaller.objMember):
        raise access.NotAllowed("You do not have permission to do that.")
    return objBook.find(objCaller.objMember.strCustomer)


def _friends(objHost: Host, strCustomer: str) -> list[Member]:
    """Everybody the customer invited."""
    return [objOne for objOne in objHost.objPeople.of_customer(strCustomer) if objOne.strRole != ROLE]


def _friend(objHost: Host, objCaller: Caller, dicAsked: Asked) -> Member:
    """The friend that is meant. An account of somebody else does not exist for this customer."""
    strId = text_of(dicAsked, "id", 40)
    for objOne in _friends(objHost, _customer(objHost, objCaller).strId):
        if objOne.strId == strId:
            return objOne
    raise SiteError("There is no such account any more.")


def _roles(objHost: Host) -> dict[frozenset[str], Role]:
    """The roles a friend can have, by what is left of them within the rights of a customer. None is there twice."""
    setMost = access.rights(ROLE, objHost.objEngine.settings.objAccess.lstRoles) - NEVER
    dicRoles: dict[frozenset[str], Role] = {}
    for objRole in access.roles(objHost.objEngine.settings.objAccess.lstRoles)[: len(access.BUILT_IN)]:
        dicRoles.setdefault(frozenset(setMost.intersection(objRole.lstRights)), objRole)
    return dicRoles


def _role(objHost: Host, dicAsked: Asked) -> str:
    """The role that was chosen."""
    strRole = text_of(dicAsked, "role", 40)
    if strRole not in [objRole.strId for objRole in _roles(objHost).values()]:
        raise SiteError("There is no such role.")
    return strRole


def everyone(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """The friends, and the roles there are."""
    objCustomer = _customer(objHost, objCaller)
    dicRoles = _roles(objHost)
    setMost = frozenset().union(*dicRoles)
    return {
        "most": objCustomer.intPeople,
        "people": [
            {
                "id": objOne.strId,
                "name": objOne.strName,
                "role": dicRoles[setMost & access.rights(objOne.strRole, [])].strId,
                "two_step": objOne.two_step,
                "invited": not objOne.strProof,
                "stopped": objOne.blnStopped,
                "seen": objOne.dblSeen,
            }
            for objOne in _friends(objHost, objCustomer.strId)
        ],
        "roles": [
            {
                "id": objRole.strId,
                "name": objRole.strName,
                "rights": [access.BY_ID[strRight].strTitle for strRight in objRole.lstRights if strRight in setRights],
            }
            for setRights, objRole in dicRoles.items()
        ],
    }


def add(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Invites a friend, as long as the plan has room."""
    objCustomer = _customer(objHost, objCaller)
    if len(_friends(objHost, objCustomer.strId)) >= objCustomer.intPeople:
        raise SiteError(f"Your plan allows {objCustomer.intPeople} people.")
    objFriend, strInvite = objHost.objPeople.add(
        text_of(dicAsked, "name", 80), _role(objHost, dicAsked), strCustomer=objCustomer.strId
    )
    objHost.note(objCaller, f"{objFriend.strName} was invited to the control panel", f"By customer {objCustomer.strName}")
    return {"name": objFriend.strName, "invite": strInvite}


def invite(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """A new invitation."""
    objFriend = _friend(objHost, objCaller, dicAsked)
    return {"name": objFriend.strName, "invite": objHost.objPeople.invite_again(objFriend.strId)}


def set_role(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Gives a friend another role."""
    objHost.objPeople.set_role(_friend(objHost, objCaller, dicAsked).strId, _role(objHost, dicAsked))


def stop(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Keeps a friend out for now, or lets them in again."""
    objHost.objPeople.stop(_friend(objHost, objCaller, dicAsked).strId, dicAsked.get("stopped") is True)


def remove(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Removes a friend."""
    objHost.objPeople.remove(_friend(objHost, objCaller, dicAsked).strId)


# No right is asked for here, because _customer() lets nobody but a customer through.
ROUTES = (
    Route("GET", "/api/friends", everyone),
    Route("POST", "/api/friends/add", add, blnProof=True),
    Route("POST", "/api/friends/invite", invite, blnProof=True),
    Route("POST", "/api/friends/role", set_role, blnProof=True),
    Route("POST", "/api/friends/stop", stop, blnProof=True),
    Route("POST", "/api/friends/remove", remove, blnProof=True),
)
