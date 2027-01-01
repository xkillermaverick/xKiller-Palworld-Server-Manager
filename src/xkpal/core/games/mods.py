"""Mods of a server: what lies in the folder its game reads them from, and Modrinth for Minecraft.

A mod is a program, and it may do whatever the server may. So they only come from the app and not from the control
panel, and every file is compared with the checksum that Modrinth publishes before the server sees it.

Modrinth's rules: https://docs.modrinth.com/api/
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

from ..download import DownloadError, download, fetch_json
from ..files import read_json
from ..modstore.goods import PAGE, Found
from ..modstore.nexus import moment
from ..tasks import Task
from .catalog import Game
from .fetch import NOTES

_MODRINTH = "https://api.modrinth.com/v2"
_FILES = "https://cdn.modrinth.com/"
_OFF = ".disabled"
_DEEPEST = 5  # A mod that needs another one, that needs another one.
# Where a game looks, and how the files end. For Minecraft it follows from who made its server.
_PLACES: Mapping[str, tuple[tuple[str, str], ...]] = {
    "minecraft-java": (("mods", ".jar"), ("plugins", ".jar")),
    "mohist": (("mods", ".jar"), ("plugins", ".jar")),
    "ketting": (("mods", ".jar"), ("plugins", ".jar")),
    "rust": (("oxide/plugins", ".cs"), ("carbon/plugins", ".cs")),
    "valheim": (("BepInEx/plugins", ".dll"),),
    "v-rising": (("BepInEx/plugins", ".dll"),),
    "factorio": (("mods", ".zip"),),
}
# What Modrinth calls them, the best one first. Paper also takes what was made for the older ones.
_LOADERS = {"paper": ("paper", "spigot", "bukkit"), "fabric": ("fabric",)}


@dataclass(frozen=True, slots=True)
class Mod:
    """A mod in the folder of a server."""

    strName: str
    pthFile: Path
    blnOn: bool
    intSize: int


class Mods:
    """The mods of one server."""

    def __init__(self, objGame: Game, pthRoot: Path, pthOwn: Path, fncChosen: Callable[[], Mapping[str, str]]) -> None:
        """``pthOwn`` keeps what an update replaced, and ``fncChosen`` gives what was chosen in the settings."""
        self._objGame, self._pthRoot, self._pthBefore, self._fncChosen = objGame, pthRoot, pthOwn / "mods", fncChosen

    # The folder

    @property
    def _java(self) -> bool:
        """Says if this is the Minecraft that the app gets itself. One with a program of its own may be anything."""
        return self._objGame.strId == "minecraft-java" and self._fncChosen().get("Jar", "") in ("", "server.jar")

    @property
    def maker(self) -> str:
        """Who made its server: paper, fabric, or nothing for the plain one, which takes no mods."""
        strMaker = self._fncChosen().get("Maker", "") if self._java else ""
        return strMaker if strMaker in _LOADERS else ""

    @property
    def possible(self) -> bool:
        """Says if the app knows where mods of this game go."""
        return self._objGame.strId in _PLACES

    @property
    def _places(self) -> tuple[tuple[Path, str], ...]:
        """The folders and how their files end. Those of a loader that is not there are left out."""
        if self._java:
            tupAll: tuple[tuple[str, str], ...] = (("plugins" if self.maker == "paper" else "mods", ".jar"),)
            return tuple((self._pthRoot / strFolder, strEnd) for strFolder, strEnd in tupAll) if self.maker else ()
        tupAll = tuple((self._pthRoot / strFolder, strEnd) for strFolder, strEnd in _PLACES.get(self._objGame.strId, ()))
        return tuple(tupOne for tupOne in tupAll if tupOne[0].parent.is_dir())

    @property
    def missing(self) -> str:
        """What is missing before mods can come, or nothing."""
        if self._java:
            return "" if self.maker else "The plain server takes no mods. Choose Paper or Fabric under Settings."
        return "" if self._places else "The server has no mod loader yet. Put one into its folder first."

    @property
    def folder(self) -> Path | None:
        """Where a new one goes."""
        return self._places[0][0] if self._places else None

    def here(self) -> list[Mod]:
        """Every mod, those that are turned off too."""
        lstMods = []
        for pthFolder, strEnd in self._places:
            for strOne in (strEnd, f"{strEnd}{_OFF}"):
                for pthFile in pthFolder.glob(f"*{strOne}") if pthFolder.is_dir() else ():
                    with contextlib.suppress(OSError):
                        strName = pthFile.name.removesuffix(_OFF).removesuffix(strEnd)
                        lstMods.append(Mod(strName, pthFile, strOne == strEnd, pthFile.stat().st_size))
        return sorted(lstMods, key=lambda objMod: objMod.strName.casefold())

    @staticmethod
    def turn(objMod: Mod, blnOn: bool) -> None:
        """Turns one on or off by its name, as most mod managers do. It counts after the next start."""
        pthNew = objMod.pthFile.with_name(f"{objMod.pthFile.name.removesuffix(_OFF)}{'' if blnOn else _OFF}")
        if pthNew != objMod.pthFile:
            os.replace(objMod.pthFile, pthNew)

    def add(self, pthFile: Path) -> None:
        """Puts a file of the user into the folder. One with the same name is replaced, and kept beside."""
        for pthFolder, strEnd in self._places:
            if pthFile.suffix.casefold() == strEnd:
                pthFolder.mkdir(parents=True, exist_ok=True)
                self._keep(pthFolder / pthFile.name)
                shutil.copyfile(pthFile, pthFolder / pthFile.name)
                return
        raise DownloadError(f"A mod for this server ends with {' or '.join(strEnd for _pthFolder, strEnd in self._places)}.")

    def _keep(self, pthOld: Path) -> None:
        """Moves a mod that is replaced out of the way, where somebody finds it again."""
        if pthOld.exists():
            self._pthBefore.mkdir(parents=True, exist_ok=True)
            shutil.move(pthOld, self._pthBefore / pthOld.name)

    # Modrinth

    @property
    def version(self) -> str:
        """Which Minecraft it is, or nothing before the first start."""
        strChosen = self._fncChosen().get("Version", "").strip()
        if strChosen not in ("", "latest"):
            return strChosen
        varNotes = read_json(self._pthRoot / NOTES)
        lstWords = str(varNotes.get("minecraft", "") if isinstance(varNotes, dict) else "").split()
        return lstWords[1] if len(lstWords) > 1 else ""

    def _fits(self) -> tuple[tuple[str, ...], str]:
        """What a mod has to be made for: one of these loaders, and this version."""
        if self.missing or not self.maker:
            raise DownloadError(self.missing or "Modrinth is for servers of Paper and Fabric.")
        if not self.version:
            raise DownloadError("Start the server once, so that it is clear which Minecraft it is.")
        return _LOADERS[self.maker], self.version

    def find(self, strWords: str, intPage: int = 0) -> tuple[int, list[Found]]:
        """Looks for mods that run on this server."""
        tupLoaders, strVersion = self._fits()
        lstAll = [[f"categories:{strLoader}" for strLoader in tupLoaders], [f"versions:{strVersion}"]]
        if self.maker == "fabric":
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
        for objMod in self.here():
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
        pthFolder, strEnd = self._places[0]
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
                self._keep(objOld.pthFile)
            pthNew = pthFolder / (strName if blnOn else f"{strName}{_OFF}")
            self._keep(pthNew)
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
