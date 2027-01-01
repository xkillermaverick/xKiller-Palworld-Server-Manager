"""The page where the owner manages customers."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ... import commercial
from ...business.mail import LETTERS, Mail
from ...settings import PLAN_NAMES
from ..people import SiteError
from . import END_LOOK, Asked, Route, number_of, shop, text_of

if TYPE_CHECKING:
    from ..host import Caller, Host


def _plan(dicAsked: Asked) -> dict[str, Any]:
    """What a page sent about a plan."""
    varServers = dicAsked.get("servers")
    if not isinstance(varServers, list) or len(varServers) > 200:
        raise SiteError("Choose the servers again.")
    return {
        "lstServers": [str(varOne)[:120] for varOne in varServers],
        "intPlayers": int(number_of(dicAsked, "players")),
        "intPeople": int(number_of(dicAsked, "people")),
        **{strField: int(number_of(dicAsked, strName)) for strName, strField in PLAN_NAMES.items()},
        "dblUntil": number_of(dicAsked, "until"),
        "strEmail": text_of(dicAsked, "email", 254),
    }


def _id(dicAsked: Asked) -> str:
    """Which customer is meant."""
    return text_of(dicAsked, "id", 40)


def _mail(objHost: Host) -> Mail:
    """What writes to customers."""
    objRenting = objHost.objEngine.objFeatures.get("customers")
    if objRenting is None:
        raise SiteError("Turn on Customers in the app first.")
    return objRenting.objMail


def _letters(objHost: Host) -> dict[str, Any]:
    """Every kind of email with its words."""
    objMail, lstAll = _mail(objHost), []
    for strKind, objLetter in LETTERS.items():
        strSubject, strText, blnOwn = objMail.words(strKind)
        lstAll.append(
            {
                "id": strKind,
                "title": objLetter.strTitle,
                "subject": strSubject,
                "text": strText,
                "own": blnOwn,
                "gaps": [f"{{{strGap}}}" for strGap in objLetter.tupGaps],
            }
        )
    return {"on": objHost.objDesk.book.mail().blnOn, "ready": objMail.ready, "letters": lstAll}


def turn_mail(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Turns the emails on or off."""
    blnOn = dicAsked.get("on") is True
    objHost.objDesk.book.set_mail(blnOn=blnOn)
    objHost.note(objCaller, "Emails to customers are on" if blnOn else "Emails to customers are off")


def set_letter(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Keeps the owner's own words for a kind of email. Empty ones bring the usual words back."""
    strKind = text_of(dicAsked, "id", 20)
    _mail(objHost).set_words(strKind, text_of(dicAsked, "subject", 1000), text_of(dicAsked, "text", 10000))
    objHost.note(objCaller, f"Email to customers changed: {LETTERS[strKind].strTitle}")


def everyone(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Every customer, and the servers there are."""
    return {
        "customers": objHost.objDesk.rows(),
        "servers": objHost.objDesk.servers(),
        "ready": objHost.objDesk.book.rules().lstReady,
        "fetch": objHost.objDesk.book.rules().intFetchDays,
        "shops": shop.rows(objHost),
        "mail": _letters(objHost),
        # The moment all of this stops, when there is no commercial license.
        "ends": commercial.grace_ends(objHost.objEngine) if commercial.left(objHost.objEngine) is not None else 0,
    }


def add(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """Takes a customer on, and gives the invitation, once."""
    objCustomer, strInvite = objHost.objDesk.take_on(text_of(dicAsked, "name", 80), **_plan(dicAsked))
    objHost.note(objCaller, f"New customer: {objCustomer.strName}")
    blnSent = objHost.objDesk.book.mail().blnOn and bool(objCustomer.strEmail)
    return {"name": objCustomer.strName, "invite": strInvite, "sent": blnSent}


def change(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Changes a plan."""
    objCustomer = objHost.objDesk.change(_id(dicAsked), **_plan(dicAsked))
    objHost.note(objCaller, f"Plan changed: {objCustomer.strName}")


def pause(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Pauses the servers of a customer, or ends that."""
    if dicAsked.get("paused") is True:
        objCustomer = objHost.objDesk.pause(_id(dicAsked), text_of(dicAsked, "why", 200))
        objHost.note(objCaller, f"Customer paused: {objCustomer.strName}", objCustomer.strWhy)
        return
    objCustomer = objHost.objDesk.resume(_id(dicAsked))
    objHost.note(objCaller, f"Customer resumed: {objCustomer.strName}")


def invite(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """A new invitation for a customer."""
    objCustomer, strInvite = objHost.objDesk.invite(_id(dicAsked))
    objHost.note(objCaller, f"{objCustomer.strName} was invited again")
    blnSent = objHost.objDesk.write("password", objCustomer, strInvite)
    return {"name": objCustomer.strName, "invite": strInvite, "sent": blnSent}


def remove(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Lets a customer go."""
    objCustomer = objHost.objDesk.remove(_id(dicAsked))
    objHost.note(objCaller, f"Customer removed: {objCustomer.strName}")


def fetching(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Chooses how long a customer can still download the world after the end."""
    intDays = int(number_of(dicAsked, "days"))
    objHost.objDesk.book.set_rules(intFetchDays=intDays)
    objHost.note(objCaller, "Customers changed", f"Days to download the world after the end: {intDays}")


def look(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Shows the site the way a customer sees it, in this browser only. Nothing can be changed meanwhile."""
    objCustomer, objAccount = objHost.objDesk.book.find(_id(dicAsked)), objHost.objDesk.account(_id(dicAsked))
    if objAccount is None or objCaller.linked:
        raise SiteError("There is no such account any more.")
    objHost.note(objCaller, f"Looked at the control panel as {objCustomer.strName}")
    objCaller.objVisit.strAs = objAccount.strId


def end_look(_objHost: Host, objCaller: Caller, _dicAsked: Asked) -> None:
    """Back to the own view."""
    objCaller.objVisit.strAs = ""


def _leaving(objHost: Host, _strServer: str, dicAsked: Asked) -> str:
    """Who would be let go, for the second person."""
    return f"Remove the customer {objHost.objDesk.book.find(_id(dicAsked)).strName}"


ROUTES = (
    Route("GET", "/api/customers", everyone, "people", "customers"),
    Route("POST", "/api/customers/add", add, "people", "customers", blnProof=True),
    Route("POST", "/api/customers/change", change, "people", "customers", blnProof=True),
    Route("POST", "/api/customers/pause", pause, "people", "customers", blnProof=True),
    Route("POST", "/api/customers/invite", invite, "people", "customers", blnProof=True),
    Route("POST", "/api/customers/fetch", fetching, "people", "customers"),
    Route("POST", "/api/customers/mail", turn_mail, "people", "customers"),
    Route("POST", "/api/customers/letter", set_letter, "people", "customers"),
    Route("POST", "/api/customers/look", look, "people", "customers"),
    Route("POST", END_LOOK, end_look),
    Route("POST", "/api/customers/remove", remove, "people", "customers", blnProof=True, fncSecond=_leaving),
)
