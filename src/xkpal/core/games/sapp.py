"""Hears the chat of Halo 1. Its server shows nobody what players write, but SAPP tells it to scripts.

So the app puts a small script of its own beside SAPP, which writes each line into ``sapp/outpost.txt``. It is loaded with two
commands in SAPP's ``init.txt``, as its manual says, and taken out again when nobody wants it.
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path

from ..files import write_atomic
from ..paths import asset

GAMES = frozenset(("halo-pc", "halo-ce"))
_LOAD = "lua_load outpost"
_LARGEST = 1_000_000


def there(pthRoot: Path) -> bool:
    """Says if SAPP lies beside this server."""
    with contextlib.suppress(OSError):
        return any(pthFile.name.casefold() == "sapp.dll" for pthFile in pthRoot.iterdir())
    return False


def prepare(pthRoot: Path, blnHear: bool) -> bool:
    """Puts the script in its place, or takes it out. Says if SAPP will load it with the next start."""
    pthInit, pthScript = pthRoot / "sapp" / "init.txt", pthRoot / "sapp" / "lua" / "outpost.lua"
    # Each byte is one sign and comes back as the same one: nobody knows how old such a file is.
    strOld = pthInit.read_bytes().decode("latin-1") if pthInit.is_file() else ""
    lstLines = strOld.replace("\r\n", "\n").split("\n")
    lstWords = [" ".join(strLine.split()).casefold() for strLine in lstLines]
    # Who turned the scripts of SAPP off wants none.
    blnLoad = blnHear and there(pthRoot) and "lua 0" not in lstWords
    lstNew = [strLine for strLine, strWords in zip(lstLines, lstWords, strict=True) if strWords != _LOAD]
    if blnLoad:
        while lstNew and not lstNew[-1].strip():
            lstNew.pop()
        lstNew += [*([] if "lua 1" in lstWords else ["lua 1"]), _LOAD, ""]
        write_atomic(pthScript, asset("outpost.lua").read_bytes())
    else:
        pthScript.unlink(missing_ok=True)
    if (strNew := "\r\n".join(lstNew)) != strOld and (strOld or blnLoad):
        write_atomic(pthInit, strNew.encode("latin-1"))
    return blnLoad


class Notes:
    """What the script wrote."""

    def __init__(self, pthRoot: Path) -> None:
        """What is there already was heard before."""
        self._pthFile = pthRoot / "sapp" / "outpost.txt"
        self._intRead = self._size()

    def _size(self) -> int:
        """How long it is."""
        with contextlib.suppress(OSError):
            return self._pthFile.stat().st_size
        return 0

    def begin(self) -> None:
        """A new start of the server gets a new file."""
        with contextlib.suppress(OSError):
            self._pthFile.unlink(missing_ok=True)
        self._intRead = self._size()

    def fresh(self) -> list[tuple[str, str]]:
        """Who wrote what since the last look."""
        intSize = self._size()
        self._intRead = min(self._intRead, intSize)
        if intSize == self._intRead:
            return []
        with contextlib.suppress(OSError):
            with self._pthFile.open("rb") as filNotes:
                filNotes.seek(max(self._intRead, intSize - _LARGEST))
                bytAll = filNotes.read()
            # A line that is not finished yet waits.
            bytAll = bytAll[: bytAll.rfind(b"\n") + 1]
            self._intRead += len(bytAll)
            if intSize > _LARGEST and self._intRead >= intSize:
                os.truncate(self._pthFile, 0)
                self._intRead = 0
            lstAll = [strLine.split("\t", 1) for strLine in bytAll.decode("utf-8", "replace").splitlines()]
            return [(lstOne[0], lstOne[1]) for lstOne in lstAll if len(lstOne) == 2 and all(lstOne)]
        return []
