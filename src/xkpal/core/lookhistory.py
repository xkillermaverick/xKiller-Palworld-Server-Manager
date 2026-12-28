"""The steps back: how the app looked before each change to its look.

They are written down, so they are still there after the app was closed. Moving a slider changes the look many times in
a second, so changes to the same thing that follow each other quickly are one step.
"""

from __future__ import annotations

import time
from copy import deepcopy
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import skin
from .files import read_json, write_json

if TYPE_CHECKING:
    from .settings.app import InterfaceSettings

# What belongs to the look in the settings. All of it goes back together.
LOOK = (
    *("strTheme", "strThemeFile", "strAccent", "strLandscape", "strPicture", "dicLook", "dicColors"),
    *("lstPages", "lstPagesAway", "dicPageNames", "lstCards", "lstCardsAway"),
)
MOST = 30
# Seconds in which another change to the same thing still belongs to the step before.
TOGETHER = 1.5
# So many pictures and videos from before stay on the disk for a step back.
PICTURES = 2


def _now(objInterface: InterfaceSettings) -> dict[str, Any]:
    """The look of this moment."""
    return {strName: deepcopy(getattr(objInterface, strName)) for strName in LOOK}


class LookHistory:
    """Every look from before, and those that were undone."""

    def __init__(self, pthFile: Path) -> None:
        """Reads what is written down. A damaged file is an empty one."""
        self._pthFile = pthFile
        varRow = read_json(pthFile)
        dicRow = varRow if isinstance(varRow, dict) else {}
        self._lstBack, self._lstForward = (self._good(dicRow.get(strKey)) for strKey in ("back", "forward"))
        self._strLast, self._dblLast = "", 0.0

    @staticmethod
    def _good(varLooks: Any) -> list[dict[str, Any]]:
        """Only the looks that have every part, each of the right kind."""
        from .settings.app import InterfaceSettings

        dicKinds = {strName: type(varValue) for strName, varValue in _now(InterfaceSettings()).items()}
        return [
            {strName: varLook[strName] for strName in LOOK}
            for varLook in (varLooks if isinstance(varLooks, list) else [])[-MOST:]
            if isinstance(varLook, dict)
            and all(type(varLook.get(strName)) is enmKind for strName, enmKind in dicKinds.items())
        ]

    @property
    def can_undo(self) -> bool:
        """Says if there is a step back."""
        return bool(self._lstBack)

    @property
    def can_redo(self) -> bool:
        """Says if a step was undone that can be done again."""
        return bool(self._lstForward)

    @property
    def pictures(self) -> set[str]:
        """The user's own pictures and videos that the last steps still need."""
        lstUsed = [dicLook["strPicture"] for dicLook in reversed(self._lstBack) if dicLook["strPicture"]]
        return set(list(dict.fromkeys(lstUsed))[:PICTURES])

    def remember(self, objInterface: InterfaceSettings, strWhat: str = "") -> None:
        """Keeps the look of now, just before it changes. `strWhat` names the thing that will change."""
        dblNow = time.monotonic()
        blnSame = bool(strWhat) and strWhat == self._strLast and dblNow - self._dblLast < TOGETHER
        self._strLast, self._dblLast = strWhat, dblNow
        if blnSame:
            return
        self._lstForward.clear()
        self._lstBack = [*self._lstBack, _now(objInterface)][-MOST:]
        self._write()

    def undo(self, objInterface: InterfaceSettings) -> bool:
        """Goes one step back."""
        return self._go(objInterface, self._lstBack, self._lstForward)

    def redo(self, objInterface: InterfaceSettings) -> bool:
        """Does again what was undone."""
        return self._go(objInterface, self._lstForward, self._lstBack)

    def _go(self, objInterface: InterfaceSettings, lstFrom: list[dict[str, Any]], lstTo: list[dict[str, Any]]) -> bool:
        """Takes the last look of one list, and puts the one of now into the other."""
        dicNow = _now(objInterface)
        # A change that ended where it began is no step anybody would notice.
        while lstFrom and lstFrom[-1] == dicNow:
            lstFrom.pop()
        blnThere = bool(lstFrom)
        if blnThere:
            lstTo.append(dicNow)
            for strName, varValue in lstFrom.pop().items():
                setattr(objInterface, strName, varValue)
            objInterface.dicLook = skin.checked(objInterface.dicLook)
        self._strLast = ""
        self._write()
        return blnThere

    def _write(self) -> None:
        """Writes the steps down."""
        write_json(self._pthFile, {"back": self._lstBack, "forward": self._lstForward})
