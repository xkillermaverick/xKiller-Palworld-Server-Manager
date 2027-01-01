"""Modrinth: mods and plugins for Minecraft, with what they need and with updates.

Its rules: https://docs.modrinth.com/api/ . Every file is compared with the checksum it publishes.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from ...download import DownloadError, download, fetch_json
from ...files import read_json
from ...modstore.goods import PAGE, Found
from ...modstore.nexus import moment
from ...tasks import Task
from ..fetch import NOTES
from . import OFF, Mod, Store

_MODRINTH = "https://api.modrinth.com/v2"
_FILES = "https://cdn.modrinth.com/"
_DEEPEST = 5  # A mod that needs another one, that needs another one.
# What Modrinth calls them, the best one first. Paper also takes what was made for the older ones.
LOADERS = {"paper": ("paper", "spigot", "bukkit"), "fabric": ("fabric",)}


class Modrinth(Store):
    """For a server of Paper or Fabric."""

    strName = "Modrinth"

    @property
    def version(self) -> str:
        """Which Minecraft it is, or nothing before the first start."""
        strChosen = self.objMods.chosen.get("Version", "").strip()
        if strChosen not in ("", "latest"):
            return strChosen
        varNotes = read_json(self.objMods.pthRoot / NOTES)
        lstWords = str(varNotes.get("minecraft", "") if isinstance(varNotes, dict) else "").split()
        return lstWords[1] if len(lstWords) > 1 else ""

    def _fits(self) -> tuple[tuple[str, ...], str]:
        """What a mod has to be made for: one of these loaders, and this version."""
        if not self.version:
            raise DownloadError("Start the server once, so that it is clear which Minecraft it is.")
        return LOADERS[self.objMods.maker], self.version

    def find(self, strWords: str, intPage: int = 0) -> tuple[int, list[Found]]:
        """Looks for mods that run on this server."""
        tupLoaders, strVersion = self._fits()
        lstAll = [[f"categories:{strLoader}" for strLoader in tupLoaders], [f"versions:{strVersion}"]]
        if self.objMods.maker == "fabric":
            lstAll += [["project_type:mod"], ["server_side!=unsupported"]]
        dicAsk = {
            "query": strWords.strip(),
            "facets": json.dumps(lstAll, separators=(",", ":")),
            "index": "relevance" if strWords.strip() else "downloads",
            "offset": intPage * PAGE,
            "limit": PAGE,
        }
        dicSaid = fetch_json(f"{_MODRINTH}/search?{urlencode(dicAsk)}")
        try:
            return int(dicSaid["total_hits"]), [self._found(dicOne) for dicOne in dicSaid["hits"]]
        except (KeyError, TypeError, ValueError) as excError:
            raise DownloadError("The answer could not be read.") from excError

    @staticmethod
    def _found(dicOne: Mapping[str, Any]) -> Found:
        """One of the answers."""
        return Found(
            strSource="modrinth",
            strId=str(dicOne["project_id"]),
            strName=str(dicOne.get("title") or dicOne["project_id"]),
            strSummary=str(dicOne.get("description") or ""),
            strAuthor=str(dicOne.get("author") or ""),
            strPage=f"https://modrinth.com/project/{quote(str(dicOne['project_id']), safe='')}",
            intLikes=int(dicOne.get("follows") or 0),
            intDownloads=int(dicOne.get("downloads") or 0),
            dblUpdated=moment(dicOne.get("date_modified")),
        )

    def _prints(self) -> dict[str, Mod]:
        """Every mod that is here, by its fingerprint."""
        dicPrints = {}
        for objMod in self.objMods.here():
            with contextlib.suppress(OSError), objMod.pthFile.open("rb") as filMod:
                dicPrints[hashlib.file_digest(filMod, "sha512").hexdigest()] = objMod
        return dicPrints

    def _known(self, dicPrints: Mapping[str, Mod]) -> dict[str, Mod]:
        """Which project of Modrinth each of them is from. What somebody made alone is not known there."""
        if not dicPrints:
            return {}
        varSaid = fetch_json(f"{_MODRINTH}/version_files", varBody={"hashes": list(dicPrints), "algorithm": "sha512"})
        dicSaid = varSaid if isinstance(varSaid, dict) else {}
        return {
            str(dicOne.get("project_id")): dicPrints[strPrint]
            for strPrint, dicOne in dicSaid.items()
            if strPrint in dicPrints
        }

    def get(self, strProject: str, objTask: Task) -> list[str]:
        """Gets a mod and what it needs. Gives the names of the files that came."""
        dicHave, lstCame = self._known(self._prints()), list[str]()
        self._get(strProject, dicHave, lstCame, objTask, 0)
        return lstCame

    def _get(self, strProject: str, dicHave: dict[str, Mod], lstCame: list[str], objTask: Task, intDeep: int) -> None:
        """One mod, and after it what it needs and is not there."""
        if not re.fullmatch(r"[\w-]{3,64}", strProject):
            raise DownloadError("That mod is not there any more.")
        tupLoaders, strVersion = self._fits()
        strAsk = urlencode({"loaders": json.dumps(tupLoaders), "game_versions": json.dumps([strVersion])})
        varAll = fetch_json(f"{_MODRINTH}/project/{quote(strProject, safe='')}/version?{strAsk}")
        lstAll = [dicOne for dicOne in varAll if isinstance(dicOne, dict)] if isinstance(varAll, list) else []
        if not lstAll:
            raise DownloadError(f"There is no version of it for Minecraft {strVersion}.")
        # The newest stands first. One that its maker calls finished is better than a try.
        dicBest = next((dicOne for dicOne in lstAll if dicOne.get("version_type") == "release"), lstAll[0])
        strId = str(dicBest.get("project_id") or strProject)
        lstCame.append(self._bring(dicBest, dicHave.get(strId), objTask))
        dicHave[strId] = Mod("", Path(), True, 0)
        for dicNeed in dicBest.get("dependencies") or ():
            strNeed = str(dicNeed.get("project_id") or "")
            if dicNeed.get("dependency_type") == "required" and strNeed and strNeed not in dicHave and intDeep < _DEEPEST:
                self._get(strNeed, dicHave, lstCame, objTask, intDeep + 1)

    def _bring(self, dicVersion: Mapping[str, Any], objOld: Mod | None, objTask: Task) -> str:
        """Downloads one version, compares it, and puts it in the place of the old one."""
        pthFolder, strEnd = self.objMods.places[0]
        dicFile = self._file(dicVersion)
        strUrl, strSum = str(dicFile.get("url") or ""), str((dicFile.get("hashes") or {}).get("sha512") or "")
        strName = Path(str(dicFile.get("filename") or "").replace("\\", "/")).name
        if not strUrl.startswith(_FILES) or len(strSum) != 128 or not strName.endswith(strEnd):
            raise DownloadError("Modrinth gave an answer this app does not understand.")
        pthFolder.mkdir(parents=True, exist_ok=True)
        pthPart = pthFolder / f"{strName}.part"
        try:
            download(strUrl, pthPart, objTask, intSize=int(dicFile.get("size") or 0), strName=strName)
            with pthPart.open("rb") as filPart:
                if hashlib.file_digest(filPart, "sha512").hexdigest() != strSum.lower():
                    raise DownloadError("The download does not match its published checksum, so it was deleted.")
            blnOn = True
            if objOld is not None and objOld.pthFile.name:
                blnOn = objOld.blnOn
                self.objMods.keep(objOld.pthFile)
            pthNew = pthFolder / (strName if blnOn else f"{strName}{OFF}")
            self.objMods.keep(pthNew)
            os.replace(pthPart, pthNew)
        finally:
            pthPart.unlink(missing_ok=True)
        return strName

    @staticmethod
    def _file(dicVersion: Mapping[str, Any]) -> Mapping[str, Any]:
        """The file of a version that a server needs. Others are sources and the like."""
        lstFiles = [dicOne for dicOne in dicVersion.get("files") or () if isinstance(dicOne, dict)]
        return next((dicOne for dicOne in lstFiles if dicOne.get("primary")), lstFiles[0] if lstFiles else {})

    def update(self, objTask: Task) -> list[str]:
        """Gets the newest version of each that Modrinth knows. Gives the names of the files that came."""
        tupLoaders, strVersion = self._fits()
        dicPrints, lstCame = self._prints(), list[str]()
        if not dicPrints:
            return lstCame
        dicAsk = {"hashes": list(dicPrints), "algorithm": "sha512", "loaders": tupLoaders, "game_versions": [strVersion]}
        varSaid = fetch_json(f"{_MODRINTH}/version_files/update", varBody=dicAsk)
        for strPrint, dicVersion in varSaid.items() if isinstance(varSaid, dict) else ():
            strSum = str((self._file(dicVersion).get("hashes") or {}).get("sha512") or "").lower()
            if strPrint in dicPrints and strSum and strSum != strPrint:
                objTask.check()
                lstCame.append(self._bring(dicVersion, dicPrints[strPrint], objTask))
        return lstCame
