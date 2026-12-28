"""The servers that are already on this computer, on the page for the first start."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer

from ..core import finder
from ..core.finder import Findings
from ..core.language import shown
from ..core.tasks import Cancelled, Task
from ..core.text import when
from .widgets import Group, Line, button, label

if TYPE_CHECKING:
    from .window import Window

# How often the line that says how far the search is changes.
_EVERY = 300


class FoundServers(Group):
    """Looks for servers, shows them, and can look through every folder when somebody asks for that."""

    def __init__(
        self,
        frmWindow: Window,
        fncUse: Callable[[Path], object],
        fncChoose: Callable[[], object],
        fncKnown: Callable[[Findings], object],
    ) -> None:
        """Begins to look at once. ``fncKnown`` hears about everything that was found."""
        super().__init__("On this computer")
        self.frmWindow, self._fncUse, self._fncChoose, self._fncKnown = frmWindow, fncUse, fncChoose, fncKnown
        self.objFindings = Findings()
        self.objSearch: Task | None = None
        self.lblState = label("Looking for servers.", "soft")
        self.btnMore = button("Search everywhere", self._search)
        self._tmrState = QTimer(self)
        self._tmrState.setInterval(_EVERY)
        self._tmrState.timeout.connect(self._say_state)
        self.destroyed.connect(self._tmrState.stop)
        self._fill(blnReady=False)
        pthOwn = frmWindow.objEngine.objPaths.pthRoot
        frmWindow.objBridge.run(lambda: finder.look(pthOwn), self._show)

    def _show(self, objFindings: Findings) -> None:
        """Shows what was found the quick way."""
        self._add(objFindings)
        self.lblState.setText(shown("" if self.objFindings.lstServers else "No Palworld server was found."))
        self._fill(blnReady=True)

    def _add(self, objFindings: Findings) -> None:
        """Adds what is new to what was known before."""
        setKnown = {objPlace.pthFolder for objPlace in self.objFindings.lstServers}
        self.objFindings.lstServers += [objOne for objOne in objFindings.lstServers if objOne.pthFolder not in setKnown]
        setSteam = set(self.objFindings.lstSteamCmd)
        self.objFindings.lstSteamCmd += [pthOne for pthOne in objFindings.lstSteamCmd if pthOne not in setSteam]
        self._fncKnown(self.objFindings)

    def _fill(self, *, blnReady: bool) -> None:
        """Writes the lines again: the servers first, then what else can be done."""
        # These two stay, only their place changes.
        self.lblState.setParent(None)
        self.btnMore.setParent(None)
        self.empty()
        for objPlace in self.objFindings.lstServers:
            btnUse = button("Use", lambda pthFolder=objPlace.pthFolder: self._fncUse(pthFolder), "primary")
            btnUse.setAccessibleName(shown(f"Use the server in {objPlace.pthFolder}"))
            self.add(Line(str(objPlace.pthFolder), _about(objPlace), btnUse))
        self.add(self.lblState)
        self.lblState.setVisible(bool(self.lblState.text()))
        if blnReady:
            self.add_row(self.btnMore, button("Choose a folder", self._fncChoose), 1)
            self.btnMore.show()

    def _search(self) -> None:
        """Looks through every folder, or stops doing so."""
        if self.objSearch is not None:
            self.objSearch.cancel()
            return
        self.objSearch = objSearch = Task("Searching")
        pthOwn = self.frmWindow.objEngine.objPaths.pthRoot
        self.btnMore.setText(shown("Stop"))
        self._say_state()
        self._tmrState.start()

        def work() -> Findings | None:
            """The search itself."""
            try:
                return finder.look_everywhere(objSearch, pthOwn)
            except Cancelled:
                return None

        self.frmWindow.objBridge.run(work, self._searched, fncEnded=self._ended)

    def _say_state(self) -> None:
        """Says how far the search is."""
        if self.objSearch is not None:
            strWhere = self.objSearch.strDetail
            self.lblState.setText(
                shown(f"Searching: {strWhere}" if strWhere else "Searching every folder. This can take minutes.")
            )
            self.lblState.show()

    def _ended(self) -> None:
        """The search is over, whatever it found."""
        self._tmrState.stop()
        self.objSearch = None
        self.btnMore.setText(shown("Search everywhere"))
        self.lblState.setText("")
        self.lblState.hide()

    def _searched(self, objFindings: Findings | None) -> None:
        """Shows what the long search found."""
        if objFindings is None:
            return
        intBefore = len(self.objFindings.lstServers)
        self._add(objFindings)
        if len(self.objFindings.lstServers) == intBefore:
            self.lblState.setText(shown("Every folder was searched. Nothing more was found."))
        self._fill(blnReady=True)

    def stop(self) -> None:
        """Ends the long search, because nobody waits for it any more."""
        if self.objSearch is not None:
            self.objSearch.cancel()


def _about(objPlace: finder.Place) -> str:
    """What helps to tell one server from another: who runs it, and when it was played."""
    strPlayed = f"Last played {when(objPlace.dblPlayed, blnInside=True)}" if objPlace.dblPlayed else "Never played"
    if objPlace.strWhere == finder.RUNNING:
        return finder.RUNNING
    return f"{objPlace.strWhere}. {strPlayed}" if objPlace.strWhere else strPlayed
