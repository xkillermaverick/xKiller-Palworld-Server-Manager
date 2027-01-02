"""Thunderstore, for games whose servers take mods through BepInEx. It gives every file to everybody without an account.

What goes where follows the rules its own mod managers have: https://thunderstore.io/api/docs/ . Each mod gets a folder
with its name, so that it can be turned off, replaced and deleted as a whole. Its settings lie beside all the others and
are never overwritten.
"""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from ...download import DownloadError, download, fetch_json
from ...modstore.goods import Found
from ...modstore.nexus import moment
from ...tasks import Task
from ..opening import unpack
from . import Mod, Store

_SITE = "https://thunderstore.io"
_NAME = re.compile(r"(?P<owner>[A-Za-z0-9_]+)-(?P<name>[A-Za-z0-9_]+)")
_DEEPEST = 5  # A mod that needs another one, that needs another one.
_FOLDERS = ("plugins", "patchers", "monomod", "core", "config")
_ABOUT = ("icon.png", "readme.md", "changelog.md", "license", "license.md", "license.txt")


@dataclass(frozen=True, slots=True)
class Pack:
    """What Thunderstore has for a game."""

    strCommunity: str
    strLoader: str
    strSection: str = ""  # The number of its section for servers, when it has one.


PACKS: Mapping[str, Pack] = {
    "valheim": Pack("valheim", "denikson-BepInExPack_Valheim", "29"),
    "v-rising": Pack("v-rising", "BepInEx-BepInExPack_V_Rising", "247"),
    "aska": Pack("aska", "BepInEx-BepInExPack_IL2CPP"),
    "sons-of-the-forest": Pack("sons-of-the-forest", "BepInEx-BepInExPack_IL2CPP"),
    "sunkenland": Pack("sunkenland", "SunkenlandModding-BepInExPack_Sunkenland"),
    "holdfast": Pack("holdfast-nations-at-war", "HoldfastModding-BepInExPack_Holdfast"),
}


def newest(strId: str) -> dict[str, Any]:
    """The newest version of a package, such as denikson-BepInExPack_Valheim."""
    mchName = _NAME.fullmatch(strId)
    if mchName is None:
        raise DownloadError("That mod is not on Thunderstore any more.")
    varSaid = fetch_json(f"{_SITE}/api/experimental/package/{quote(mchName['owner'])}/{quote(mchName['name'])}/")
    dicNew = varSaid.get("latest") if isinstance(varSaid, dict) else None
    strFrom = str(dicNew.get("download_url") or "") if isinstance(dicNew, dict) else ""
    # Only their own address is used, whatever the answer says.
    if not isinstance(dicNew, dict) or not strFrom.startswith(f"{_SITE}/package/download/"):
        raise DownloadError("Thunderstore gave an answer this app does not understand.")
    return dicNew


def opened(dicNew: Mapping[str, Any], pthWork: Path, objTask: Task) -> Path:
    """Downloads a package and opens it in an empty folder."""
    shutil.rmtree(pthWork, ignore_errors=True)
    pthWork.mkdir(parents=True)
    pthPacked = pthWork / "package.zip"
    download(str(dicNew["download_url"]), pthPacked, objTask, strName=str(dicNew.get("name") or "").replace("_", " "))
    unpack(pthPacked, pthWork / "in")
    return pthWork / "in"


