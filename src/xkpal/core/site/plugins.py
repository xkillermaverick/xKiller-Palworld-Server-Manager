"""Pages that other people made for the control panel.

A plug-in is a folder with a ``plugin.json`` and its own files. Only somebody at this computer can add one. Its page runs in
a closed frame: it cannot see the sign-in or the rest of the site, and gets only what its file asks for and what the person
who looks at it may do.
"""

from __future__ import annotations

import re
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from .. import access, addons, ownwork
from ..files import read_json, remove_tree
from ..paths import asset
from ..settings import from_dict
from .people import SiteError

# What a page may be made of, with the type a browser is told.
TYPES = {
    ".html": "text/html",
    ".css": "text/css",
    ".js": "text/javascript",
    ".json": "application/json",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".webp": "image/webp",
    ".woff2": "font/woff2",
    ".txt": "text/plain",
}


# A page is small. More than this means that the wrong folder was chosen.
MOST_FILES = 400
MOST_BYTES = 40 * 1024 * 1024

_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")


@dataclass(slots=True)
class Plugin:
    """One plug-in, as its file describes it."""

    strId: str = ""
    strName: str = ""
    strVersion: str = ""
    strAuthor: str = ""
    strHelp: str = ""
    strPage: str = "index.html"
    strIcon: str = "puzzle"
    # What it wants to do. Each is the name of a right, such as "view" or "talk".
    lstRights: list[str] = field(default_factory=list)


class Plugins:
    """The plug-ins in one folder. A damaged one is left out and never stops the site."""

    def __init__(self, pthFolder: Path) -> None:
        """Remembers where they are."""
        self.pthFolder = pthFolder

    def all(self) -> list[Plugin]:
        """Every plug-in that can be used, by name."""
        lstFound = []
        for pthAbout in sorted(self.pthFolder.glob("*/plugin.json")):
            strId = pthAbout.parent.name
            if not _NAME.fullmatch(strId):
                continue
            objPlugin = from_dict(Plugin, read_json(pthAbout))
            objPlugin.strId = strId
            objPlugin.strName = (objPlugin.strName or strId)[:40]
            if not (_NAME.fullmatch(objPlugin.strIcon) and asset("icons", f"{objPlugin.strIcon}.svg").is_file()):
                objPlugin.strIcon = Plugin().strIcon
            objPlugin.lstRights = [strRight for strRight in access.ALL if strRight in objPlugin.lstRights]
            lstFound.append(objPlugin)
        return sorted(lstFound, key=lambda objPlugin: objPlugin.strName.casefold())

    def add(self, pthSource: Path) -> Plugin:
        """Adds a plug-in from a zip, or from the ``plugin.json`` in its folder. An older copy of it is replaced."""
        with tempfile.TemporaryDirectory(prefix="xkpal-") as strTemporary:
            pthFrom = pthSource.parent
            if pthSource.suffix.lower() == ".zip":
                pthFrom = Path(strTemporary)
                addons.unpack(pthSource, pthFrom)
                # Most zips have everything in one folder.
                pthAbout = next(iter((*pthFrom.glob("plugin.json"), *sorted(pthFrom.glob("*/plugin.json")))), None)
                if pthAbout is None:
                    raise SiteError("There is no plug-in for the control panel in that file.")
                pthFrom = pthAbout.parent
            strName = from_dict(Plugin, read_json(pthFrom / "plugin.json")).strName
            strId = re.sub(r"[^a-z0-9]+", "-", strName.casefold()).strip("-")[:40].strip("-")
            if not _NAME.fullmatch(strId):
                raise SiteError("That plug-in has no name, so it cannot be used.")
            self._take(pthFrom, self.pthFolder / strId)
        return next(objPlugin for objPlugin in self.all() if objPlugin.strId == strId)

    def _take(self, pthFrom: Path, pthTarget: Path) -> None:
        """Copies only the kinds of files a page is made of. The old copy goes once the new one is complete."""
        lstFiles: list[Path] = []
        intBytes = 0
        for pthFile in pthFrom.rglob("*"):
            if pthFile.suffix.lower() in TYPES and pthFile.is_file() and not pthFile.is_symlink():
                lstFiles.append(pthFile)
                intBytes += pthFile.stat().st_size
                if len(lstFiles) > MOST_FILES or intBytes > MOST_BYTES:
                    raise SiteError("That folder has too much in it for a plug-in. Choose the plug-in's own folder.")
        pthNew = self.pthFolder / f".{pthTarget.name}.new"
        remove_tree(pthNew)
        for pthFile in lstFiles:
            pthPlace = pthNew / pthFile.relative_to(pthFrom)
            pthPlace.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pthFile, pthPlace)
        ownwork.turned(ownwork.PLUGINS)
        remove_tree(pthTarget)
        pthNew.rename(pthTarget)
        ownwork.turned(ownwork.PLUGINS)

    def remove(self, strId: str) -> None:
        """Removes a plug-in with its files."""
        if any(objPlugin.strId == strId for objPlugin in self.all()):
            ownwork.turned(ownwork.PLUGINS)
            remove_tree(self.pthFolder / strId)
            ownwork.turned(ownwork.PLUGINS)

    def file(self, strId: str, strPlace: str) -> tuple[Path, str]:
        """One file of a plug-in, with its type."""
        if any(objPlugin.strId == strId for objPlugin in self.all()):
            pthHome = (self.pthFolder / strId).resolve()
            lstParts = strPlace.split("/")
            if all(re.fullmatch(r"[\w][\w .-]{0,80}", strPart) for strPart in lstParts):
                pthFile = pthHome.joinpath(*lstParts).resolve()
                strType = TYPES.get(pthFile.suffix.lower())
                if strType and pthHome in pthFile.parents and pthFile.is_file():
                    return pthFile, strType
        raise SiteError("That is not there.")
