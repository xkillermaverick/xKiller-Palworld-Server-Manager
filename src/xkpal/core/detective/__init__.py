"""Works out why the server crashed, from what Palworld and the computer wrote down about it.

``gameside.py`` reads what the server left behind and ``systemside.py`` what the computer noticed.
``setup.py`` knows what changed since the server last ran well. ``verdict.py`` weighs all of it and
says in plain words what happened and what to do.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path

from ..files import from_row, read_json, to_row, write_json

logApp = logging.getLogger(__name__)

KEPT = 40


@dataclass(frozen=True, slots=True)
class CrashFound:
    """Told to the window when the reason of a crash is known."""

    strId: str


@dataclass(frozen=True, slots=True)
class Note:
    """One thing that was found somewhere, in words for people."""

    strWhere: str
    strText: str
    # A short word for the judge, such as "memory". Empty when it is only worth reading.
    strMark: str = ""


@dataclass(slots=True)
class Facts:
    """Everything that is known about one crash before anybody thinks about it."""

    dblAt: float
    dblStarted: float = 0.0
    # Nothing is known when another program started the server.
    intCode: int | None = None
    # The code comes from Windows. Its codes mean other things than the ones of Linux, also with Wine.
    blnWindows: bool = False
    strMessage: str = ""
    strFolder: str = ""
    blnOutOfMemory: bool = False
    # The program files the server was busy with when it fell over, the closest one first.
    lstModules: list[str] = field(default_factory=list)
    lstNotes: list[Note] = field(default_factory=list)
    lstLog: list[str] = field(default_factory=list)
    lstChanges: list[str] = field(default_factory=list)
    lstMods: list[str] = field(default_factory=list)
    # Mods that reported an error at this start, by the name of their folder.
    lstComplained: list[str] = field(default_factory=list)
    intMemory: int = 0
    intTotalMemory: int = 0
    intFreeDisk: int = -1

    @property
    def dblRan(self) -> float:
        """How long the server had been running."""
        return max(0.0, self.dblAt - self.dblStarted) if self.dblStarted else 0.0


@dataclass(slots=True)
class Case:
    """One crash with its explanation, as it is kept and shown."""

    strId: str
    dblAt: float
    strCause: str
    strTitle: str
    strWhy: str
    # What can be done, each with the page that helps. The page is empty when there is none.
    lstSteps: list[list[str]] = field(default_factory=list)
    lstClues: list[list[str]] = field(default_factory=list)
    lstChanges: list[str] = field(default_factory=list)
    lstLog: list[str] = field(default_factory=list)
    strFolder: str = ""
    dblRan: float = 0.0
    # The same words for the same crash, to see if it happened before.
    strMark: str = ""


class Casebook:
    """The crashes of one server, the newest ones only."""

    def __init__(self, pthFile: Path) -> None:
        """Reads what was kept."""
        self._pthFile = pthFile
        self._lckGuard = threading.Lock()
        self._lstCases: list[Case] = []
        varStored = read_json(pthFile)
        for dicRow in varStored if isinstance(varStored, list) else []:
            try:
                self._lstCases.append(from_row(Case, dicRow))
            except TypeError:
                continue

    def all(self) -> list[Case]:
        """Every crash, the newest first."""
        with self._lckGuard:
            return self._lstCases[::-1]

    def add(self, objCase: Case) -> None:
        """Keeps a crash and lets the oldest go."""
        with self._lckGuard:
            self._lstCases = [*self._lstCases, objCase][-KEPT:]
            self._save()

    def clear(self) -> None:
        """Forgets all of them."""
        with self._lckGuard:
            self._lstCases = []
            self._save()

    def again(self, strMark: str, dblSince: float) -> int:
        """How often the same crash happened since a moment."""
        with self._lckGuard:
            return sum(objCase.strMark == strMark and objCase.dblAt >= dblSince for objCase in self._lstCases)

    def _save(self) -> None:
        """Writes the list. A full disk is a common reason to crash, so that must not get in the way."""
        try:
            write_json(self._pthFile, [to_row(objCase) for objCase in self._lstCases])
        except OSError:
            logApp.warning("The crashes could not be written down", exc_info=True)
