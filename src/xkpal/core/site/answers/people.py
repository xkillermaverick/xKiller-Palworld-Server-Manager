"""The accounts of the site, and the addresses that are kept out.

Somebody who may manage people can never give more than they may do themselves, and only changes the accounts of people
who may do less. So no founder can throw out another one, and one always stays.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from ... import access
from ...text import when
from ..people import Member, SiteError
from ..shield import group, name, plain
from . import Asked, Route, number_of, text_of

if TYPE_CHECKING:
    from ..host import Caller, Host


def _known_role(objHost: Host, strRole: str) -> list[access.Role]:
    """Stops here when there is no such role. Gives the roles the owner made."""
    lstOwn = objHost.objEngine.settings.objAccess.lstRoles
    if strRole not in [objRole.strId for objRole in access.roles(lstOwn)]:
        raise SiteError("There is no such role.")
    return lstOwn


def _within(objHost: Host, objCaller: Caller, strRole: str) -> None:
    """Stops here when a role allows more than the person who asks may do."""
    lstOwn = _known_role(objHost, strRole)
    if not access.rights(strRole, lstOwn) <= objCaller.objPerson.setRights:
        raise SiteError("That role allows more than yours.")


def _below(objHost: Host, objCaller: Caller, objMember: Member) -> bool:
    """Says if an account may do less than the person who asks. A suspended one counts with the role it has."""
    lstOwn = objHost.objEngine.settings.objAccess.lstRoles
    return access.rights(objMember.strRole, lstOwn) < objCaller.objPerson.setRights


def _other(objHost: Host, objCaller: Caller, dicAsked: Asked) -> Member:
    """The account that is meant. Nobody can change their own, or one that may do as much."""
    objMember = objHost.objPeople.find(text_of(dicAsked, "id", 40))
    if objMember.strCustomer:
        raise SiteError("This account belongs to a customer.")
    if objMember.strId == objCaller.objMember.strId:
        raise SiteError("You cannot change your own account here.")
    if not _below(objHost, objCaller, objMember):
        raise SiteError(f"{objMember.strName} may do at least as much as you, so you cannot change that account.")
    return objMember


def _servers(objHost: Host) -> list[dict[str, str]]:
    """The other servers somebody can have a role on."""
    objShares = objHost.objShares
    lstIds = objShares.servers.ids() if objShares.servers is not None else []
    return [{"id": strId, "name": objShares.title(strId)} for strId in lstIds if strId != objShares.strOwn]


def everyone(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Every account, and the roles there are."""
    lstOwn = objHost.objEngine.settings.objAccess.lstRoles
    setMine = objCaller.objPerson.setRights
    return {
        "people": [
            {
                "id": objOne.strId,
                "name": objOne.strName,
                "role": objOne.strRole,
                "role_name": objHost.role_name(objOne.strRole),
                "two_step": objOne.two_step,
                "invited": not (objOne.strProof or objOne.strCompany),
                "stopped": objOne.blnStopped,
                "seen": objOne.dblSeen,
                "you": objOne.strId == objCaller.objMember.strId,
                "ends": objOne.dblEnds,
                "ended": 0 < objOne.dblEnds < time.time(),
                "mine": _below(objHost, objCaller, objOne),
                "servers": objOne.dicServers,
            }
            for objOne in objHost.objPeople.everyone()
            if not objOne.strCustomer
        ],
        "servers": _servers(objHost),
        "roles": [
            {
                "id": objRole.strId,
                "name": objRole.strName,
                "mine": access.rights(objRole.strId, lstOwn) <= setMine,
                "rights": [access.BY_ID[strRight].strTitle for strRight in objRole.lstRights if strRight in access.BY_ID],
            }
            for objRole in access.roles(lstOwn)
        ],
    }


