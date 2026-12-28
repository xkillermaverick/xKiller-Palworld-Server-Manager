"""The icon next to the clock."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from .. import APP_NAME
from ..core import text
from ..core.engine import Snapshot, State
from ..core.events import Event, Kind, Level
from ..core.language import shown
from . import greeting, logo

if TYPE_CHECKING:
    from PySide6.QtGui import QIcon

    from .window import Window

_PLAIN = str.maketrans("<>", "()")


class Tray(QSystemTrayIcon):
    """The icon beside the clock."""

    def __init__(self, frmWindow: Window) -> None:
        """Makes the icon and its menu."""
        super().__init__(logo.icon(), frmWindow)
        self.frmWindow = frmWindow
        self.mnuChoices = QMenu()
        self.write()
        self.setContextMenu(self.mnuChoices)
        self.setToolTip(APP_NAME)
        self.activated.connect(self._clicked)
        self.messageClicked.connect(frmWindow.bring_forward)
        self.blnReady = QSystemTrayIcon.isSystemTrayAvailable()
        if self.blnReady:
            self.show()

    def write(self) -> None:
        """Fills the menu, in the language of the window."""
        frmWindow = self.frmWindow
        objEngine, fncAttempt = frmWindow.objEngine, frmWindow.objBridge.attempt
        self.mnuChoices.clear()
        self.mnuChoices.addAction(shown("Open"), frmWindow.bring_forward)
        self.mnuChoices.addSeparator()
        self.actStart = self.mnuChoices.addAction(shown("Start server"), self.frmWindow.start_server)
        self.actRestart = self.mnuChoices.addAction(
            shown("Restart after a 1 minute warning"), lambda: fncAttempt(lambda: objEngine.restart_server(60))
        )
        self.actStop = self.mnuChoices.addAction(
            shown("Stop after a 1 minute warning"), lambda: fncAttempt(lambda: objEngine.stop_server(60))
        )
        self.actBackUp = self.mnuChoices.addAction(shown("Back up now"), lambda: fncAttempt(objEngine.back_up))
        self.mnuChoices.addSeparator()
        self.mnuChoices.addAction(shown("Close the app"), frmWindow.quit)
        self.show_snapshot(frmWindow.objLatest)

    def _clicked(self, objReason: QSystemTrayIcon.ActivationReason) -> None:
        """Shows the window after a click."""
        if objReason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.frmWindow.bring_forward()

    def show_snapshot(self, objNow: Snapshot) -> None:
        """Shows only the choices that make sense now."""
        blnIdle = objNow.objTask is None
        blnAgreed = self.frmWindow.blnAgreed
        self.actStart.setVisible(blnAgreed and objNow.enmState is State.STOPPED)
        self.actStart.setEnabled(blnIdle)
        blnDistant = self.frmWindow.objEngine.distant
        self.actStop.setVisible(objNow.running)
        self.actRestart.setVisible(blnAgreed and objNow.running and self.frmWindow.objEngine.can_start)
        self.actBackUp.setVisible(blnAgreed and not blnDistant)
        for actEntry in (self.actRestart, self.actStop):
            actEntry.setEnabled(blnIdle)
        self.actBackUp.setEnabled(blnIdle and objNow.enmState is not State.NO_SERVER)
        strWords = (
            "Asleep"
            if objNow.blnAsleep
            else "Not answering"
            if objNow.enmState is State.AWAY
            else objNow.enmState.value.replace("_", " ").capitalize()
        )
        if objNow.running and objNow.objMetrics:
            strWords += f", {text.count(objNow.objMetrics.intPlayers, 'player')}"
        self.setToolTip(shown(f"{self.frmWindow.server_name()[:60]}\n{strWords}"))

    def _show(self, objEvent: Event, varPicture: QIcon | QSystemTrayIcon.MessageIcon) -> None:
        """Hands plain words to the system. Some of them on Linux read what stands between < and > as orders."""
        strTitle, strDetail = (shown(strPart).translate(_PLAIN) for strPart in (objEvent.strTitle, objEvent.strDetail))
        self.showMessage(strTitle, strDetail or APP_NAME, varPicture)

    def tell(self, objEvent: Event) -> None:
        """Only problems and greetings are worth an interruption, and only when the window is out of sight."""
        if not self.blnReady or self.frmWindow.isActiveWindow():
            return
        objPaths = self.frmWindow.objEngine.objPaths
        # With several servers there are several of these icons, and one wish is enough.
        if objEvent.strKind == Kind.GREETING and not objPaths.strProfile:
            icoPicture = greeting.icon(objEvent.strPicture, objPaths.pthRoot)
            self._show(objEvent, icoPicture)
        elif objEvent.strLevel in (Level.ERROR, Level.WARNING):
            self._show(objEvent, QSystemTrayIcon.MessageIcon.Warning)