class Thunder(Store):
    """The mods of one of these games."""

    strName = "Thunderstore"
    intPage = 20  # Its own number.

    @property
    def _pack(self) -> Pack:
        """What it has for this game."""
        return PACKS[self.objMods.game]

    def find(self, strWords: str, intPage: int = 0) -> tuple[int, list[Found]]:
        """Looks for mods, in the section for servers when the game has one. The most used ones come first."""
        dicAsk = {"q": strWords.strip(), "ordering": "most-downloaded", "page": intPage + 1}
        if self._pack.strSection:
            dicAsk["included_categories"] = self._pack.strSection
        dicSaid = fetch_json(f"{_SITE}/api/cyberstorm/listing/{self._pack.strCommunity}/?{urlencode(dicAsk)}")
        try:
            lstAll = [dicOne for dicOne in dicSaid["results"] if "BepInExPack" not in dicOne["name"]]
            return int(dicSaid["count"]), [self._found(dicOne) for dicOne in lstAll]
        except (KeyError, TypeError, ValueError) as excError:
            raise DownloadError("The answer could not be read.") from excError

    def _found(self, dicOne: Mapping[str, Any]) -> Found:
        """One of the answers."""
        strOwner, strName = str(dicOne["namespace"]), str(dicOne["name"])
        return Found(
            strSource="thunderstore",
            strId=f"{strOwner}-{strName}",
            strName=strName.replace("_", " "),
            strSummary=str(dicOne.get("description") or ""),
            strAuthor=strOwner,
            strPage=f"{_SITE}/c/{self._pack.strCommunity}/p/{quote(strOwner)}/{quote(strName)}/",
            intLikes=int(dicOne.get("rating_count") or 0),
            intDownloads=int(dicOne.get("download_count") or 0),
            dblUpdated=moment(dicOne.get("last_updated")),
        )

    def _have(self) -> dict[str, Mod]:
        """Every mod that came from here. Its folder has the name it has there."""
        return {objMod.strName: objMod for objMod in self.objMods.here() if objMod.strVersion}

    def get(self, strId: str, objTask: Task) -> list[str]:
        """Gets a mod and what it needs."""
        lstCame = list[str]()
        self._get(strId, set(self._have()) - {strId}, lstCame, objTask, 0)
        return lstCame

    def _get(self, strId: str, setHave: set[str], lstCame: list[str], objTask: Task, intDeep: int) -> None:
        """One mod, and before it what it needs and is not there."""
        dicNew = newest(strId)
        setHave.add(strId)
        for strNeed in dicNew.get("dependencies") or ():
            strOther = str(strNeed).rpartition("-")[0]
            if "BepInExPack" not in strOther and strOther not in setHave and intDeep < _DEEPEST:
                self._get(strOther, setHave, lstCame, objTask, intDeep + 1)
        objTask.check()
        self._bring(strId, dicNew, objTask)
        lstCame.append(strId)

    def _bring(self, strId: str, dicNew: Mapping[str, Any], objTask: Task) -> None:
        """Puts a version into the place of the old one. One that is off stays off."""
        objOld = next((objMod for objMod in self.objMods.here() if objMod.strName == strId), None)
        pthWork = self.objMods.pthRoot / ".outpost-mod"
        try:
            pthIn = opened(dicNew, pthWork, objTask)
            if objOld is not None:
                self.objMods.keep(objOld.pthFile)
                shutil.rmtree(self.objMods.pthRoot / "BepInEx" / "patchers" / strId, ignore_errors=True)
            self._place(strId, pthIn)
        finally:
            shutil.rmtree(pthWork, ignore_errors=True)
        if objOld is not None and not objOld.blnOn:
            self.objMods.turn(next(objMod for objMod in self.objMods.here() if objMod.strName == strId), False)

    def _place(self, strId: str, pthIn: Path) -> None:
        """Puts each file where BepInEx looks for it."""
        pthAll = self.objMods.pthRoot / "BepInEx"
        for pthFile in [pthOne for pthOne in pthIn.rglob("*") if pthOne.is_file()]:
            tupParts = pthFile.relative_to(pthIn).parts
            if len(tupParts) == 1 and tupParts[0].casefold() in _ABOUT:
                continue
            intAt = next((intAt for intAt, strOne in enumerate(tupParts[:-1]) if strOne.casefold() in _FOLDERS), -1)
            strFolder = tupParts[intAt].casefold() if intAt >= 0 else "plugins"
            if strFolder == "config":
                pthTo = pthAll.joinpath("config", *tupParts[intAt + 1 :])
                if pthTo.exists():
                    continue
            else:
                lstRest = [strOne for strOne in tupParts[intAt + 1 :] if strOne != strId]
                pthTo = pthAll.joinpath(strFolder, strId, *lstRest)
            pthTo.parent.mkdir(parents=True, exist_ok=True)
            os.replace(pthFile, pthTo)

    def update(self, objTask: Task) -> list[str]:
        """Gets the newest version of each that came from here."""
        lstCame = []
        for strId, objMod in self._have().items():
            objTask.check()
            dicNew = newest(strId)
            if str(dicNew.get("version_number") or "") != objMod.strVersion:
                self._bring(strId, dicNew, objTask)
                lstCame.append(strId)
        return lstCame
