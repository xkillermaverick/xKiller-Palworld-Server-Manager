"""The user's own websites on the control panel: how they do, their backups, and what can be changed from afar.

The folder, the port, the address, the database and what PHP may do are only changed in the app. Whoever breaks in here
could otherwise open any folder of this computer, and some of it asks for a password that nobody could type.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ...hosting import backends
from ...hosting.makers import Program
from ...settings import WebsiteSettings
from ...settings.store import from_dict, to_dict
from ...tasks import Task
from ...websites import care, copies, guard, rights
from ...websites.php import errors_file
from ..people import SiteError
from . import Asked, Route, text_of

if TYPE_CHECKING:
    from ...parts.websites import Websites
    from ..host import Caller, Host

# What the page may change, under the names of the file with the settings.
CHANGEABLE = frozenset(
    {"name", "home", "php", "first_page", "upload_mb", "memory_mb", "seconds", "workers", "copy_days", "keep_new"}
)
_WHY = {copies.BY_HAND: "Manual", copies.BEFORE: "Before a restore", copies.UPDATE: "Before an update", "": "Scheduled"}
# The end of the list of errors: this many bytes, and never more than so many lines.
_END, _LINES = 64 * 1024, 200


def _work(objHost: Host) -> Websites:
    """The part that runs them."""
    if (objWork := objHost.objEngine.objFeatures.get("websites")) is None:
        raise SiteError("Turn the website on first.")
    return objWork


def _find(objHost: Host, dicAsked: Asked) -> tuple[Websites, WebsiteSettings]:
    """The website somebody asks about."""
    objWork, strId = _work(objHost), text_of(dicAsked, "id", 60)
    for objSite in objWork.options.lstSites:
        if objSite.strId == strId:
            return objWork, objSite
    raise SiteError("That is not there any more.")


def _phps(objWork: Websites) -> list[Program]:
    """Every PHP that is on this computer."""
    return [objProgram for objProgram in backends.ALL_PHPS if objWork.objKit.version(objProgram)]


def _row(objWork: Websites, objSite: WebsiteSettings) -> dict[str, Any]:
    """One website. Its folder tells about this computer, so it stays here."""
    strState, strWhy = objWork.state(objSite)
    objProgram, lstCopies = backends.php(objSite.strPhp), copies.all_in(objWork.kept(objSite))
    strAddress = objWork.address(objSite)
    return {
        "id": objSite.strId,
        "name": objSite.strName,
        "on": objSite.blnOn,
        "state": strState,
        "why": strWhy,
        "setup": objSite.blnSetup,
        # Another device cannot open a page that only answers on this computer.
        "address": strAddress if strAddress.startswith("https://") else "",
        "runs": [
            *([objProgram.strName] if objProgram else []),
            *([objWork.objHouse.objDatabase.strName] if objSite.strDatabase else []),
            *([f"WordPress {strPress}"] if (strPress := objWork.objCare.notes(objSite.strId).strVersion) else []),
        ],
        "saved": lstCopies[0].dblMadeAt if lstCopies else 0,
        "errors": bool(_errors(objWork, objSite)),
        "press": care.fits(objSite),
        **{strKey: varValue for strKey, varValue in to_dict(objSite).items() if strKey in CHANGEABLE},
    }


def look(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Every website, and what is being done."""
    objWork = _work(objHost)
    return {
        "sites": [_row(objWork, objSite) for objSite in objWork.options.lstSites],
        "phps": [["", "None"], *([objProgram.strId, objProgram.strName] for objProgram in _phps(objWork))],
        "busy": (objWork.objJob.strDetail or objWork.objJob.strName) if objWork.objJob else "",
        "for": objWork.strJobFor,
        "note": objWork.strJobSaid,
        "well": objWork.blnJobWell,
    }


