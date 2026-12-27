"""The other managers that are linked to this one, for whoever may manage people here."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..managers import Manager
from ..people import SiteError
from . import Asked, Route, text_of

if TYPE_CHECKING:
    from ..host import Caller, Host


def _other(objHost: Host, objCaller: Caller, dicAsked: Asked) -> Manager:
    """The manager that is meant. None can end itself here, or one that may do more."""
    objManager = objHost.objManagers.find(text_of(dicAsked, "id", 40))
    if not objHost.person(objManager).setRights <= objCaller.objPerson.setRights:
        raise SiteError(f"{objManager.strName} may do more than you, so you cannot change it.")
    return objManager


def everyone(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> list[dict[str, Any]]:
    """Every linked manager."""
    if not objHost.options.blnManagers:
        return []
    return [
        {
            "id": objOne.strId,
            "name": objOne.strName,
            "role_name": objHost.role_name(objOne.strRole),
            "address": objOne.strAddress,
            "seen": objOne.dblSeen,
            "stopped": objOne.blnStopped,
            "you": objOne.strId == objCaller.objMember.strId,
            "mine": objHost.person(objOne).setRights <= objCaller.objPerson.setRights,
        }
        for objOne in objHost.objManagers.everyone()
    ]


def stop(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Keeps one out for now, or lets it in again."""
    objManager, blnStopped = _other(objHost, objCaller, dicAsked), dicAsked.get("stopped") is True
    objHost.objManagers.stop(objManager.strId, blnStopped)
    if blnStopped:
        objHost.note(objCaller, f"{objManager.strName} is kept out for now")
    else:
        objHost.note(objCaller, f"{objManager.strName} may use this manager again")


def remove(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Ends a link."""
    objManager = _other(objHost, objCaller, dicAsked)
    objHost.objManagers.remove(objManager.strId)
    objHost.note(objCaller, f"{objManager.strName} is no longer linked to this manager")


def leave(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> None:
    """The other side ends the link itself. A browser has nothing to end here."""
    if objCaller.linked:
        objHost.objManagers.remove(objCaller.objMember.strId)
        objHost.note(objCaller, f"{objCaller.objMember.strName} ended its link to this manager")


ROUTES = (
    Route("POST", "/api/link/end", leave),
    Route("GET", "/api/managers", everyone, "people", "people"),
    Route("POST", "/api/managers/stop", stop, "people", "people", blnProof=True),
    Route("POST", "/api/managers/remove", remove, "people", "people", blnProof=True),
)
