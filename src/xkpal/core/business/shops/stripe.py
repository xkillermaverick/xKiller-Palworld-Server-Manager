"""Orders straight from Stripe, without a shop in between.

The owner makes a payment link at Stripe and writes the plan into its metadata: ``servers``, ``players``, ``people``, and
``days`` for something that is paid once. Links without ``servers`` are about other things and left alone.
"""

from __future__ import annotations

from typing import Any

from ...events import Level
from ..customers import CustomerError
from ..shop import ENDED, NOT_PAID, Order, Shop
from ..signed import STRIPE_HEADER
from .kind import ShopKind, limits, whole

_DAY = 86400.0
_PAID = ("paid", "no_payment_required")
# Stripe tries again for some days before it gives up. Until then nobody loses their server over a card that expired.
_GIVEN_UP = {"unpaid", "paused", "incomplete_expired"}


def _dict(varValue: object) -> dict[str, Any]:
    """A part of a message that should have parts itself."""
    return varValue if isinstance(varValue, dict) else {}


def _id(varValue: object) -> str:
    """The number of something, which comes alone or with everything about it."""
    return str(_dict(varValue).get("id", "") if isinstance(varValue, dict) else varValue or "")[:255]


def _bought(objShop: Shop, dicWhat: dict[str, Any], dblAt: float) -> None:
    """Somebody finished a checkout."""
    dicPlan = _dict(dicWhat.get("metadata"))
    if "servers" not in dicPlan or dicWhat.get("payment_status") not in _PAID:
        return
    dicBuyer, strSession = _dict(dicWhat.get("customer_details")), _id(dicWhat.get("id"))
    strOrder, intDays = _id(dicWhat.get("subscription")) or strSession, whole(dicPlan.get("days"), 0)
    if objShop.objBook.ended(strOrder):
        return
    strName = str(dicBuyer.get("name") or "").strip() or str(dicBuyer.get("email") or "").partition("@")[0]
    objShop.create(
        Order(
            strOrder,
            strName,
            whole(dicPlan["servers"], 1),
            whole(dicPlan.get("players"), 32),
            whole(dicPlan.get("people"), 5),
            dblAt + intDays * _DAY if intDays > 0 else 0.0,
            strSession,
            dblAt,
            limits(dicPlan),
            str(dicBuyer.get("email") or "").strip(),
        )
    )


def _subscription_of(dicInvoice: dict[str, Any]) -> str:
    """The subscription of an invoice. Stripe moved it in 2025, and both places are still in use."""
    dicParent = _dict(_dict(dicInvoice.get("parent")).get("subscription_details"))
    return _id(dicParent.get("subscription")) or _id(dicInvoice.get("subscription"))


def _paid(objShop: Shop, dicWhat: dict[str, Any], dblAt: float) -> None:
    """An invoice was paid."""
    strOrder = _subscription_of(dicWhat)
    if strOrder and objShop.objBook.ordered(strOrder):
        objShop.resume(strOrder, dblAt)


def _failed(objShop: Shop, dicWhat: dict[str, Any], dblAt: float) -> None:
    """A payment did not work. Without another try coming, that is the end of the patience."""
    strOrder = _subscription_of(dicWhat)
    objCustomer = objShop.objBook.ordered(strOrder) if strOrder else None
    if objCustomer is None:
        return
    # A bill that is sent by mail has no next try either. There the state of the subscription says when it is too late.
    if dicWhat.get("next_payment_attempt") or dicWhat.get("collection_method") == "send_invoice":
        objShop.tell(f"{objCustomer.strName} could not be charged", "Nothing is paused yet.", Level.WARNING)
    else:
        objShop.pause(strOrder, NOT_PAID, dblAt)


def _changed(objShop: Shop, dicWhat: dict[str, Any], dblAt: float) -> None:
    """A subscription has another state."""
    strOrder, strState = _id(dicWhat.get("id")), dicWhat.get("status")
    if not objShop.objBook.ordered(strOrder):
        return
    if strState in _GIVEN_UP:
        objShop.pause(strOrder, NOT_PAID, dblAt)
    elif strState in ("active", "trialing"):
        objShop.resume(strOrder, dblAt)


def _over(objShop: Shop, dicWhat: dict[str, Any], _dblAt: float) -> None:
    """A subscription ended. The servers close, and the owner decides when the customer is removed.

    Nothing comes after the end, so this counts even when another message overtook it.
    """
    strOrder = _id(dicWhat.get("id"))
    if objShop.objBook.ordered(strOrder):
        objShop.pause(strOrder, ENDED)
    objShop.objBook.end(strOrder)


_WAYS = {
    "checkout.session.completed": _bought,
    "checkout.session.async_payment_succeeded": _bought,
    "invoice.paid": _paid,
    "invoice.payment_failed": _failed,
    "customer.subscription.updated": _changed,
    "customer.subscription.deleted": _over,
}


def do(objShop: Shop, dicSaid: dict[str, Any], _strSite: str) -> dict[str, Any]:
    """Does what an event means. Events about other things are answered as well, or Stripe would send them again."""
    if dicSaid.get("object") != "event":
        raise CustomerError("Choose Snapshot as the payload in Stripe.")
    if fncWay := _WAYS.get(str(dicSaid.get("type", ""))):
        fncWay(objShop, _dict(_dict(dicSaid.get("data")).get("object")), float(whole(dicSaid.get("created"), 0)))
    return {"received": True}


KIND = ShopKind("stripe", "Stripe", STRIPE_HEADER, do, blnOnce=False, blnOurs=False)