def turn(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Turns one website on or off."""
    _objWork, objSite = _find(objHost, dicAsked)
    objSite.blnOn = dicAsked.get("on") is True
    objHost.objEngine.save_settings()
    objHost.note(objCaller, f"The website {objSite.strName} was turned {'on' if objSite.blnOn else 'off'}")
    return {"said": "Saved."}


def save(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Changes what is safe to change from afar. Everything else that comes along is left out."""
    objWork, objSite = _find(objHost, dicAsked)
    dicWanted = dicAsked.get("site")
    if not isinstance(dicWanted, dict):
        raise SiteError("Nothing was changed.")
    # The same rules as for the file with the settings: what cannot be used becomes the usual value.
    objNew = from_dict(
        WebsiteSettings, to_dict(objSite) | {strKey: dicWanted[strKey] for strKey in CHANGEABLE & dicWanted.keys()}
    )
    objProgram = backends.php(objNew.strPhp)
    if objNew.strPhp not in ("", objSite.strPhp) and objProgram not in _phps(objWork):
        strName = objProgram.strName if objProgram else "PHP"
        raise SiteError(f"Install {strName} in the app first.")
    if strWhy := objWork.why_not(objNew):
        raise SiteError(strWhy)
    if objWork.needed(objNew):
        raise SiteError("Open it in the app first. Something has to be installed.")
    objWork.save(objNew, Task("Saving"))
    objHost.note(objCaller, f"The website {objNew.strName} was changed")
    return {"said": "Saved."}


def copied(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """The backups of a website."""
    objWork, objSite = _find(objHost, dicAsked)
    return {
        "copies": [
            {
                "id": objCopy.pthFile.name,
                "at": objCopy.dblMadeAt,
                "why": _WHY[objCopy.strWhy],
                "size": objCopy.intSize,
            }
            for objCopy in copies.all_in(objWork.kept(objSite))
        ]
    }


def _start(
    objHost: Host, objWork: Websites, objSite: WebsiteSettings, strTitle: str, fncDo: Callable[[Task], object]
) -> dict[str, str]:
    """Begins something that takes a while. The page asks how it goes."""
    if not objWork.begin(objSite, strTitle, fncDo):
        raise SiteError("Something else is still being done. Try again in a moment.")
    return {"said": strTitle}


def copy(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Makes one more backup."""
    objWork, objSite = _find(objHost, dicAsked)
    return _start(objHost, objWork, objSite, "Backing up", lambda objTask: objWork.copy_now(objSite, objTask))


def restore(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Goes back to a backup. The website as it is now is backed up first."""
    objWork, objSite = _find(objHost, dicAsked)
    strName = text_of(dicAsked, "copy", 80)
    # Only a name from the list, so nothing else on this computer can be unpacked.
    objCopy = next((objOne for objOne in copies.all_in(objWork.kept(objSite)) if objOne.pthFile.name == strName), None)
    if objCopy is None:
        raise SiteError("That backup is not there any more.")
    return _start(
        objHost, objWork, objSite, "Restoring a backup", lambda objTask: objWork.put_back(objSite, objCopy, objTask)
    )


def renew(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Updates a WordPress with its plug-ins and themes, without waiting for tomorrow."""
    objWork, objSite = _find(objHost, dicAsked)
    if not care.fits(objSite) or not objWork.objHouse.works(objSite.strId):
        raise SiteError("There is no WordPress that runs.")
    return _start(objHost, objWork, objSite, "Updating WordPress", lambda objTask: objWork.keep_new(objSite, objTask))


def _which(objHost: Host, _strServer: str, dicAsked: Asked) -> str:
    """Which website would go back to what, for the second person."""
    return f"Restore {text_of(dicAsked, 'copy', 80)} of {_find(objHost, dicAsked)[1].strName}"


def check(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, Any]:
    """Looks for what attackers look for. Nothing is changed."""
    _objWork, objSite = _find(objHost, dicAsked)
    return {
        "found": [
            {"title": objOne.strTitle, "text": objOne.strText, "path": objOne.strPath, "bad": objOne.strLevel == "bad"}
            for objOne in guard.look(objSite)
        ],
        "wrong": [
            {"path": objOne.strPath or ".", "text": rights.WORDS[objOne.strWhat]}
            for objOne in rights.find(Path(objSite.strFolder))
        ],
    }


def _errors(objWork: Websites, objSite: WebsiteSettings) -> int:
    """How long the list of PHP's errors is."""
    try:
        return errors_file(objWork.objHouse.own(objSite.strId)).stat().st_size
    except OSError:
        return 0


def errors(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, list[str]]:
    """The last errors of PHP."""
    objWork, objSite = _find(objHost, dicAsked)
    intSize = _errors(objWork, objSite)
    if not intSize:
        return {"lines": []}
    with errors_file(objWork.objHouse.own(objSite.strId)).open("rb") as filErrors:
        filErrors.seek(max(0, intSize - _END))
        strText = filErrors.read(_END).decode("utf-8", "replace")
    return {"lines": strText.splitlines()[-_LINES:]}


ROUTES = (
    Route("GET", "/api/websites", look, "sites", "websites"),
    Route("GET", "/api/websites/copies", copied, "sites", "websites"),
    Route("GET", "/api/websites/check", check, "sites", "websites"),
    Route("GET", "/api/websites/errors", errors, "sites", "websites"),
    Route("POST", "/api/websites/turn", turn, "sites", "websites"),
    Route("POST", "/api/websites/save", save, "sites", "websites"),
    Route("POST", "/api/websites/copy", copy, "sites", "websites"),
    Route("POST", "/api/websites/renew", renew, "sites", "websites"),
    Route("POST", "/api/websites/restore", restore, "sites", "websites", blnProof=True, fncSecond=_which),
)