def add(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Adds an account and gives the invitation, once."""
    strRole = text_of(dicAsked, "role", 40)
    _within(objHost, objCaller, strRole)
    objMember, strInvite = objHost.objPeople.add(text_of(dicAsked, "name", 80), strRole)
    objHost.note(objCaller, f"{objMember.strName} was invited to the control panel", objHost.role_name(strRole))
    return {"name": objMember.strName, "invite": strInvite}


def invite(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """A new invitation for somebody who lost the password or the phone."""
    objMember = _other(objHost, objCaller, dicAsked)
    strInvite = objHost.objPeople.invite_again(objMember.strId)
    objHost.note(objCaller, f"{objMember.strName} was invited again")
    return {"name": objMember.strName, "invite": strInvite}


def set_role(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Gives somebody another role."""
    objMember, strRole = _other(objHost, objCaller, dicAsked), text_of(dicAsked, "role", 40)
    _within(objHost, objCaller, strRole)
    objHost.objPeople.set_role(objMember.strId, strRole)
    objHost.note(objCaller, f"Control panel: {objMember.strName}", f"Role now: {objHost.role_name(strRole)}")


def set_servers(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Gives somebody a role on the other servers. No role means they do not see it."""
    objMember, varServers = _other(objHost, objCaller, dicAsked), dicAsked.get("servers")
    lstOwn, setKnown = objHost.objEngine.settings.objAccess.lstRoles, {dicOne["id"] for dicOne in _servers(objHost)}
    if not isinstance(varServers, dict) or not set(varServers) <= setKnown:
        raise SiteError("This server is not in the list any more.")
    # A server that is out of the list for now keeps its role.
    dicServers = {strId: strRole for strId, strRole in objMember.dicServers.items() if strId not in varServers}
    for strId, varRole in varServers.items():
        strRole = str(varRole)
        if strRole == objMember.dicServers.get(strId, ""):
            pass
        elif (
            not access.rights(strRole or objMember.dicServers[strId], lstOwn)
            <= objHost.objShares.on(objCaller.objMember, strId).setRights
        ):
            raise SiteError("That role allows more than yours.")
        if strRole:
            _known_role(objHost, strRole)
            dicServers[strId] = strRole
    objHost.objPeople.set_servers(objMember.strId, dicServers)
    objHost.note(objCaller, f"Control panel: {objMember.strName}", "Other servers changed")


def stop(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Keeps somebody out for now, or lets them in again."""
    objMember, blnStopped = _other(objHost, objCaller, dicAsked), dicAsked.get("stopped") is True
    objHost.objPeople.stop(objMember.strId, blnStopped)
    strName = objMember.strName
    objHost.note(
        objCaller,
        f"{strName} is blocked from the control panel" if blnStopped else f"{strName} may use the control panel",
    )


def ends(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Lets the access of somebody end on a day, or takes that back."""
    objMember, dblEnds = _other(objHost, objCaller, dicAsked), number_of(dicAsked, "ends", 0)
    if dblEnds and dblEnds <= time.time():
        raise SiteError("Choose a day that is still to come.")
    objHost.objPeople.ends(objMember.strId, dblEnds)
    strWords = f"Access ends: {when(dblEnds)}" if dblEnds else "Access does not end"
    objHost.note(objCaller, f"Control panel: {objMember.strName}", strWords)


def remove(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Removes an account."""
    objMember = _other(objHost, objCaller, dicAsked)
    objHost.objPeople.remove(objMember.strId)
    objHost.note(objCaller, f"{objMember.strName} was removed from the control panel")


def _leaving(objHost: Host, _strServer: str, dicAsked: Asked) -> str:
    """Whose account would go, for the second person."""
    return f"Remove the account of {objHost.objPeople.find(text_of(dicAsked, 'id', 40)).strName}"


def blocks(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> list[dict[str, Any]]:
    """The addresses that are kept out now."""
    return [
        {
            "network": objBlock.strNetwork,
            "why": objBlock.strWhy,
            "since": objBlock.dblSince,
            "until": objBlock.dblUntil,
            "by": objBlock.strBy,
        }
        for objBlock in objHost.objShield.blocks()
    ]


def block(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Keeps an address out for a number of hours."""
    objAddress = plain(text_of(dicAsked, "address", 60).strip())
    if objAddress is None:
        raise SiteError("An address looks like 203.0.113.9.")
    objGroup = group(objAddress)
    if objCaller.objAddress in objGroup or objAddress.is_loopback:
        raise SiteError("That is your own address.")
    dblHours = min(8760.0, max(1.0, number_of(dicAsked, "hours", 24)))
    objHost.do(
        objCaller,
        lambda: objHost.objShield.block(objGroup, "Blocked manually", dblHours * 3600, objCaller.objMember.strName) and None,
    )
    return {"said": f"{name(objGroup)} is blocked."}


def lift(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Lets an address in again."""
    strNetwork = text_of(dicAsked, "network", 80)
    if objHost.objShield.lift(strNetwork):
        objHost.note(objCaller, f"{strNetwork} may use the control panel again")


ROUTES = (
    Route("GET", "/api/people", everyone, "people", "people"),
    Route("POST", "/api/people/add", add, "people", "people", blnProof=True),
    Route("POST", "/api/people/invite", invite, "people", "people", blnProof=True),
    Route("POST", "/api/people/role", set_role, "people", "people", blnProof=True),
    Route("POST", "/api/people/servers", set_servers, "people", "people", blnProof=True),
    Route("POST", "/api/people/stop", stop, "people", "people", blnProof=True),
    Route("POST", "/api/people/ends", ends, "people", "people", blnProof=True),
    Route("POST", "/api/people/remove", remove, "people", "people", blnProof=True, fncSecond=_leaving),
    Route("GET", "/api/blocks", blocks, "people", "people"),
    Route("POST", "/api/blocks/add", block, "people", "people", blnProof=True),
    Route("POST", "/api/blocks/lift", lift, "people", "people", blnProof=True),
)
