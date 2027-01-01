"""What the page maker asks for: the draft, its look, uploaded files, earlier versions and ready-made websites."""

from __future__ import annotations

import secrets
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ... import access, brand, catalog, colors, themefile
from ...events import Kind
from ...paths import asset
from ..design import bundle, check, elements, looks, seen, starts
from ..design.seen import Guest
from . import Asked, Route, text_of
from .world import CLOSED

if TYPE_CHECKING:
    from ..host import Caller, Host

RIGHT = "design"


def _row(objHost: Host, dicDraft: Mapping[str, Any]) -> dict[str, Any]:
    """A draft for the page maker."""
    return {**dicDraft, "changed": objHost.objDesign.changed}


def about(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """The website in a few numbers, for its page in the control panel."""
    dicLive = objHost.objDesign.live
    return {
        "on": objHost.options.blnWebsite,
        "address": objHost.address(),
        "title": dicLive["design"]["top"]["name"] or objHost.title,
        "pages": len(dicLive["design"]["pages"]),
        "at": dicLive["at"] if dicLive["by"] else 0,
        "by": dicLive["by"],
        "changed": objHost.objDesign.changed,
        "found": dicLive["design"]["found"],
        "versions": objHost.objDesign.versions(),
        "starts": [{"id": strId, "title": strTitle} for strId, strTitle, _fncMake in starts.STARTS],
    }


def switch(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Turns the website on or off. The control panel stays where it is."""
    objHost.options.blnWebsite = dicAsked.get("on") is True
    objHost.objEngine.save_settings()
    objHost.note(objCaller, f"The website was turned {'on' if objHost.options.blnWebsite else 'off'}", strKind=Kind.NOTE)


def everything(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """All that the page maker needs when it opens."""
    lstThemes, _dicProblems = themefile.available(objHost.objEngine.objPaths.themes)
    lstRoles = access.roles(objHost.objEngine.settings.objAccess.lstRoles)
    return {
        "draft": _row(objHost, objHost.objDesign.draft()),
        "elements": elements.listed(),
        "files": objHost.objDesign.files(),
        "roles": [{"id": objRole.strId, "title": objRole.strName} for objRole in lstRoles],
        "themes": [[objTheme.strId, objTheme.strName] for objTheme in lstThemes],
        "accents": [[strId, strName, strColor] for strId, (strName, strColor) in colors.ACCENTS.items()],
        "icons": sorted(pthIcon.stem for pthIcon in asset("icons").glob("*.svg")),
        "settings": [[objOne.strKey, objOne.strLabel] for objOne in catalog.SETTINGS if objOne.strKey not in CLOSED],
        "starts": [{"id": strId, "title": strTitle} for strId, strTitle, _fncMake in starts.STARTS],
        "name": objHost.title,
        # What the loading screen says, unless it may say something else.
        "loading": "" if brand.works(objHost.objEngine) else brand.CLAN,
        **objHost.scenery(),
    }


def start(_objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """A ready-made website. Nothing changes before the page maker saves it."""
    for strId, _strTitle, fncMake in starts.STARTS:
        if strId == dicAsked.get("id"):
            return check.design(fncMake())
    return check.design(starts.first())


def save(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """Keeps the draft. Visitors see nothing of it yet."""
    dicRow = objHost.objDesign.save(dicAsked.get("design"), text_of(dicAsked, "before"), objCaller.objMember.strName)
    return {"stamp": dicRow["stamp"]}


def drop(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Throws the draft away and goes back to what visitors see."""
    objHost.objDesign.drop()
    return _row(objHost, objHost.objDesign.draft())


def publish(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Shows the draft to visitors."""
    dicLive = objHost.objDesign.publish(objCaller.objMember.strName)
    objHost.note(objCaller, "The website was published", strKind=Kind.NOTE)
    return {"stamp": dicLive["stamp"], "said": "The website is published."}


def version(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """An earlier version, for the page maker to open."""
    return objHost.objDesign.version(text_of(dicAsked, "id", 60))["design"]


def preview(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """How a design looks and what its live elements show, exactly as visitors would get it."""
    dicDesign = check.design(dicAsked.get("design"))
    objGuest = Guest(objCaller.objMember.strName, objCaller.objMember.strRole, blnAll=True)
    dicPage = seen.page_of(dicDesign, text_of(dicAsked, "page", 80), objGuest)
    objValues = objHost.objValues
    return {
        "sheet": looks.sheet(dicDesign["look"], objHost.colors(dicDesign["look"])),
        "values": objValues.of_page(dicPage) if dicPage and objValues else {},
    }


def files(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> list[dict[str, Any]]:
    """Every uploaded file."""
    return objHost.objDesign.files()


def forget(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Deletes an uploaded file."""
    strName = objHost.objDesign.forget(text_of(dicAsked, "id", 60))
    objHost.note(objCaller, f"{strName} was deleted from the website", strKind=Kind.NOTE)


def packed(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> Path:
    """The whole website in one file."""
    return bundle.pack(objHost.objDesign, objHost.pthArriving / f"website-{secrets.token_hex(4)}.zip")


def end_upload(objHost: Host, objCaller: Caller, pthFile: Path, strName: str, *, blnSite: bool) -> dict[str, Any]:
    """Takes in a picture, a video or a file for the website, or a whole website. The scanner looked at it before."""
    if blnSite:
        return {"design": bundle.unpack(objHost.objDesign, pthFile, objHost.pthArriving), "files": objHost.objDesign.files()}
    dicTaken = objHost.objDesign.take(pthFile, strName, blnAny=True)
    objHost.note(objCaller, f"{dicTaken['name']} was uploaded to the website", strKind=Kind.NOTE)
    return dicTaken


def _route(strWay: str, strPath: str, fncAnswer: Callable[..., Any]) -> Route:
    """A route of the page maker."""
    return Route(strWay, f"/api/design{strPath}", fncAnswer, RIGHT, "website")


ROUTES = (
    _route("GET", "", everything),
    _route("GET", "/about", about),
    _route("GET", "/start", start),
    _route("GET", "/version", version),
    _route("GET", "/files", files),
    _route("GET", "/packed", packed),
    _route("POST", "/switch", switch),
    _route("POST", "/preview", preview),
    _route("POST", "/save", save),
    _route("POST", "/drop", drop),
    _route("POST", "/publish", publish),
    _route("POST", "/forget", forget),
)
