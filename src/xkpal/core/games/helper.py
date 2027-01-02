"""A program of one's own beside a server, such as one that brings computer players into an old game.

Only the host chooses it, in the window. It starts when the server is ready and ends with it, and hears what it needs to
know in the words behind its name: which process the server is, its port, its folder, and how many players to bring.
"""

from __future__ import annotations

import contextlib
import re
import shlex
import subprocess
import threading
from pathlib import Path

import psutil

from ..files import read_json, write_json
from ..layout import WINDOWS

_PLACE = re.compile(r"\{(process|port|folder|players)\}")


def spell(strWords: str, dicFacts: dict[str, str]) -> list[str]:
    """The words behind it, with what they stand for. What is filled in never becomes a second word."""
    try:
        lstWords = [strOne.strip('"') for strOne in shlex.split(strWords, posix=not WINDOWS)]
    except ValueError:
        lstWords = strWords.split()
    return [_PLACE.sub(lambda mchOne: dicFacts[mchOne[1]], strOne) for strOne in lstWords]


class Helper:
    """The program beside one server."""

    def __init__(self, pthKept: Path) -> None:
        """One that still runs from before the app was closed is known again by ``pthKept``."""
        self._pthKept, self._lckOne = pthKept, threading.Lock()
        self._prcIs: psutil.Process | None = None
        self._lstAs: list[str] = []
        dicKept = read_json(pthKept)
        if isinstance(dicKept, dict):
            with contextlib.suppress(psutil.Error, KeyError, TypeError, ValueError):
                prcIs = psutil.Process(int(dicKept["pid"]))
                if prcIs.create_time() == dicKept["started"]:
                    self._prcIs, self._lstAs = prcIs, list(dicKept["as"])

    @property
    def running(self) -> bool:
        """Says if it is there."""
        prcIs = self._prcIs  # Another thread may end it meanwhile.
        with contextlib.suppress(psutil.Error):
            return prcIs is not None and prcIs.is_running() and prcIs.status() != psutil.STATUS_ZOMBIE
        return False

    def look(self, strProgram: str, strWords: str, dicFacts: dict[str, str]) -> str:
        """Starts it, or starts it anew when something about it changed. Gives why that did not work, or nothing.

        One that ended by itself stays away until the next start of the server: it may have done all it had to do.
        """
        with self._lckOne:
            return self._look(strProgram, [strProgram, *spell(strWords, dicFacts)] if strProgram else [])

    def _look(self, strProgram: str, lstAs: list[str]) -> str:
        """The same, while nobody else starts or ends it."""
        if lstAs == self._lstAs:
            return ""
        self._end()
        self._lstAs = lstAs
        if not lstAs:
            return ""
        try:
            self._prcIs = psutil.Popen(lstAs, cwd=Path(strProgram).parent, stdin=subprocess.DEVNULL, close_fds=True)
            write_json(self._pthKept, {"pid": self._prcIs.pid, "started": self._prcIs.create_time(), "as": lstAs})
        except (OSError, psutil.Error) as excError:
            return getattr(excError, "strerror", "") or str(excError)
        return ""

    def end(self) -> None:
        """Ends it, and what it started."""
        with self._lckOne:
            self._end()

    def _end(self) -> None:
        """The same, while nobody else starts or ends it."""
        prcIs, self._prcIs, self._lstAs = self._prcIs, None, []
        if prcIs is None:
            return
        with contextlib.suppress(OSError):
            self._pthKept.unlink(missing_ok=True)
        with contextlib.suppress(psutil.Error):
            lstAll = [*prcIs.children(recursive=True), prcIs]
            for prcOne in lstAll:
                with contextlib.suppress(psutil.Error):
                    prcOne.terminate()
            for prcOne in psutil.wait_procs(lstAll, timeout=3)[1]:
                with contextlib.suppress(psutil.Error):
                    prcOne.kill()
