"""Finding mods on the websites the owner turned on in the app, and the loaders some of them need."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ...addons import PALDEFENDER, PALSCHEMA, UE4SS, Addon
from ...download import DownloadError, fetch_bytes
from ...modstore import placing
from ...modstore.goods import SORTS, Details, Found, ModFile, Wish, what_it_is
from ...modstore.judge import Fit
from ...modstore.shown import SOURCES
from ..people import SiteError
from . import Asked, Route, number_of, text_of, world

if TYPE_CHECKING:
    from ...parts.modstore import ModStore
    from ..host import Caller, Host

ADDONS = (UE4SS, PALSCHEMA, PALDEFENDER)
_KEPT = 1000
_MOST_PICTURES = 16 * 1024 * 1024  # How much of the pictures is kept in memory.


def _store(objHost: Host) -> ModStore:
    """The part of the app that knows the websites."""
    objStore = objHost.objEngine.objFeatures.get("mod_store")
    if objStore is None:
        raise SiteError("Finding mods is turned off in the app.")
    return objStore


def _windows(objHost: Host) -> bool:
    """Says if the server is the Windows version."""
    return objHost.objEngine.objLayout is not None and objHost.objEngine.objLayout.blnWindows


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
    setHere = {(objKept.strSource, objKept.strMod) for objKept in objStore.kept()}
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
                "picture": objFound.strPicture.startswith("https://"),
                "here": (objFound.strSource, objFound.strId) in setHere,
            }
        )
    while len(objHost.dicFoundMods) > _KEPT:
        objHost.dicFoundMods.pop(next(iter(objHost.dicFoundMods)))
    return dicAnswer


def _found(objHost: Host, dicAsked: Asked) -> Found:
    """The mod somebody means. Its own address leads to it too, and its website says if there is such a mod."""
    strSource, strId = text_of(dicAsked, "source", 40), text_of(dicAsked, "id", 200)
    if not strId:
        raise SiteError("Look for it again.")
    return objHost.dicFoundMods.get((strSource, strId)) or Found(strSource, strId, strId)


def _details(objHost: Host, dicAsked: Asked) -> Details:
    """Reads the page of a mod on its website."""
    try:
        objDetails = _store(objHost).details(_found(objHost, dicAsked))
    except DownloadError as excError:
        raise SiteError(str(excError)) from excError
    objFound = objDetails.objFound
    objHost.dicFoundMods[objFound.strSource, objFound.strId] = objFound
    return objDetails


def _on_server(objHost: Host, objFound: Found) -> dict[str, Any] | None:
    """What is on the server of this mod. Nothing when it is not there."""
    objEngine = objHost.objEngine
    objKept = _store(objHost).installed(objFound)
    if objKept is None:
        return None
    objShown = next((objOne for objOne in objEngine.shown_mods() if objOne.strMark == objKept.strId), None)
    objNow = objEngine.objSnapshot
    return {
        "file": objKept.strFile,
        "version": objKept.strVersion,
        "id": world.mod_id(objHost, objShown.tupMods[0]) if objShown is not None else "",
        "on": objShown is not None and objShown.on,
        "switch": objShown is not None and objShown.can_switch,
        # A server only reads its mods when it starts.
        "loads": bool(objNow.running and objNow.dblStartedAt and objKept.dblAt > objNow.dblStartedAt),
    }


def _nearby(objCaller: Caller) -> bool:
    """Says if the browser runs on the computer of the server, so that its downloads folder is the one here."""
    return objCaller.here or objCaller.objAddress.is_loopback


def page(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """Everything about one mod."""
    objDetails = _details(objHost, dicAsked)
    objStore, objFound, objBest = _store(objHost), objDetails.objFound, objDetails.best
    lstFiles = []
    for objFile in objDetails.lstFiles[:30]:
        strKind, blnFits = what_it_is(objFile, objFound.strName)
        lstFiles.append(
            {
                "id": objFile.strId,
                "name": objFile.strName or objFound.strName,
                "version": objFile.strVersion,
                "group": objFile.strGroup if objFile.strGroup != "Main" else "",
                "size": objFile.intSize,
                "at": objFile.dblAt,
                "no": "" if blnFits else strKind,
                # Without an address, a person has to get it in the browser.
                "direct": bool(objFile.strAddress),
                "page": objFile.strPage or objFound.strPage,
            }
        )
    return {
        "name": objFound.strName,
        "author": objFound.strAuthor,
        "version": objFound.strVersion,
        "summary": objFound.strSummary[:600],
        "text": objDetails.strText[:12000],
        "page": objFound.strPage,
        "site": SOURCES.get(objFound.strSource, ""),
        "picture": objFound.strPicture.startswith("https://"),
        "downloads": objFound.intDownloads,
        "likes": objFound.intLikes,
        "updated": objFound.dblUpdated,
        "fit": str(objFound.enmFit),
        "good": objFound.enmFit is Fit.SERVER,
        "bad": objFound.enmFit in (Fit.PLAYER, Fit.OTHER),
        "needs": [
            {"name": objNeed.strName, "note": objNeed.strNote, "page": objNeed.strPage}
            for objNeed in objDetails.lstNeeds
            if not placing.loader_of(objNeed.strName)
        ],
        "missing": [_addon(objHost, objAddon) for objAddon in objStore.missing(objDetails, objBest)],
        "best": objBest.strId if objBest is not None else "",
        "files": lstFiles,
        "here": _on_server(objHost, objFound),
        "byhand": [
            {"words": objStep.strWords, "path": objStep.strPath, "page": objStep.strPage}
            for objStep in objStore.by_hand(objDetails)
        ],
        "running": objHost.objEngine.objSnapshot.running,
        "nearby": _nearby(objCaller),
    }


_MARKS = ((b"\x89PNG", "png"), (b"\xff\xd8\xff", "jpeg"), (b"GIF8", "gif"), (b"RIFF", "webp"))


def picture(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """The picture of a mod. It comes through here, because the page may not ask other websites for anything."""
    strAddress = _found(objHost, dicAsked).strPicture
    if strAddress in objHost.dicModPictures:
        objHost.dicModPictures.move_to_end(strAddress)
        return {"picture": objHost.dicModPictures[strAddress]}
    try:
        bytPicture = fetch_bytes(strAddress, dblTimeout=15) if strAddress.startswith("https://") else b""
    except DownloadError:
        return {"picture": ""}
    strKind = next((strEnding for bytMark, strEnding in _MARKS if bytPicture.startswith(bytMark)), "")
    strPicture = f"data:image/{strKind};base64,{base64.b64encode(bytPicture).decode()}" if strKind else ""
    objHost.dicModPictures[strAddress] = strPicture
    while sum(map(len, objHost.dicModPictures.values())) > _MOST_PICTURES:
        objHost.dicModPictures.popitem(last=False)
    return {"picture": strPicture}


def _wanted(objHost: Host, objDetails: Details, dicAsked: Asked) -> tuple[ModFile, list[Addon]]:
    """The file somebody means, and the loaders that go in with it. Raises SiteError when it cannot go in a server."""
    strFile, objFound = text_of(dicAsked, "file", 200), objDetails.objFound
    objFile = next((objOne for objOne in objDetails.lstFiles if objOne.strId == strFile), None) if strFile else None
    # Without one it is the one to offer first. When there are several, the person chooses on the website.
    objFile = objFile or (None if strFile else objDetails.best or ModFile("", objFound.strName))
    if objFile is None or not what_it_is(objFile, objFound.strName)[1]:
        raise SiteError("This file cannot go in a server.")
    lstNeeds = _store(objHost).missing(objDetails, objFile if objFile.strId else None)
    if not all(objAddon.fits(_windows(objHost)) for objAddon in lstNeeds):
        raise SiteError("It needs something that only works with the Windows version of the server.")
    return objFile, lstNeeds


def take(objHost: Host, objCaller: Caller, dicAsked: Asked) -> Any:
    """Puts a file in the server that the website gives to everybody, with the loaders it needs."""
    objDetails = _details(objHost, dicAsked)
    objFile, lstNeeds = _wanted(objHost, objDetails, dicAsked)
    if not objFile.strAddress:
        raise SiteError("This file cannot go in a server.")
    return objHost.do(objCaller, lambda: _store(objHost).fetch(objDetails.objFound, objFile, lstNeeds))


def wait(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, bool]:
    """Watches the downloads folder for a file that the browser on this computer gets now."""
    if not _nearby(objCaller):
        raise SiteError("Your downloads are on another computer. Choose the file instead.")
    objDetails = _details(objHost, dicAsked)
    objFile, lstNeeds = _wanted(objHost, objDetails, dicAsked)
    objHost.do(
        objCaller,
        lambda: _store(objHost).await_file(objDetails.objFound, objFile, Path.home() / "Downloads", lstNeeds),
    )
    return {"waits": True}


def bring(objHost: Host, objCaller: Caller, dicAsked: Asked, pthFile: Path) -> dict[str, Any]:
    """Installs a file that somebody got with the browser and sent here. The job deletes it."""
    objDetails = _details(objHost, dicAsked)
    objFile, lstNeeds = _wanted(objHost, objDetails, dicAsked)
    return objHost.do(objCaller, lambda: _store(objHost).sent(objDetails.objFound, objFile, pthFile, lstNeeds))


def progress(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """How far the installation of one mod is."""
    objStore, tupMod = _store(objHost), (text_of(dicAsked, "source", 40), text_of(dicAsked, "id", 200))
    objAwaited, objTask = objStore.objAwaited, objStore.dicTasks.get(tupMod)
    if objAwaited is not None and (objAwaited.objFound.strSource, objAwaited.objFound.strId) == tupMod:
        return {"busy": True, "waits": True, "words": objStore.strArrival, "percent": None, "problem": ""}
    if objTask is None:
        return {"busy": False, "waits": False, "words": "", "percent": None, "problem": objStore.strArrival}
    blnBusy = not objTask.objFinished.is_set()
    return {
        "busy": blnBusy,
        "waits": False,
        "words": objTask.strDetail or objTask.strName,
        "percent": objTask.dblPercent if blnBusy else None,
        "problem": "" if blnBusy else objTask.strProblem,
    }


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
    Route("GET", "/api/mods/picture", picture, "mods", "mods"),
    Route("POST", "/api/mods/get", take, "mods", "mods"),
    Route("POST", "/api/mods/wait", wait, "mods", "mods"),
    Route("GET", "/api/mods/progress", progress, "mods", "mods"),
    Route("GET", "/api/mods/addons", addons, "mods", "mods"),
    Route("POST", "/api/mods/addons", add_addon, "mods", "mods"),
)
