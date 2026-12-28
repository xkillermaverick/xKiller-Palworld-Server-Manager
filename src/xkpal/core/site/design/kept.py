"""Keeps the website on the disk: what visitors see, the draft somebody works on, earlier versions, and uploaded files."""

from __future__ import annotations

import logging
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from ...files import PRIVATE, move_file, read_json, write_json
from ..people import SiteError
from . import check, starts

logApp = logging.getLogger(__name__)

MOST_VERSIONS = 30
MOST_FILES = 500
# What a browser may show. The first bytes decide, because anybody can give a file another name.
PICTURES = {
    ".png": (b"\x89PNG\r\n\x1a\n", 0, "image/png"),
    ".jpg": (b"\xff\xd8\xff", 0, "image/jpeg"),
    ".gif": (b"GIF8", 0, "image/gif"),
    ".webp": (b"WEBP", 8, "image/webp"),
    ".avif": (b"ftypavif", 4, "image/avif"),
}
FILMS = {".webm": (b"\x1aE\xdf\xa3", 0, "video/webm"), ".mp4": (b"ftyp", 4, "video/mp4")}
SHOWN = {strEnding: tupKind[2] for strEnding, tupKind in {**PICTURES, **FILMS}.items()}
SAVED = "application/octet-stream"


def ending_of(bytFirst: bytes) -> str:
    """The ending that fits the first bytes of a picture or a video. Empty for everything else."""
    for strEnding, (bytMark, intAt, _strType) in {**PICTURES, **FILMS}.items():
        if bytFirst[intAt : intAt + len(bytMark)] == bytMark:
            return strEnding
    return ""


