"""Finding mods on the websites the owner turned on in the app, and the loaders some of them need."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ...addons import PALDEFENDER, PALSCHEMA, UE4SS, Addon
from ...download import DownloadError
from ...modstore import placing
from ...modstore.goods import SORTS, Found, ModFile, Wish
from ...modstore.judge import Fit
from ...modstore.keeper import Kept
from ..people import SiteError
from . import Asked, Route, number_of, text_of

if TYPE_CHECKING:
    from ...parts.modstore import ModStore
    from ..host import Caller, Host

ADDONS = (UE4SS, PALSCHEMA, PALDEFENDER)
_KEPT = 1000


def _store(objHost: Host) -> ModStore:
    """The part of the app that knows the websites."""
    objStore = objHost.objEngine.objFeatures.get("mod_store")
    if objStore is None:
        raise SiteError("Finding mods is turned off in the app.")
    return objStore


def _windows(objHost: Host) -> bool:
    """Says if the server is the Windows version."""
    return objHost.objEngine.objLayout is not None and objHost.objEngine.objLayout.blnWindows


def _here(lstKept: list[Kept], objFound: Found) -> str | None:
    """The file of a mod that is on the server. None when there is none."""
    return next(
        (objOne.strFile for objOne in lstKept if (objOne.strSource, objOne.strMod) == (objFound.strSource, objFound.strId)),
        None,
    )


def find(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """Looks on one website. Without one, it only says which there are."""
    objStore = objHost.objEngine.objFeatures.get("mod_store")
    lstSources = objStore.sources if objStore is not None else []
    dicAnswer: dict[str, Any] = {
        "sources": [{"id": objOne.strId, "name": objOne.strName} for objOne in lstSources],
        "sorts": list(SORTS.items()),
        "total": 0,
        "mods": [],
    }
    if objStore is None or not text_of(dicAsked, "source", 40):
        return dicAnswer
    strSort = text_of(dicAsked, "sort", 20)
    objWish = Wish(
        text_of(dicAsked, "words", 100),
        strSort=strSort if strSort in SORTS else "likes",
        intPage=max(0, min(200, int(number_of(dicAsked, "page")))),
    )
    try:
        dicAnswer["total"], lstFound = objStore.find(text_of(dicAsked, "source", 40), objWish)
    except DownloadError as excError:
        raise SiteError(str(excError)) from excError
    lstKept = objStore.kept()
    for objFound in lstFound:
        # Whoever opens one of them names it by its ID. Only what was found here before can be asked for.
        objHost.dicFoundMods.pop((objFound.strSource, objFound.strId), None)
        objHost.dicFoundMods[objFound.strSource, objFound.strId] = objFound
        dicAnswer["mods"].append(
            {
                "id": objFound.strId,
                "name": objFound.strName,
                "text": objFound.strSummary[:300],
                "author": objFound.strAuthor,
                "likes": objFound.intLikes,
                "downloads": objFound.intDownloads,
                "updated": objFound.dblUpdated,
                "here": _here(lstKept, objFound) is not None,
            }
        )
    while len(objHost.dicFoundMods) > _KEPT:
        objHost.dicFoundMods.pop(next(iter(objHost.dicFoundMods)))
    return dicAnswer


def _found(objHost: Host, dicAsked: Asked) -> Found:
    """The mod somebody means."""
    objFound = objHost.dicFoundMods.get((text_of(dicAsked, "source", 40), text_of(dicAsked, "id", 200)))
    if objFound is None:
        raise SiteError("Look for it again.")
    return objFound


def _fits(objFile: ModFile, strMod: str) -> str:
    """Why a file cannot go in a server. Empty when it can, or when nobody knows."""
    if not objFile.tupInside or placing.sort_out(list(objFile.tupInside), strMod).dicMoves:
        return ""
    return placing.refuse(objFile.tupInside)


def page(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """Everything about one mod."""
    objStore, objFound = _store(objHost), _found(objHost, dicAsked)
    try:
        objDetails = objStore.details(objFound)
    except DownloadError as excError:
        raise SiteError(str(excError)) from excError
    strHere = _here(objStore.kept(), objFound)
    return {
        "name": objFound.strName,
        "author": objFound.strAuthor,
        "text": objDetails.strText[:3000],
        "page": objFound.strPage,
        "fit": str(objFound.enmFit),
        "good": objFound.enmFit is Fit.SERVER,
        "bad": objFound.enmFit in (Fit.PLAYER, Fit.OTHER),
        "needs": [
            [objNeed.strName, objNeed.strNote] for objNeed in objDetails.lstNeeds if not placing.loader_of(objNeed.strName)
        ],
        "missing": [_addon(objHost, objAddon) for objAddon in objStore.missing(objDetails)],
        "files": [
            {
                "id": objFile.strId,
                "name": objFile.strName or objFound.strName,
                "version": objFile.strVersion,
                "size": objFile.intSize,
                "at": objFile.dblAt,
                "no": _fits(objFile, objFound.strName),
                # Without an address, a person has to get it in the browser and send it here.
                "direct": bool(objFile.strAddress),
                "page": objFile.strPage or objFound.strPage,
                "here": objFile.strId == strHere,
            }
            for objFile in objDetails.lstFiles[:30]
        ],
        "here": strHere is not None,
    }


def take(objHost: Host, objCaller: Caller, dicAsked: Asked) -> Any:
    """Puts a file in the server that the website gives to everybody."""
    objStore, objFound = _store(objHost), _found(objHost, dicAsked)
    try:
        objDetails = objStore.details(objFound)
    except DownloadError as excError:
        raise SiteError(str(excError)) from excError
    strFile = text_of(dicAsked, "file", 200)
    objFile = next((objOne for objOne in objDetails.lstFiles if objOne.strId == strFile and objOne.strAddress), None)
    if objFile is None or _fits(objFile, objFound.strName):
        raise SiteError("This file cannot go in a server.")
    return objHost.do(objCaller, lambda: objStore.fetch(objFound, objFile))


def _addon(objHost: Host, objAddon: Addon) -> dict[str, Any]:
    """One loader, and what there is of it."""
    objEngine = objHost.objEngine
    return {
        "id": objAddon.strId,
        "name": objAddon.strName,
        "text": objAddon.strHelp,
        "version": objEngine.objAddons.version(objAddon, objEngine.objLayout) or "",
        "fits": objAddon.fits(_windows(objHost)),
    }


def addons(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> list[dict[str, Any]]:
    """The loaders, and the protection."""
    return [_addon(objHost, objAddon) for objAddon in ADDONS]


def add_addon(objHost: Host, objCaller: Caller, dicAsked: Asked) -> Any:
    """Installs one of them, or several at once, straight from their makers. A server that runs restarts once."""
    varIds = dicAsked.get("ids")
    lstWanted = [objAddon for objAddon in ADDONS if isinstance(varIds, list) and objAddon.strId in varIds]
    if not lstWanted or not all(objAddon.fits(_windows(objHost)) for objAddon in lstWanted):
        raise SiteError("There is no version of it for this server.")
    return objHost.do(objCaller, lambda: objHost.objEngine.install_addon(*lstWanted))


ROUTES = (
    Route("GET", "/api/mods/find", find, "mods", "mods"),
    Route("GET", "/api/mods/page", page, "mods", "mods"),
    Route("POST", "/api/mods/get", take, "mods", "mods"),
    Route("GET", "/api/mods/addons", addons, "mods", "mods"),
    Route("POST", "/api/mods/addons", add_addon, "mods", "mods"),
)
