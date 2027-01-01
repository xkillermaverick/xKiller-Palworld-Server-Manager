"""What only a linked manager can ask for: the speed of the server, and whole mods to take along."""

from __future__ import annotations

import secrets
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ... import mods
from ...access import NotAllowed
from ...events import Kind
from ...modstore import packing
from ...modstore.keeper import FILE, Origin
from ...modstore.shown import SOURCES, Shown
from ..people import SiteError
from . import Asked, Route, number_of, text_of

if TYPE_CHECKING:
    from ...layout import ServerLayout
    from ..host import Caller, Host

# Nothing else may stand as the page of a mod, because people click on it.
SITES = ("https://www.nexusmods.com/", "https://thunderstore.io/")


def _only_linked(objCaller: Caller) -> None:
    """Customers and players get neither the files of a mod nor the speed, whatever else they may do."""
    if not objCaller.linked:
        raise NotAllowed("Only a linked manager can do this.")


def _layout(objHost: Host) -> ServerLayout:
    """The folders of the server on this computer."""
    if objHost.objEngine.objLayout is None or objHost.objEngine.objTuning is None:
        raise SiteError("There is no server on this computer.")
    return objHost.objEngine.objLayout


# Speed


def speed(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """The speed settings as they are after the next restart."""
    _only_linked(objCaller)
    _layout(objHost)
    assert objHost.objEngine.objTuning is not None
    objNow = objHost.objEngine.objTuning.wanted()
    return {"rate": objNow.intTickRate, "data": objNow.blnRaisedData}


def change_speed(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Takes over the speed settings that are named."""
    _only_linked(objCaller)
    _layout(objHost)
    dicChanges: dict[str, object] = {}
    if "rate" in dicAsked:
        dicChanges["intTickRate"] = int(number_of(dicAsked, "rate"))
    if "data" in dicAsked:
        dicChanges["blnRaisedData"] = dicAsked["data"] is True
    try:
        blnNow = objHost.do(objCaller, lambda: objHost.objEngine.change_tuning(dicChanges))
    except ValueError as excError:
        raise SiteError(str(excError)) from excError
    return {"said": "Saved." if blnNow else "Saved. It counts after the next restart."}


# Mods


def _all(objHost: Host) -> list[Shown]:
    """The mods that can be taken along, each package once."""
    _layout(objHost)
    return [objShown for objShown in objHost.objEngine.shown_mods() if packing.can_go(objShown)]


def _one(objHost: Host, dicAsked: Asked) -> Shown:
    """One of them, by its mark."""
    strId = text_of(dicAsked, "id")
    for objShown in _all(objHost):
        if objShown.strMark == strId:
            return objShown
    raise SiteError("That mod is not there any more.")


def list_packages(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Every mod with what is needed to compare it with the one on another server."""
    _only_linked(objCaller)
    objLayout = _layout(objHost)
    return {
        "allowed": mods.mods_allowed(objLayout),
        "mods": [
            {
                "id": objShown.strMark,
                "name": objShown.strName,
                "parts": packing.parts(objShown),
                "version": objShown.strVersion,
                "size": packing.size(objLayout, objShown),
                "on": objShown.on,
                "origin": {
                    "source": objKept.strSource,
                    "mod": objKept.strMod,
                    "file": objKept.strFile,
                    "version": objKept.strVersion,
                    "author": objKept.strAuthor,
                    "page": objKept.strPage,
                }
                if (objKept := objShown.objKept) is not None
                else {},
            }
            for objShown in _all(objHost)
        ],
    }


def package(objHost: Host, objCaller: Caller, dicAsked: Asked) -> Path:
    """A whole mod as one file."""
    _only_linked(objCaller)
    objShown = _one(objHost, dicAsked)
    objHost.note(objCaller, "A mod was copied to another server", objShown.strName, Kind.NOTE)
    return packing.pack(_layout(objHost), objShown, objHost.pthArriving / f"mod-{secrets.token_hex(8)}.zip")


def switch_package(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Turns everything of a mod on or off."""
    _only_linked(objCaller)
    objShown, blnOn = _one(objHost, dicAsked), dicAsked.get("on") is True
    try:
        objHost.objEngine.switch_mod(objShown, blnOn)
    except ValueError as excError:
        raise SiteError(str(excError)) from excError
    objHost.note(objCaller, f"{objShown.strName} was turned {'on' if blnOn else 'off'}", strKind=Kind.SETTING)
    return {"said": "Saved. It counts after the next restart."}


def origin(objCaller: Caller, dicAsked: Asked, strName: str) -> Origin:
    """Where an uploaded mod comes from. Another manager knows that, so updates are found on this server too."""
    strSource = text_of(dicAsked, "source", 20)
    if not objCaller.linked or strSource not in SOURCES or strSource == FILE:
        return Origin(strName, strVersion=text_of(dicAsked, "version", 60) if objCaller.linked else "")
    strPage = text_of(dicAsked, "page", 300)
    return Origin(
        strName,
        strSource,
        text_of(dicAsked, "mod", 120),
        text_of(dicAsked, "file", 200),
        text_of(dicAsked, "version", 60),
        text_of(dicAsked, "author", 100),
        strPage if strPage.startswith(SITES) else "",
    )


ROUTES = (
    Route("GET", "/api/link/speed", speed, "settings", "world"),
    Route("POST", "/api/link/speed", change_speed, "settings", "world"),
    Route("GET", "/api/link/mods", list_packages, "mods", "mods"),
    Route("POST", "/api/link/mods", switch_package, "mods", "mods"),
    Route("GET", "/api/link/mods/file", package, "mods", "mods"),
)