class Kept:
    """The folder of the website."""

    def __init__(self, pthFolder: Path) -> None:
        """Nothing is read before somebody asks."""
        self.pthFolder = pthFolder
        self.pthMedia = pthFolder / "media"
        self._pthLive, self._pthDraft = pthFolder / "live.json", pthFolder / "draft.json"
        self._pthVersions, self._pthNames = pthFolder / "versions", pthFolder / "media.json"
        self._lckGuard = threading.RLock()
        self._dicLive: dict[str, Any] | None = None
        self._tupListed: tuple[tuple[int, int], dict[str, dict[str, Any]]] = ((0, 0), {})

    # What visitors see

    @property
    def live(self) -> dict[str, Any]:
        """The website as visitors see it: the design, when it was published and by whom."""
        with self._lckGuard:
            if self._dicLive is None:
                self._dicLive = self._read(self._pthLive) or self._row(starts.first(), "")
            return self._dicLive

    @staticmethod
    def _row(varDesign: Any, strBy: str) -> dict[str, Any]:
        """A design with a stamp of its own, so a page notices that there is a newer one."""
        return {"at": time.time(), "by": strBy, "stamp": secrets.token_hex(6), "design": check.design(varDesign)}

    @staticmethod
    def _read(pthFile: Path) -> dict[str, Any] | None:
        """Reads a kept design. It is checked again, because somebody may have changed the file by hand."""
        varRow = read_json(pthFile)
        if not isinstance(varRow, dict) or not isinstance(varRow.get("design"), dict):
            return None
        return {
            "at": check.number(varRow.get("at"), 0, 0, 32_503_680_000),
            "by": check.words(varRow.get("by"), 80),
            "stamp": check.words(varRow.get("stamp"), 40) or secrets.token_hex(6),
            "design": check.design(varRow["design"]),
        }

    # The draft

    def draft(self) -> dict[str, Any]:
        """What somebody works on. Without a draft it is what visitors see."""
        with self._lckGuard:
            return self._read(self._pthDraft) or self.live

    @property
    def changed(self) -> bool:
        """Says if there is a draft that visitors do not see yet."""
        return self._pthDraft.exists()

    def save(self, varDesign: Any, strBefore: str, strBy: str) -> dict[str, Any]:
        """Keeps a draft. When two people work on it, the second one hears about it instead of losing the other's work."""
        with self._lckGuard:
            if strBefore != self.draft()["stamp"]:
                raise SiteError("Someone else changed the website. Open the editor again.")
            dicRow = self._row(varDesign, strBy)
            write_json(self._pthDraft, dicRow)
            return dicRow

    def drop(self) -> None:
        """Throws the draft away."""
        with self._lckGuard:
            self._pthDraft.unlink(missing_ok=True)

    def publish(self, strBy: str) -> dict[str, Any]:
        """Shows the draft to visitors. What they saw before becomes an earlier version."""
        with self._lckGuard:
            dicDraft, dicBefore = self.draft(), self.live
            if self._pthLive.exists():
                self._pthVersions.mkdir(PRIVATE, True, True)
                write_json(self._pthVersions / f"{dicBefore['at']:.0f}-{dicBefore['stamp']}.json", dicBefore)
            self._dicLive = {**dicDraft, "at": time.time(), "by": strBy, "stamp": secrets.token_hex(6)}
            write_json(self._pthLive, self._dicLive)
            self._pthDraft.unlink(missing_ok=True)
            for pthOld in self._files()[MOST_VERSIONS:]:
                pthOld.unlink(missing_ok=True)
            return self._dicLive

    # Earlier versions

    def _files(self) -> list[Path]:
        """The earlier versions, newest first."""
        return sorted(self._pthVersions.glob("*.json"), reverse=True) if self._pthVersions.is_dir() else []

    def versions(self) -> list[dict[str, Any]]:
        """When each earlier version was published, and by whom."""
        lstRows = []
        for pthFile in self._files():
            varRow = read_json(pthFile)
            if isinstance(varRow, dict):
                intPages = len(varRow.get("design", {}).get("pages", []))
                lstRows.append(
                    {"id": pthFile.stem, "at": varRow.get("at", 0), "by": varRow.get("by", ""), "pages": intPages}
                )
        return lstRows

    def version(self, strId: str) -> dict[str, Any]:
        """One earlier version."""
        for pthFile in self._files():
            if pthFile.stem == strId and (dicRow := self._read(pthFile)):
                return dicRow
        raise SiteError("That version is gone.")

    # Uploaded files

    def names(self) -> dict[str, dict[str, Any]]:
        """Every uploaded file with the name it had, its size and when it came."""
        return {strId: dicOne for strId, dicOne in self._listed().items() if (self.pthMedia / strId).is_file()}

    def _listed(self) -> dict[str, dict[str, Any]]:
        """The list of files. It is read again only after it changed, because every picture on a page asks for it."""
        try:
            objStat = self._pthNames.stat()
        except OSError:
            return {}
        tupStamp = objStat.st_mtime_ns, objStat.st_size
        if self._tupListed[0] != tupStamp:
            varNames = read_json(self._pthNames)
            dicNames = varNames if isinstance(varNames, dict) else {}
            dicGood = {
                strId: dicOne for strId, dicOne in dicNames.items() if check.media(strId) and isinstance(dicOne, dict)
            }
            self._tupListed = tupStamp, dicGood
        return self._tupListed[1]

    def take(self, pthPart: Path, strName: str, *, blnAny: bool) -> dict[str, Any]:
        """Takes in a file that arrived. Without `blnAny` it has to be a picture or a video."""
        with pthPart.open("rb") as filPart:
            strEnding = ending_of(filPart.read(16))
        if not strEnding and not blnAny:
            raise SiteError("This is not a PNG, JPEG, WebP, GIF or AVIF picture, or a WebM or MP4 video.")
        with self._lckGuard:
            dicNames = self.names()
            if len(dicNames) >= MOST_FILES:
                raise SiteError(f"There are {MOST_FILES} files already. Delete some first.")
            strOwn = "".join(strOne for strOne in Path(strName).suffix.lower()[1:9] if strOne.isascii() and strOne.isalnum())
            # What cannot be shown never gets an ending that would let a browser show it.
            strEnding = strEnding or (f".{strOwn}" if strOwn and f".{strOwn}" not in SHOWN else ".bin")
            strId = secrets.token_hex(8) + strEnding
            self.pthMedia.mkdir(PRIVATE, True, True)
            intSize = pthPart.stat().st_size
            move_file(pthPart, self.pthMedia / strId)
            dicNames[strId] = {"name": check.words(Path(strName).name, 200), "size": intSize, "at": time.time()}
            write_json(self._pthNames, dicNames)
            return {"id": strId, "kind": kind_of(strId), **dicNames[strId]}

    def files(self) -> list[dict[str, Any]]:
        """Every uploaded file, newest first, and if a page uses it."""
        setUsed = check.used_media([self.live["design"], self.draft()["design"]])
        lstRows = [
            {"id": strId, "kind": kind_of(strId), "used": strId in setUsed, **dicOne}
            for strId, dicOne in self.names().items()
        ]
        return sorted(lstRows, key=lambda dicOne: -float(dicOne.get("at", 0)))

    def forget(self, strId: str) -> str:
        """Deletes an uploaded file, and gives the name it had."""
        with self._lckGuard:
            dicNames = self.names()
            if strId not in dicNames:
                raise SiteError("That file is gone.")
            strName = str(dicNames.pop(strId).get("name", ""))
            (self.pthMedia / strId).unlink(missing_ok=True)
            write_json(self._pthNames, dicNames)
            return strName

    def media(self, strId: str) -> tuple[Path, str, str]:
        """Where an uploaded file is, what kind it is, and the name to save it under."""
        dicOne, pthFile = self._listed().get(strId), self.pthMedia / strId
        if dicOne is None or not pthFile.is_file():
            raise SiteError("That file is gone.")
        return pthFile, SHOWN.get(pthFile.suffix, SAVED), str(dicOne.get("name", strId))


def kind_of(strId: str) -> str:
    """Picture, video or file."""
    strEnding = Path(strId).suffix
    return "picture" if strEnding in PICTURES else "video" if strEnding in FILMS else "file"
