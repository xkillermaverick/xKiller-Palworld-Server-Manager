"""The app's own way for shops: one short message for each thing a shop can want.

WHMCS uses it through the module in the folder ``shop/whmcs``. Any other shop can as well: ``docs/shop.md`` has examples.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from ...settings import PLAN_NAMES
from ..customers import Customer, CustomerError
from ..shop import Order, Shop
from ..signed import HEADER
from .kind import ShopKind, limits, whole


def _said(objShop: Shop, objCustomer: Customer) -> dict[str, Any]:
    """How an order is doing."""
    return {
        "order": objCustomer.strOrder,
        "name": objCustomer.strName,
        "servers": len(objCustomer.lstServers),
        "waiting": objCustomer.intWaiting,
        "paused": bool(objCustomer.pause),
        "joined": objShop.joined(objCustomer),
    }


def _link(strSite: str, strInvite: str) -> str:
    """Where the buyer goes: to an invitation, or to the sign-in page once there is a password."""
    return f"{strSite}/control#invite={strInvite}" if strInvite else f"{strSite}/control"


def _create(objShop: Shop, dicSaid: dict[str, Any], strSite: str) -> dict[str, Any]:
    """A new order."""
    objCustomer, strInvite = objShop.create(
        Order(
            _order(dicSaid),
            str(dicSaid.get("name", ""))[:200],
            whole(dicSaid.get("servers"), 1),
            whole(dicSaid.get("players"), 32),
            whole(dicSaid.get("people"), 5),
            float(whole(dicSaid.get("until"), 0)),
            dicLimits=limits(dicSaid),
            strEmail=str(dicSaid.get("email", "")).strip(),
        )
    )
    return _said(objShop, objCustomer) | {"link": _link(strSite, strInvite)}


def _open(objShop: Shop, dicSaid: dict[str, Any], strSite: str) -> dict[str, Any]:
    """The buyer wants to go to the control panel."""
    objCustomer = objShop.look(_order(dicSaid))
    return _said(objShop, objCustomer) | {"link": _link(strSite, objShop.invite(objCustomer))}


def _change(objShop: Shop, dicSaid: dict[str, Any], _strSite: str) -> dict[str, Any]:
    """Another plan. What the message leaves out stays as it is."""
    dicNames = {"servers": "intServers", "players": "intPlayers", "people": "intPeople"} | PLAN_NAMES
    dicWith: dict[str, Any] = {}
    for strName, strField in dicNames.items():
        if strName in dicSaid:
            dicWith[strField] = whole(dicSaid[strName], 0)
    if "until" in dicSaid:
        dicWith["dblUntil"] = float(whole(dicSaid["until"], 0))
    return _said(objShop, objShop.change(_order(dicSaid), **dicWith))


def _pause(objShop: Shop, dicSaid: dict[str, Any], _strSite: str) -> dict[str, Any]:
    """Not paid."""
    return _said(objShop, objShop.pause(_order(dicSaid), str(dicSaid.get("why", ""))[:200]))


def _resume(objShop: Shop, dicSaid: dict[str, Any], _strSite: str) -> dict[str, Any]:
    """Paid again."""
    return _said(objShop, objShop.resume(_order(dicSaid)))


def _remove(objShop: Shop, dicSaid: dict[str, Any], _strSite: str) -> dict[str, Any]:
    """The contract is over. Asking twice is fine."""
    strOrder = _order(dicSaid)
    if not objShop.objBook.ended(strOrder):
        objShop.remove(strOrder)
    return {"order": strOrder, "removed": True}


def _look(objShop: Shop, dicSaid: dict[str, Any], _strSite: str) -> dict[str, Any]:
    """How an order is doing."""
    return _said(objShop, objShop.look(_order(dicSaid)))


def _test(_objShop: Shop, _dicSaid: dict[str, Any], _strSite: str) -> dict[str, Any]:
    """Only says that the key is right."""
    return {"ready": True}


def _order(dicSaid: dict[str, Any]) -> str:
    """The number of the order."""
    strOrder = str(dicSaid.get("order", "")).strip()
    if not 0 < len(strOrder) <= 100:
        raise CustomerError("The order has no number.")
    return strOrder


_WAYS: dict[str, Callable[[Shop, dict[str, Any], str], dict[str, Any]]] = {
    "create": _create,
    "open": _open,
    "change": _change,
    "pause": _pause,
    "resume": _resume,
    "remove": _remove,
    "look": _look,
    "test": _test,
}


def do(objShop: Shop, dicSaid: dict[str, Any], strSite: str) -> dict[str, Any]:
    """Does what a message asks for."""
    fncWay = _WAYS.get(str(dicSaid.get("do", "")))
    if fncWay is None:
        raise CustomerError("That was not understood.")
    return fncWay(objShop, dicSaid, strSite)


KIND = ShopKind("order", "WHMCS and others", HEADER, do)
