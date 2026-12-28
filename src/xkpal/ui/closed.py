"""What stands where a feature is, when it does not work here: disabled for everybody, or part of the commercial license.

One that moved to the commercial license says so once, with the reason and a button to close it. After that it only says
what is required.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QHBoxLayout, QWidget

from ..core import account, free
from ..core.language import shown
from .widgets import button, label

if TYPE_CHECKING:
    from .bridge import Bridge


class Closed(QWidget):
    """Why one feature does not work at the moment. It takes no room while the feature works."""

    def __init__(self, objBridge: Bridge, strSwitch: str, *, blnNamed: bool = False) -> None:
        """Remembers which feature it is about. ``blnNamed`` puts its name in front, where several stand together."""
        super().__init__()
        self._objBridge, self._strSwitch, self._blnNamed = objBridge, strSwitch, blnNamed
        layMain = QHBoxLayout(self)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(12)
        self.lblWhy = label("", "warn")
        self.btnClose = button("Close", self._close)
        layMain.addWidget(self.lblWhy, 1)
        layMain.addWidget(self.btnClose)
        self.refresh()

    def refresh(self) -> None:
        """Looks again how it stands."""
        objEngine = self._objBridge.objEngine
        strWhy = shown(account.refusal(objEngine, self._strSwitch))
        self.lblWhy.setText(f"{shown(free.FREE[self._strSwitch])}: {strWhy}" if self._blnNamed and strWhy else strWhy)
        self.btnClose.setVisible(account.just_moved(objEngine, self._strSwitch))
        self.setVisible(bool(strWhy))

    def _close(self) -> None:
        """The message was read. What stays is what is required."""
        account.close_moved(self._objBridge.objEngine, self._strSwitch)
        self.refresh()
