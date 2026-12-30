"""Shows the settings for a web server that the user runs, ready to copy."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QComboBox, QPlainTextEdit

from ..core.hosting import ownserver
from ..core.language import shown
from ..core.layout import WINDOWS
from .widgets import Ask, Line, label

if TYPE_CHECKING:
    from .window import Window


class OwnServer(Ask):
    """The choice of a web server, and what belongs into its settings."""

    def __init__(self, frmWindow: Window, dicNames: Mapping[str, int]) -> None:
        """``dicNames`` has the names and the ports they lead to."""
        super().__init__(frmWindow, "Settings for your web server", "It has to run on this computer.", "Copy")
        self.dicNames = dicNames
        self.cboServer = QComboBox()
        for strId, strName in ownserver.SERVERS:
            self.cboServer.addItem(strName, strId)
        self.layFields.addWidget(Line("Web server", "", self.cboServer))
        self.txtSettings = QPlainTextEdit()
        self.txtSettings.setObjectName("log")
        self.txtSettings.setReadOnly(True)
        self.txtSettings.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.txtSettings.setAccessibleName(shown("Settings for your web server"))
        self.txtSettings.setMinimumSize(560, 330)
        self.layFields.addWidget(self.txtSettings)
        self.lblMore = label("", "soft")
        self.layFields.addWidget(self.lblMore)
        self.btnBack.setText(shown("Close"))
        # The window stays open, because the text for another server may be wanted too.
        self.btnGo.clicked.disconnect()
        self.btnGo.clicked.connect(self._copy)
        self.cboServer.currentIndexChanged.connect(lambda _intIndex: self._show())
        self.cboServer.setCurrentIndex(self.cboServer.findData("iis" if WINDOWS else "nginx"))
        self._show()

    def _show(self) -> None:
        """Shows the text for the chosen one."""
        strServer = self.cboServer.currentData()
        self.txtSettings.setPlainText(ownserver.text_for(strServer, self.dicNames))
        self.lblMore.setText(shown(ownserver.certificate_words(strServer, self.dicNames)))
        self.btnGo.setText(shown("Copy"))

    def _copy(self) -> None:
        """Takes the text."""
        QGuiApplication.clipboard().setText(self.txtSettings.toPlainText())
        self.btnGo.setText(shown("Copied"))
