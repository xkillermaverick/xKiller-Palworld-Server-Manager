"""Somebody's own account: the password, two-step sign-in, and where they are signed in."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ... import brand
from .. import codes, company, people
from ..people import SiteError
from . import Asked, Route, for_every_server, license, text_of

if TYPE_CHECKING:
    from ..host import Caller, Host


def me(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Who is signed in, and what they may do."""
    objMember = objCaller.objMember
    blnMissing = (
        objHost.options.strTwoStep == "needed"
        and not objMember.two_step
        and not objCaller.objVisit.blnCompany
        and not (objCaller.linked or objCaller.here or objCaller.looking)
    )
    lstPlugins = [
        {
            "id": objPlugin.strId,
            "name": objPlugin.strName,
            "icon": objPlugin.strIcon,
            "page": objPlugin.strPage,
            "rights": [strRight for strRight in objPlugin.lstRights if objCaller.objPerson.may(strRight)],
        }
        for objPlugin in (objHost.objPlugins.all() if not objMember.strCustomer else ())
        if f"plugin:{objPlugin.strId}" not in objHost.options.lstHidden
    ]
    lstServers = [] if blnMissing or objCaller.linked else objHost.objShares.rows(objMember)
    return {
        # This manager understands a note that says for whom another one asks.
        "as": 1,
        "name": objMember.strName,
        # Another manager has a key and no password, so there is nothing to change about its account.
        "linked": objCaller.linked,
        "here": objCaller.here,
        "server": objHost.title,
        "role": objHost.role_name(objMember.strRole),
        "rights": sorted(objCaller.objPerson.setRights),
        "pages": [] if blnMissing else objHost.pages(objCaller.objPerson),
        "closed": {} if blnMissing else objHost.closed(),
        "plugins": [] if blnMissing else lstPlugins,
        "servers": lstServers,
        # What a page asks the chosen server for, instead of this one.
        "passes": sorted({objRoute.strPath for objRoute in for_every_server()}) if lstServers else [],
        "customer": bool(objMember.strCustomer),
        # One of the owner's people sees what this customer sees.
        "looking": objCaller.looking,
        "links": [] if blnMissing else brand.links(objHost.objEngine),
        "home": objHost.options.blnWebsite,
        # Who looks after this app can give it another name and logo.
        "brand": not (blnMissing or objCaller.linked or objCaller.looking or objMember.strCustomer)
        and objCaller.objPerson.may("people"),
        "friends": not blnMissing and not objCaller.looking and objHost.objShares.may_invite(objMember),
        "two_step": objMember.two_step,
        "needs_two_step": blnMissing,
        # The company's own sign-in: what it is called, and if this account is connected with it.
        "company": {"name": objHost.objCompany.name, "on": bool(objMember.strCompany), "only": not objMember.strProof}
        if objHost.objCompany.on and not (objMember.strCustomer or objCaller.linked or objCaller.here)
        else None,
        "spares": len(objMember.lstSpares),
        "upload": objHost.options.blnUpload,
        "remove": objHost.options.blnRemove,
        "second": objHost.options.blnSecond,
        "largest": objHost.options.intFileMb,
        **objHost.scenery(),
        "license": None if blnMissing else license.to_read(objHost, objCaller),
    }


def visits(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> list[dict[str, Any]]:
    """Every browser that is signed in to this account."""
    return [
        {
            "id": objVisit.strMark[:16],
            "browser": objVisit.strBrowser,
            "address": objVisit.strAddress,
            "began": objVisit.dblBegan,
            "seen": objVisit.dblSeen,
            "here": objVisit.strMark == objCaller.objVisit.strMark,
        }
        for objVisit in objHost.objPeople.visits(objCaller.objMember.strId)
    ]


def end_visit(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Signs one browser out, or all others."""
    strId = text_of(dicAsked, "id", 16)
    if not strId:
        objHost.objPeople.end_others(objCaller.objMember.strId, objCaller.objVisit.strMark)
        return
    for objVisit in objHost.objPeople.visits(objCaller.objMember.strId):
        if objVisit.strMark[:16] == strId:
            objHost.objPeople.sign_out(objVisit.strMark)


def change_password(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Changes the password. A wrong one counts like a wrong sign-in."""
    objMember = objCaller.objMember
    strOld, strNew = text_of(dicAsked, "old", people.LONGEST + 1), text_of(dicAsked, "new", people.LONGEST + 1)
    if not people.is_right(objMember.strProof, strOld):
        objHost.objShield.wrong(objCaller.objAddress, objMember.strName)
        raise SiteError("The current password is not right.")
    objHost.objPeople.change_password(objMember.strId, strOld, strNew, objCaller.objVisit.strMark)
    objHost.note(objCaller, f"{objMember.strName} changed their password for the control panel")


def begin_two_step(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> dict[str, str]:
    """A new key for an authenticator app."""
    strKey = objHost.objPeople.begin_two_step(objCaller.objMember.strId)
    strAddress = codes.address(strKey, objCaller.objMember.strName, objHost.sign)
    return {"key": strKey, "address": strAddress, "picture": codes.square(strAddress)}


def confirm_two_step(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, list[str]]:
    """The first code from the phone. Gives the spare codes."""
    lstSpares = objHost.objPeople.confirm_two_step(objCaller.objMember.strId, text_of(dicAsked, "code", 20))
    objHost.note(objCaller, f"{objCaller.objMember.strName} turned two-step sign-in on")
    return {"spares": lstSpares}


def end_two_step(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> None:
    """Turns two-step sign-in off."""
    if objHost.options.strTwoStep == "needed":
        raise SiteError("This site needs two-step sign-in, so it stays on.")
    objHost.objPeople.end_two_step(objCaller.objMember.strId)
    objHost.note(objCaller, f"{objCaller.objMember.strName} turned two-step sign-in off")


def connect(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> dict[str, str]:
    """Gives the address where this account is connected with the one at the company."""
    if objCaller.objMember.strCustomer or not objHost.objCompany.on:
        raise SiteError("There is no company sign-in here.")
    return {"address": f"{company.PLACE}?connect={objHost.objCompany.connecting(objCaller.objMember.strId)}"}


def disconnect(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> None:
    """Ends that. The password still works."""
    objHost.objPeople.connect(objCaller.objMember.strId, "")
    objHost.note(objCaller, f"{objCaller.objMember.strName} signs in with the password only")


ROUTES = (
    Route("GET", "/api/me", me),
    Route("GET", "/api/me/visits", visits),
    Route("POST", "/api/me/visits/end", end_visit),
    Route("POST", "/api/me/password", change_password),
    Route("POST", "/api/me/two-step/begin", begin_two_step, blnProof=True),
    Route("POST", "/api/me/two-step/confirm", confirm_two_step, blnProof=True),
    Route("POST", "/api/me/two-step/end", end_two_step, blnProof=True),
    Route("POST", "/api/me/company", connect, blnProof=True),
    Route("POST", "/api/me/company/end", disconnect, blnProof=True),
)
