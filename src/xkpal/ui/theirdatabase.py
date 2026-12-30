"""The choice between the app's own database and one that was on this computer before."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QLineEdit, QSpinBox

from ..core.hosting.kit import KitError
from ..core.language import shown
from ..core.programs import ProgramError
from ..core.tasks import Task
from ..core.websites.theirs import new_account
from .widgets import Ask, Group, Line, Option, button, label

if TYPE_CHECKING:
    from ..core.parts.websites import Websites
    from .window import Window


class DatabaseChoice(Ask):
    """Two choices, and the account for the second one. It stays open until the account works."""

    def __init__(self, frmWindow: Window, objWork: Websites) -> None:
        """Shows what is used now."""
        super().__init__(frmWindow, "Database", "", "Save")
        self.setMinimumWidth(560)
        self.frmWindow, self.objWork, objOptions = frmWindow, objWork, objWork.options
        self.wgtOurs = Option("MariaDB, by the app", "Starts and ends with your websites.", lambda: self._pick(False))
        self.wgtTheirs = Option("One that was here before", "MySQL or MariaDB on this computer.", lambda: self._pick(True))
        self.layFields.addWidget(self.wgtOurs)
        self.layFields.addWidget(self.wgtTheirs)
        self.pnlAccount = Group("")
        self.numPort = QSpinBox()
        self.numPort.setRange(1, 65535)
        self.numPort.setValue(objOptions.intTheirPort)
        self.txtUser, self.txtPassword = QLineEdit(objOptions.strTheirUser), QLineEdit()
        self.txtPassword.setEchoMode(QLineEdit.EchoMode.Password)
        for strTitle, wgtBox in (("Port", self.numPort), ("User", self.txtUser), ("Password", self.txtPassword)):
            wgtBox.setMinimumWidth(230)
            self.pnlAccount.add(Line(strTitle, "", wgtBox))
        self.pnlAccount.add(
            Line("No account for the app yet?", "One command in a terminal makes it.", button("Copy command", self._copy))
        )
        self.layFields.addWidget(self.pnlAccount)
        self.lblCopied = label("Copied. Run it in a terminal, then press Save.", "good")
        self.lblCopied.hide()
        self.layFields.addWidget(self.lblCopied)
        self.btnGo.clicked.disconnect()
        self.btnGo.clicked.connect(self._go)
        self._pick(objOptions.blnTheirs)

    def _pick(self, blnTheirs: bool) -> None:
        """Marks one, and shows what it needs."""
        self.blnTheirs = blnTheirs
        self.wgtOurs.chkMark.setChecked(not blnTheirs)
        self.wgtTheirs.chkMark.setChecked(blnTheirs)
        self.pnlAccount.setVisible(blnTheirs)
        self.lblCopied.setVisible(False)
        self.fit()

    def _tell(self, strProblem: str) -> None:
        """Says what went wrong."""
        self.lblProblem.setText(shown(strProblem))
        self.lblProblem.setVisible(bool(strProblem))
        self.fit()

    def _copy(self) -> None:
        """Copies the command, and fills in the account that it makes."""
        try:
            strUser, strPassword, strCommand = new_account()
        except KitError as excError:
            self._tell(str(excError))
            return
        self.txtUser.setText(strUser)
        self.txtPassword.setText(strPassword)
        QGuiApplication.clipboard().setText(strCommand)
        self.lblCopied.show()
        self._tell("")

    def _go(self) -> None:
        """Tries the choice on another thread. Nothing else can be pressed meanwhile."""
        blnTheirs, intPort = self.blnTheirs, self.numPort.value()
        strUser, strPassword = self.txtUser.text().strip(), self.txtPassword.text()
        if blnTheirs and not (strUser and strPassword):
            self._tell("Type in the user and the password.")
            return
        self._tell("")
        self.btnGo.setEnabled(False)

        def work() -> str:
            """The slow part. A problem comes back in words, because it belongs into this window."""
            try:
                if blnTheirs:
                    self.objWork.use_theirs(intPort, strUser, strPassword, Task("Trying the account"))
                elif self.objWork.options.blnTheirs:
                    self.objWork.use_ours()
            except (KitError, OSError, ProgramError) as excError:
                return str(excError)
            return ""

        def ended(strProblem: str) -> None:
            """Closes, or says what was wrong."""
            self.btnGo.setEnabled(True)
            if strProblem:
                self._tell(strProblem)
            else:
                self.accept()

        self.frmWindow.objBridge.run(work, ended)


def choose(frmWindow: Window, objWork: Websites) -> None:
    """Asks which database the websites use."""
    DatabaseChoice(frmWindow, objWork).exec()
