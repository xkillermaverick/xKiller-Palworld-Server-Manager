"""The part of the app settings that lets the computer look after the server without this window."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from ..core.language import shown
from ..core.layout import MAC, WINDOWS
from ..core.service import plan
from .widgets import Group, Line, Switch, button

if TYPE_CHECKING:
    from ..core.service.plan import Plan, Status
    from .window import Window

TITLE = "Look after the server from the moment this computer starts"
if WINDOWS:
    _HOW = (
        "Windows does it with a service, also when nobody is signed in. The service has an account of its own that can only "
        "change the folders of this server. Windows asks for permission once."
    )
elif MAC:
    _HOW = (
        "The Mac does it by itself, also when nobody is signed in. It asks for your password when you turn this on or off."
    )
else:
    _HOW = "Linux does it with a service of your own user, also when nobody is signed in. Nothing runs as root."
_ON = "It is set up. While this window is open the service rests, and it goes on when you close the window."
_LOST = "It is set up, but it does not run now."
_MOVED = (
    "Something has moved since then",
    "A folder, a port or the app itself is in another place now. The service has to be told.",
)
_STOPPED = ("The service stopped", "If setting it up again does not help, the log in the app's folder says why.")


class Unattended(Group):
    """A switch for the service, how it is with it, and what it may change."""

    def __init__(self, frmWindow: Window, fncChanged: Callable[[bool], None]) -> None:
        """Starts with a switch that waits until the computer has said how it is."""
        super().__init__("Without this window")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self._fncChanged = fncChanged
        self.chkMain = Switch(TITLE, self.objEngine.unattended)
        self.chkMain.setEnabled(False)
        self.chkMain.toggled.connect(self._turn)
        self.wgtMain = Line(TITLE, _HOW, self.chkMain)
        self.add(self.wgtMain)
        self.wgtOld = Line(*_MOVED, button("Set it up again", self._again, "primary"))
        self.wgtFolders = Line("What the service may change", "")
        for wgtLine in (self.wgtOld, self.wgtFolders):
            self.add(wgtLine)
            wgtLine.hide()

    def look(self) -> None:
        """Asks the computer how it is with the service. That takes a moment, so the window does not wait for it."""
        self.objBridge.run(self._ask, self._show)

    def _ask(self) -> tuple[Status, Plan]:
        """What the computer says, and what the service would need now."""
        objPaths, objSettings = self.objEngine.objPaths, self.objEngine.settings
        return plan.status(objPaths, objSettings), plan.make(objPaths, objSettings)

    def _show(self, tupFound: tuple[Status, Plan]) -> None:
        """Shows how it is."""
        objStatus, objPlan = tupFound
        self._set_switch(objStatus.blnSetUp)
        # What cannot be used here can still be turned off.
        self.chkMain.setEnabled(objStatus.blnSetUp or not objStatus.strProblem)
        strWords = (_ON if objStatus.blnRunning else _LOST) if objStatus.blnSetUp else _HOW
        self._say(objStatus.strProblem or strWords)
        self.wgtOld.setVisible(
            objStatus.blnSetUp and not objStatus.strProblem and (objStatus.blnOld or not objStatus.blnRunning)
        )
        strName, strHelp = _MOVED if objStatus.blnOld else _STOPPED
        self.wgtOld.lblName.setText(shown(strName))
        self.wgtOld.lblHelp.setText(shown(strHelp))
        # Elsewhere the service is this user, who may change more than these folders.
        self.wgtFolders.lblHelp.setText(shown("\n".join(objPlan.lstWrite)))
        self.wgtFolders.lblHelp.show()
        self.wgtFolders.setVisible(WINDOWS and objStatus.blnSetUp)
        self._fncChanged(objStatus.blnSetUp)

    def _set_switch(self, blnOn: bool) -> None:
        """Puts the switch in its place, without doing anything."""
        self.chkMain.blockSignals(True)
        self.chkMain.setChecked(blnOn)
        self.chkMain.dblPlace = 1.0 if blnOn else 0.0
        self.chkMain.blockSignals(False)

    def _say(self, strWords: str) -> None:
        """Changes the explanation under the switch."""
        self.wgtMain.lblHelp.setText(shown(strWords))
        self.chkMain.setAccessibleDescription(shown(strWords))

    def _turn(self, blnOn: bool) -> None:
        """Sets the service up or removes it."""
        self._work(plan.turn_on if blnOn else plan.turn_off, "It is set up." if blnOn else "It is turned off.")

    def _again(self) -> None:
        """Tells the service about the new places."""
        self._work(plan.turn_on, "It is set up again.")

    def _work(self, fncWork: Callable[[object], None], strSaid: str) -> None:
        """Does it out of the way, and looks afterwards what became of it."""
        self.chkMain.setEnabled(False)
        self.wgtOld.wgtControl.setEnabled(False)
        self._say("One moment. The computer may ask you something.")

        def ended() -> None:
            """It worked or it did not. Either way the computer knows best how it is now."""
            self.wgtOld.wgtControl.setEnabled(True)
            self.look()

        self.objBridge.run(lambda: fncWork(self.objEngine), strSaid=strSaid, fncEnded=ended)
