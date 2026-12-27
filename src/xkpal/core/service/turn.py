"""Makes sure that only one program looks after a server: one window, or the service.

The lock belongs to an open file, so the system takes it back by itself when the program ends in any way. A window
that finds the service at work leaves a wish. The service then finishes its job, gives the lock away, and takes it back
once the window is closed.
"""

from __future__ import annotations

import contextlib
import os
import platform
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import IO

from ... import APP_NAME

LOCK, WISH = "app.lock", "window.wish"
# Windows locks bytes and not files. This one is far behind the text, so that others can still read who has the lock.
_FAR = 1 << 30
_STEP = 0.1


def _hold(filLock: IO[bytes]) -> bool:
    """Locks an open file for this program, or says that somebody else has it."""
    try:
        if sys.platform == "win32":
            import msvcrt

            filLock.seek(_FAR)
            msvcrt.locking(filLock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(filLock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return False
    return True


class Turn:
    """The right to look after the server of one settings folder."""

    def __init__(self, pthFolder: Path) -> None:
        """Knows where the lock and the wish are. Nothing is taken yet."""
        self._pthLock, self._pthWish = pthFolder / LOCK, pthFolder / WISH
        self._filLock: IO[bytes] | None = None

    @property
    def mine(self) -> bool:
        """Says if this program has it now."""
        return self._filLock is not None

    def take(self, dblSeconds: float = 0.0, fncMeanwhile: Callable[[], bool] | None = None) -> bool:
        """Tries to get it for a while. In between, the caller can do something, and say with False that it is over."""
        dblEnd = time.monotonic() + dblSeconds
        while not self._take_once():
            if time.monotonic() >= dblEnd or (fncMeanwhile is not None and not fncMeanwhile()):
                return False
            time.sleep(_STEP)
        return True

    def _take_once(self) -> bool:
        """Tries to get it once."""
        if self.mine:
            return True
        try:
            intFile = os.open(self._pthLock, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o600)
        except OSError:
            return False
        filLock = os.fdopen(intFile, "r+b")
        if not _hold(filLock) or not self._still_there(filLock):
            filLock.close()
            return False
        # Older versions of the app read this to see if the program is still there.
        filLock.seek(0)
        filLock.truncate()
        filLock.write(f"{os.getpid()}\n{APP_NAME}\n{platform.node()}\n".encode())
        filLock.flush()
        self._filLock = filLock
        return True

    def _still_there(self, filLock: IO[bytes]) -> bool:
        """The one before may have deleted the file between opening it and locking it. Then it is worth nothing."""
        try:
            return os.path.samestat(os.fstat(filLock.fileno()), self._pthLock.stat())
        except OSError:
            return False

    def give_back(self) -> None:
        """Lets somebody else look after the server."""
        filLock, self._filLock = self._filLock, None
        if filLock is None:
            return
        if sys.platform != "win32":
            # It goes while it is still locked, so that nobody can lock a file that is about to disappear.
            with contextlib.suppress(OSError):
                self._pthLock.unlink()
        filLock.close()
        if sys.platform == "win32":
            with contextlib.suppress(OSError):
                self._pthLock.unlink()

    # The wish of a window

    def wished_at(self) -> float:
        """When a window asked for it. Raises OSError when none did."""
        return self._pthWish.stat().st_mtime

    def wish(self) -> None:
        """Asks the service for it."""
        self._pthWish.write_text(str(os.getpid()), encoding="ascii")

    def end_wish(self) -> None:
        """The wish came true, or it is not wanted any more."""
        with contextlib.suppress(OSError):
            self._pthWish.unlink()
