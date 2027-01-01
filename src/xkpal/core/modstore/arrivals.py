"""Waits for a mod that somebody downloads with their browser, and recognizes it when it is complete.

Nexus Mods gives files only to people who are signed in on its website. So the browser gets the file, and this
part finds it in the downloads folder. It never opens another file than the one that was asked for.
"""

from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..addons import Addon
from .archive import ENDINGS
from .goods import Found, ModFile

PATIENCE = 1800  # Seconds that a download may take before nobody waits for it any more.
# What browsers call a file that is not complete.
_UNFINISHED = (".crdownload", ".part", ".partial", ".download", ".opdownload", ".tmp")


@dataclass(slots=True)
class Awaited:
    """One file that somebody went to download."""

    objFound: Found
    objFile: ModFile
    pthFolder: Path
    strReplaces: str = ""
    # The loaders that go in with it.
    tupNeeds: tuple[Addon, ...] = ()
    dblSince: float = field(default_factory=time.time)
    # How large a file was at the last look, because one that still grows is not complete.
    dicSizes: dict[Path, int] = field(default_factory=dict)

    @property
    def over(self) -> bool:
        """Says if it took too long."""
        return time.time() - self.dblSince > PATIENCE

    @property
    def coming(self) -> bool:
        """Says if a browser is busy with something that could be it."""
        try:
            return any(
                pthFile.suffix.lower() in _UNFINISHED and pthFile.stat().st_mtime >= self.dblSince - 5
                for pthFile in self.pthFolder.iterdir()
            )
        except OSError:
            return False

    def _could_be(self, pthFile: Path, intSize: int) -> bool:
        """Says if a file looks like the one. Nexus Mods puts the numbers of the mod and of the moment in its name."""
        blnNumber = re.search(rf"-{re.escape(self.objFound.strId)}-", pthFile.name) is not None
        # The website rounds some sizes to whole kilobytes.
        blnSize = self.objFile.intSize > 0 and abs(intSize - self.objFile.intSize) < 1024
        return blnNumber or blnSize

    def look(self) -> Path | None:
        """The finished file, once it is there."""
        try:
            lstThere = list(self.pthFolder.iterdir())
        except OSError:
            return None
        for pthFile in lstThere:
            if pthFile.suffix.lower() not in ENDINGS:
                continue
            try:
                objState = pthFile.stat()
            except OSError:
                continue
            # The time of the file can be that of the server, so the time it was made counts too.
            blnNew = max(objState.st_mtime, objState.st_ctime) >= self.dblSince - 5
            if not blnNew or not objState.st_size or not self._could_be(pthFile, objState.st_size):
                continue
            blnStill = self.dicSizes.get(pthFile) == objState.st_size
            self.dicSizes[pthFile] = objState.st_size
            if blnStill and not self._unfinished(pthFile):
                return pthFile
        return None

    @staticmethod
    def _unfinished(pthFile: Path) -> bool:
        """Says if a browser keeps a second file beside this one until it is complete, as Firefox does."""
        return any(pthFile.with_name(pthFile.name + strEnding).exists() for strEnding in _UNFINISHED)


def md5_of(pthFile: Path) -> str:
    """The fingerprint that Nexus Mods knows its files by. It only serves to find the name, not to trust the file."""
    objSum = hashlib.md5(usedforsecurity=False)
    with pthFile.open("rb") as filRead:
        while bytPart := filRead.read(1024 * 1024):
            objSum.update(bytPart)
    return objSum.hexdigest()
