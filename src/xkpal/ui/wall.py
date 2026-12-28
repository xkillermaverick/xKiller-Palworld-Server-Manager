"""The line that says if this computer's firewall lets somebody through, with a button that changes it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..core import firewall
from ..core.language import shown
from .widgets import Line, button

if TYPE_CHECKING:
    from .window import Window

_WORDS = {
    True: "The port is allowed.",
    False: "The port is not allowed yet.",
    None: "Only an administrator can see its rules.",
}


class WallLine(Line):
    """Hidden as long as there is no firewall this app knows."""

    def __init__(self, frmWindow: Window, strKind: str = "udp") -> None:
        """Prepares the line for one kind of port."""
        self.btnAllow = button("Allow it", self._allow)
        super().__init__("Firewall", _WORDS[True], self.btnAllow)
        self.frmWindow, self.strKind, self.intPort = frmWindow, strKind, 0
        self.setVisible(False)

    def look(self, intPort: int) -> None:
        """Asks the firewall about a port, unless it was asked about this one before."""
        if intPort == self.intPort:
            return
        self.intPort = intPort
        self.frmWindow.objBridge.run(lambda: firewall.look(intPort, self.strKind), self._show)

    def forget(self) -> None:
        """Nobody has to come through any more."""
        self.intPort = 0
        self.setVisible(False)

    def _show(self, objWall: firewall.Wall | None) -> None:
        """Shows what the firewall said."""
        self.setVisible(objWall is not None and bool(self.intPort))
        if objWall is not None:
            self.lblHelp.setText(shown(_WORDS[objWall.blnOpen]))
            self.btnAllow.setVisible(not objWall.blnOpen)

    def _allow(self) -> None:
        """Lets the port through. The system asks for permission first, which can take a while."""
        intPort = self.intPort
        self.btnAllow.setEnabled(False)
        self.frmWindow.objBridge.run(
            lambda: firewall.allow(intPort, self.strKind),
            lambda _varNothing: self._show(firewall.Wall("", True)),
            fncEnded=lambda: self.btnAllow.setEnabled(True),
        )
