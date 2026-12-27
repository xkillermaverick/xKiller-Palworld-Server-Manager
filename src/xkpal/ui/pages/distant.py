"""A server that runs on another computer, reached through Palworld's own control connection."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QLineEdit

from ..checks import FileCheck
from ..forms import Form, Number
from ..ways import PanelLink
from ..widgets import Ask, Card, Line, Page, Section, button, label

if TYPE_CHECKING:
    from ..window import Window

CONNECT_HELP = (
    "On the server, set an admin password and turn on REST API under World settings, Network. "
    "Use this at home or over a VPN. The connection is not encrypted, so never open it to the internet."
)


class Connect(Form):
    """The address and password of the other computer."""

    def __init__(self, frmWindow: Window) -> None:
        """Shows the fields for a server on another computer."""
        super().__init__(frmWindow.objBridge)
        self.frmWindow, self.objEngine = frmWindow, frmWindow.objEngine
        objServer = self.objEngine.settings.objServer
        self.txtAddress = QLineEdit(objServer.strAddress)
        self.txtAddress.setPlaceholderText("192.168.1.20")
        self.txtAddress.setMaxLength(253)
        self.txtAddress.setMinimumWidth(280)
        self.add(Line("Address", "", self.txtAddress))
        self.numPort = Number()
        self.numPort.setRange(1, 65535)
        self.numPort.setValue(objServer.intControlPort)
        self.add(Line("REST API port", "", self.numPort))
        self.txtPassword = QLineEdit()
        self.txtPassword.setEchoMode(QLineEdit.EchoMode.Password)
        self.txtPassword.setMinimumWidth(280)
        self.txtPassword.returnPressed.connect(self._connect)
        self.add(Line("Admin password", "", self.txtPassword))
        self.btnGo = button("Connect", self._connect)
        self.add_row(self.btnGo, 1)

    def _connect(self) -> None:
        """Tries the connection before anything is kept."""
        strAddress, intPort, strPassword = self.txtAddress.text(), self.numPort.value(), self.txtPassword.text()
        if not strAddress.strip() or not strPassword:
            self.frmWindow.say("Type the address and the admin password first.", "bad")
            return
        self.txtPassword.clear()

        def done(objInfo) -> None:
            """It works: opens the pages for this server."""
            self.frmWindow.reload()
            self.frmWindow.say(f"Connected to {objInfo.strName or 'the server'}.", "good")

        self.frmWindow.objBridge.run(lambda: self.objEngine.use_distant(strAddress, intPort, strPassword), done)


class Distant(Page):
    """The setup page for a server on another computer."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Server setup")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        wgtThere = Section("Server on another computer", CONNECT_HELP)
        wgtThere.add(Connect(frmWindow))
        self.add(wgtThere)
        self.add(PanelLink(frmWindow))
        pnlLimits = Card("What works from here")
        pnlLimits.layOuter.setSpacing(8)
        pnlLimits.add(label("You can see players and the map, send messages, save, stop, kick and ban."))
        pnlLimits.add(
            label(
                "Starting and updating need AMP or a panel, connected here. Backups, mods and world settings have to be done "
                "on the computer that runs it."
            )
        )
        self.add(pnlLimits)
        pnlLeave = Card("Stop using this server", "The server itself is not changed.")
        pnlLeave.add_row(button("Disconnect", self._leave, "danger"), 1)
        self.add(pnlLeave)
        self.pnlFiles = FileCheck(frmWindow)
        self.add(self.pnlFiles)
        self.finish()

    def shown(self) -> None:
        """The page is seen: checks this app's own files."""
        self.pnlFiles.look()

    def _leave(self) -> None:
        """Stops looking after this server, after asking."""
        if Ask.sure(
            self.frmWindow, "Disconnect from this server?", "The saved password is removed.", "Disconnect", blnDanger=True
        ) and self.objBridge.attempt(self.objEngine.leave_distant):
            self.frmWindow.strCurrent = "dashboard"
            self.frmWindow.reload()


create = Distant
