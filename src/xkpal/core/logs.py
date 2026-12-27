"""Follows the server's own output and keeps the app's log small."""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path


def set_up_logging(pthFolder: Path, *, blnShow: bool = False) -> None:
    """Writes what the app does to a file of at most three times 1 MB, and shows it too when a test asks for that."""
    pthFolder.mkdir(parents=True, exist_ok=True)
    objHandler = logging.handlers.RotatingFileHandler(
        pthFolder / "app.log", maxBytes=1024 * 1024, backupCount=2, encoding="utf-8", delay=True
    )
    objHandler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logRoot = logging.getLogger()
    logRoot.setLevel(logging.INFO)
    logRoot.addHandler(objHandler)
    if blnShow:
        logRoot.addHandler(logging.StreamHandler())


class LogTail:
    """Reads what was added since last time, without holding the file open."""

    def __init__(self, intFirstRead: int = 128 * 1024, intChunk: int = 256 * 1024) -> None:
        """Reads only the end of a log, and then only what is new."""
        self._pthLocation: Path | None = None
        self._intPosition = 0
        self._bytPartial = b""
        self._intFirst = intFirstRead
        self._intChunk = intChunk

    def read(self, pthLocation: Path | None) -> tuple[bool, list[str]]:
        """Returns (the file changed, new lines)."""
        blnFresh = pthLocation != self._pthLocation
        if blnFresh:
            self._pthLocation, self._bytPartial = pthLocation, b""
            self._intPosition = -1
        if pthLocation is None:
            return blnFresh, []
        try:
            intSize = pthLocation.stat().st_size
            if self._intPosition < 0:
                self._intPosition = max(0, intSize - self._intFirst)
            elif intSize < self._intPosition:
                self._intPosition = 0
            if intSize == self._intPosition:
                return blnFresh, []
            with pthLocation.open("rb") as filStream:
                filStream.seek(self._intPosition)
                bytData = filStream.read(self._intChunk)
                self._intPosition = filStream.tell()
        except OSError:
            return blnFresh, []
        *lstLines, self._bytPartial = (self._bytPartial + bytData).split(b"\n")
        return blnFresh, [bytLine.decode("utf-8", errors="replace").rstrip("\r") for bytLine in lstLines]
