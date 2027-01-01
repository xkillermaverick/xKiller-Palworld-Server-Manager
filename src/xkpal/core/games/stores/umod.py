"""uMod: plugins for Rust, which Oxide and Carbon both read. Each is one file, and its checksum is published."""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from ...download import DownloadError, download, fetch_json
from ...files import read_json, write_json
from ...modstore.goods import Found
from ...modstore.nexus import moment
from ...tasks import Task
from . import OFF, Store

_SITE = "https://umod.org/plugins"


def _sum(pthFile: Path) -> str:
    """The checksum in the old kind that uMod uses. It finds a damaged file, and the connection says from whom it is."""
    return hashlib.sha1(pthFile.read_bytes(), usedforsecurity=False).hexdigest()


class Umod(Store):
    """The plugins of a server of Rust."""

    strName = "uMod"
    intPage = 10  # Its own number.

    def find(self, strWords: str, intPage: int = 0) -> tuple[int, list[Found]]:
        """Looks for plugins. The most used ones come first."""
        dicAsk = {
            "query": strWords.strip(),
            "page": intPage + 1,
            "sort": "downloads",
            "sortdir": "desc",
            "categories[]": "rust",
        }
        dicSaid = fetch_json(f"{_SITE}/search.json?{urlencode(dicAsk)}")
        try:
            return int(dicSaid["total"]), [self._found(dicOne) for dicOne in dicSaid["data"]]
        except (KeyError, TypeError, ValueError) as excError:
            raise DownloadError("The answer could not be read.") from excError

    @staticmethod
    def _found(dicOne: Mapping[str, Any]) -> Found:
        """One of the answers."""
        return Found(
            strSource="umod",
            strId=str(dicOne["slug"]),
            strName=str(dicOne.get("title") or dicOne["name"]),
            strSummary=str(dicOne.get("description") or ""),
            strAuthor=str(dicOne.get("author") or ""),
            strPage=f"{_SITE}/{dicOne['slug']}",
            intDownloads=int(dicOne.get("downloads") or 0),
            dblUpdated=moment(dicOne.get("latest_release_at_atom")),
        )

    @property
    def _notes(self) -> Path:
        """Which file came from which page. Without it nobody knows, because a file only has its own name."""
        return self.objMods.pthOwn / "umod.json"

    def _came(self) -> dict[str, str]:
        """The pages of what came from here, by file."""
        varNotes = read_json(self._notes)
        return varNotes if isinstance(varNotes, dict) else {}

    def _bring(self, strSlug: str, objTask: Task, *, blnNewOnly: bool) -> str:
        """Gets one plugin into the folder. Gives its file, or nothing when it is there as it is."""
        if not re.fullmatch(r"[a-z0-9-]{1,100}", strSlug):
            raise DownloadError("That mod is not there any more.")
        dicIs = fetch_json(f"{_SITE}/{strSlug}.json")
        strName = str(dicIs.get("name") or "") if isinstance(dicIs, dict) else ""
        strSum = str(dicIs.get("latest_release_version_checksum") or "").lower() if strName else ""
        if not re.fullmatch(r"\w{1,100}", strName) or len(strSum) != 40:
            raise DownloadError("uMod gave an answer this app does not understand.")
        pthFolder = self.objMods.places[0][0]
        pthOff = pthFolder / f"{strName}.cs{OFF}"
        pthNow = pthOff if pthOff.exists() else pthFolder / f"{strName}.cs"
        if blnNewOnly and pthNow.exists() and _sum(pthNow) == strSum:
            return ""
        pthFolder.mkdir(parents=True, exist_ok=True)
        pthPart = pthFolder / f"{strName}.part"
        try:
            download(f"{_SITE}/{strName}.cs", pthPart, objTask, strName=f"{strName}.cs")
            if _sum(pthPart) != strSum:
                raise DownloadError("The download does not match its published checksum, so it was deleted.")
            self.objMods.keep(pthNow)
            os.replace(pthPart, pthNow)
        finally:
            pthPart.unlink(missing_ok=True)
        self._notes.parent.mkdir(parents=True, exist_ok=True)
        write_json(self._notes, self._came() | {strName: strSlug})
        return pthNow.name

    def get(self, strId: str, objTask: Task) -> list[str]:
        """Gets a plugin. What it needs stands on its page, and the server says it too."""
        return [self._bring(strId, objTask, blnNewOnly=False)]

    def update(self, objTask: Task) -> list[str]:
        """Gets the newest version of each that came from here and is still there."""
        lstCame, setHere = [], {objMod.strName for objMod in self.objMods.here()}
        for strName, strSlug in self._came().items():
            if strName in setHere:
                objTask.check()
                lstCame.append(self._bring(strSlug, objTask, blnNewOnly=True))
        return [strOne for strOne in lstCame if strOne]
