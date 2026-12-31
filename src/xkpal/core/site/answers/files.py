"""The files of the one folder that the host opened."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from ...access import NotAllowed
from ...events import Kind
from . import Asked, Route, text_of

if TYPE_CHECKING:
    from pathlib import Path

    from ..host import Caller, Host

PLACE = 2000  # Letters in a path.


def _needs(objHost: Host, strSwitch: str) -> None:
    """Stops here when the host turned this off for everybody."""
    if not objHost.options.blnLook or not getattr(objHost.options, strSwitch):
        raise NotAllowed("This is turned off on this site.")


def show(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> list[dict[str, Any]]:
    """What is in a folder."""
    _needs(objHost, "blnLook")
    return [
        {"name": objItem.strName, "folder": objItem.blnFolder, "size": objItem.intSize, "at": objItem.dblChanged}
        for objItem in objHost.folder().show(text_of(dicAsked, "place", PLACE))
    ]


def file(objHost: Host, objCaller: Caller, dicAsked: Asked) -> Path:
    """One file to keep."""
    _needs(objHost, "blnLook")
    strPlace = text_of(dicAsked, "place", PLACE)
    pthFile = objHost.folder().file(strPlace)
    objHost.note(objCaller, "A file was downloaded", strPlace, Kind.NOTE)
    return pthFile


def make_folder(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Makes a folder."""
    _needs(objHost, "blnUpload")
    strPlace, strName = text_of(dicAsked, "place", PLACE), text_of(dicAsked, "name", 200)
    objHost.folder().make_folder(strPlace, strName)
    objHost.note(objCaller, "A folder was made", f"{strPlace}/{strName}".strip("/"), Kind.NOTE)


def rename(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Gives something another name. It takes the old name away, so it needs both rights."""
    _needs(objHost, "blnUpload")
    _needs(objHost, "blnRemove")
    objCaller.objPerson.need("files_remove")
    strPlace, strName = text_of(dicAsked, "place", PLACE), text_of(dicAsked, "name", 200)
    objHost.folder().rename(strPlace, strName)
    objHost.note(objCaller, f"{strPlace} was renamed", f"It is called {strName} now.", Kind.NOTE)


def remove(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Moves something to the bin."""
    _needs(objHost, "blnRemove")
    strPlace = text_of(dicAsked, "place", PLACE)
    objHost.folder().remove(strPlace, objCaller.objMember.strName)
    objHost.note(objCaller, f"{strPlace} was removed", "It is in the bin of the control panel.", Kind.NOTE)


def thrown(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> list[dict[str, Any]]:
    """What is in the bin."""
    _needs(objHost, "blnLook")
    return [
        {
            "id": objOne.strId,
            "place": objOne.strPlace,
            "at": objOne.dblAt,
            "by": objOne.strBy,
            "size": objOne.intSize,
            "folder": objOne.blnFolder,
            "replaced": objOne.blnReplaced,
        }
        for objOne in objHost.folder().thrown()
    ]


def put_back(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Takes something out of the bin."""
    _needs(objHost, "blnRemove")
    strPlace = objHost.folder().put_back(text_of(dicAsked, "id", 40))
    objHost.note(objCaller, f"{strPlace} was restored", strKind=Kind.NOTE)
    return {"said": f"{strPlace} is back."}


def empty(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> dict[str, str]:
    """Deletes everything in the bin for good."""
    _needs(objHost, "blnRemove")
    objHost.folder().empty()
    objHost.note(objCaller, "The bin of the control panel was emptied", strKind=Kind.NOTE)
    return {"said": "The bin is empty."}


def begin_upload(objHost: Host, _objCaller: Caller, dicAsked: Asked, intSize: int) -> Path:
    """Says where an upload will go, or refuses it before the first byte."""
    _needs(objHost, "blnUpload")
    return objHost.folder().check_upload(text_of(dicAsked, "place", PLACE), text_of(dicAsked, "name", 200), intSize)


def end_upload(objHost: Host, objCaller: Caller, dicAsked: Asked, pthFile: Path) -> dict[str, str]:
    """Puts an upload in its place. The scanner looked at it before."""
    _needs(objHost, "blnUpload")
    strPlace, strName = text_of(dicAsked, "place", PLACE), text_of(dicAsked, "name", 200)
    # Writing over a file takes the old one away, which is a right of its own.
    objFolder = objHost.folder()
    if objFolder.check_upload(strPlace, strName, pthFile.stat().st_size).exists():
        _needs(objHost, "blnRemove")
        objCaller.objPerson.need("files_remove")
    blnReplaced = objFolder.take_in(pthFile, strPlace, strName, objCaller.objMember.strName)
    strDetail = "The file that was there is in the bin of the control panel." if blnReplaced else ""
    objHost.note(objCaller, f"{f'{strPlace}/{strName}'.strip('/')} was uploaded", strDetail, Kind.NOTE)
    return {"said": f"{strName} is there."}


def _route(strWay: str, strPath: str, fncAnswer: Callable[..., Any], strRight: str) -> Route:
    """A route of the files page."""
    return Route(strWay, strPath, fncAnswer, strRight, "files")


ROUTES = (
    _route("GET", "/api/files", show, "files"),
    _route("GET", "/api/files/file", file, "files"),
    _route("GET", "/api/files/bin", thrown, "files"),
    _route("POST", "/api/files/folder", make_folder, "files_add"),
    _route("POST", "/api/files/rename", rename, "files_add"),
    _route("POST", "/api/files/remove", remove, "files_remove"),
    _route("POST", "/api/files/back", put_back, "files_remove"),
    Route(
        "POST",
        "/api/files/empty",
        empty,
        "files_remove",
        "files",
        blnProof=True,
        fncSecond=lambda *_: "Empty the bin of the files page",
    ),
)
