"""Follows the server's own output and keeps the app's log small."""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path


def set_up_logging(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        folder / "app.log", maxBytes=1024 * 1024, backupCount=2, encoding="utf-8", delay=True
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)


class LogTail:
    """Reads what was added since last time, without holding the file open."""

    def __init__(self, first_read: int = 128 * 1024, chunk: int = 256 * 1024) -> None:
        self._path: Path | None = None
        self._position = 0
        self._partial = b""
        self._first = first_read
        self._chunk = chunk

    def read(self, path: Path | None) -> tuple[bool, list[str]]:
        """Returns (the file changed, new lines)."""
        fresh = path != self._path
        if fresh:
            self._path, self._partial = path, b""
            self._position = -1
        if path is None:
            return fresh, []
        try:
            size = path.stat().st_size
            if self._position < 0:
                self._position = max(0, size - self._first)
            elif size < self._position:
                self._position = 0
            if size == self._position:
                return fresh, []
            with path.open("rb") as stream:
                stream.seek(self._position)
                data = stream.read(self._chunk)
                self._position = stream.tell()
        except OSError:
            return fresh, []
        *lines, self._partial = (self._partial + data).split(b"\n")
        return fresh, [line.decode("utf-8", errors="replace").rstrip("\r") for line in lines]
