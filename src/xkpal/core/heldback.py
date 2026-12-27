"""A closed folder for files a virus scanner warns about. Nothing in it is ever run or deleted without asking."""

from __future__ import annotations

import contextlib
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from .files import PRIVATE, fingerprint, from_row, move_file, read_json, to_row, write_json

logApp = logging.getLogger(__name__)

TRUSTED_KEPT = 500


@dataclass(frozen=True, slots=True)
class ScanChanged:
    """Sent when there is something new to show about scanning."""


@dataclass(slots=True)
class Held:
    """One file in the closed folder, and everything needed to put it where it belongs."""

    strId: str
    strName: str
    strFrom: str
    strSha256: str
    intSize: int
    # What each scanner said: its name, its answer, and its words.
    lstSaid: list[list[str]] = field(default_factory=list)
    strTarget: str = ""
    strThen: str = ""
    strBy: str = ""
    dblAt: float = 0.0


class HeldFiles:
    """The closed folder, and the files the user decided to trust."""

    def __init__(self, pthFolder: Path) -> None:
        """Reads the list. The folder itself is only made when something has to go into it."""
        self._pthFolder = pthFolder
        self._pthList = pthFolder / "held.json"
        self._lckGuard = threading.RLock()
        varRaw = read_json(self._pthList)
        dicRaw = varRaw if isinstance(varRaw, dict) else {}
        self.lstItems: list[Held] = []
        for varRow in dicRaw.get("held") or []:
            with contextlib.suppress(TypeError):
                objHeld = from_row(Held, varRow)
                if self.place(objHeld).is_file():
                    self.lstItems.append(objHeld)
        self._lstTrusted: list[str] = [str(varItem) for varItem in dicRaw.get("trusted") or []]

    def place(self, objHeld: Held) -> Path:
        """Where a held file is. Its ending keeps it from being opened by accident."""
        return self._pthFolder / f"{objHeld.strId}.held"

    def _save(self) -> None:
        """Writes the list down."""
        dicAll = {"held": [to_row(objHeld) for objHeld in self.lstItems], "trusted": self._lstTrusted[-TRUSTED_KEPT:]}
        write_json(self._pthList, dicAll, blnPrivate=True)

    def trusted(self, strSha256: str) -> bool:
        """Says if the user let exactly this file through before."""
        return strSha256 in self._lstTrusted

    def trust(self, strSha256: str) -> None:
        """Remembers that this file is fine, whatever the scanners say."""
        with self._lckGuard:
            if strSha256 not in self._lstTrusted:
                self._lstTrusted.append(strSha256)
                self._save()

    def add(
        self,
        pthFile: Path,
        strName: str,
        strFrom: str,
        lstSaid: list[list[str]],
        *,
        strTarget: str = "",
        strThen: str = "",
        strBy: str = "",
    ) -> Held:
        """Moves a file into the closed folder."""
        objHeld = Held(
            uuid.uuid4().hex,
            strName,
            strFrom,
            fingerprint(pthFile),
            pthFile.stat().st_size,
            lstSaid,
            strTarget,
            strThen,
            strBy,
            time.time(),
        )
        with self._lckGuard:
            self._pthFolder.mkdir(mode=PRIVATE, parents=True, exist_ok=True)
            pthPlace = self.place(objHeld)
            move_file(pthFile, pthPlace)
            with contextlib.suppress(OSError):
                pthPlace.chmod(0o600)  # Not a program any more.
            self.lstItems.append(objHeld)
            self._save()
        return objHeld

    def let_through(self, objHeld: Held) -> Path | None:
        """Puts a file where it belonged and trusts it from now on. Without such a place it is deleted here."""
        with self._lckGuard:
            pthPlace = self.place(objHeld)
            pthTarget = Path(objHeld.strTarget) if objHeld.strTarget else None
            if pthTarget is not None:
                if pthTarget.exists():
                    raise FileExistsError(f"There is already a file called {pthTarget.name} there.")
                if not pthPlace.is_file():
                    raise FileNotFoundError("The file is gone. The antivirus of this computer may have taken it.")
            self.trust(objHeld.strSha256)
            if pthTarget is not None:
                move_file(pthPlace, pthTarget)
            self.delete(objHeld)
        return pthTarget

    def delete(self, objHeld: Held) -> None:
        """Deletes a held file for good."""
        with self._lckGuard:
            with contextlib.suppress(FileNotFoundError):
                self.place(objHeld).unlink()
            if objHeld in self.lstItems:
                self.lstItems.remove(objHeld)
            self._save()
