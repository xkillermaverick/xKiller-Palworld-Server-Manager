"""The part of the Customers page that is about the owner's shop."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ...business import signed
from ...business.customers import CustomerError
from ...business.shop import Shop
from ...business.shops import KINDS, secret_name
from ..people import SiteError
from . import Asked, Route, text_of

if TYPE_CHECKING:
    from ..host import Caller, Host


def rows(objHost: Host) -> list[dict[str, Any]]:
    """Every kind of shop, and how it is doing."""
    objRules = objHost.objDesk.book.rules()
    lstAll = []
    for objKind in KINDS.values():
        objHeard = objHost.dicHeard.get(objKind.strId)
        lstAll.append(
            {
                "id": objKind.strId,
                "name": objKind.strName,
                "ours": objKind.blnOurs,
                "on": objKind.strId in objRules.lstShops,
                "key": objHost.objEngine.objSecrets.has(secret_name(objKind.strId)),
                "heard": objHeard.dblAt if objHeard else 0,
                "problem": objHeard.strProblem if objHeard else "",
            }
        )
    return lstAll


def ready(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Chooses the servers that the shop hands out. Whoever waits already gets one at once."""
    varServers = dicAsked.get("servers")
    if not isinstance(varServers, list) or len(varServers) > 500:
        raise SiteError("Choose the servers again.")
    lstReady = [str(varOne)[:120] for varOne in varServers]
    if not set(lstReady) <= {dicOne["id"] for dicOne in objHost.objDesk.servers()}:
        raise CustomerError("This server is not in the list any more.")
    objHost.objDesk.book.set_rules(lstReady=lstReady)
    objHost.note(objCaller, "The servers for the shop were changed")
    Shop(objHost).hand_out()


def _kind(dicAsked: Asked) -> str:
    """Which shop is meant."""
    strId = text_of(dicAsked, "id", 20)
    if strId not in KINDS:
        raise SiteError("That was not understood.")
    return strId


def switch(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Turns a kind of shop on or off. The key stays, so that turning it on again needs no new set-up."""
    strId, objBook = _kind(dicAsked), objHost.objDesk.book
    blnOn = dicAsked.get("on") is True
    if blnOn and not objHost.objEngine.objSecrets.has(secret_name(strId)):
        raise SiteError("The key is missing.")
    lstShops = [strOne for strOne in objBook.rules().lstShops if strOne != strId]
    objBook.set_rules(lstShops=[*lstShops, strId] if blnOn else lstShops)
    objHost.note(objCaller, f"{KINDS[strId].strName}: {'on' if blnOn else 'off'}")


def key(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Keeps the key of a shop, or makes one. One made here is shown a single time."""
    strId = _kind(dicAsked)
    objKind = KINDS[strId]
    strSecret = signed.new_secret() if objKind.blnOurs else text_of(dicAsked, "key", 200).strip()
    if not signed.fits(strSecret):
        raise SiteError("This is not a signing secret.")
    objHost.objEngine.objSecrets.set(secret_name(strId), strSecret)
    objHost.dicHeard.pop(strId, None)
    objHost.note(objCaller, f"New key: {objKind.strName}")
    return {"key": strSecret} if objKind.blnOurs else {}


ROUTES = (
    Route("POST", "/api/shop/ready", ready, "people", "customers", blnProof=True),
    Route("POST", "/api/shop/switch", switch, "people", "customers", blnProof=True),
    Route("POST", "/api/shop/key", key, "people", "customers", blnProof=True),
)
