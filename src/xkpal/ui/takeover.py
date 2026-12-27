"""The small window for the moment in which the service lets a window look after the server."""

from __future__ import annotations

from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QVBoxLayout

from .. import APP_NAME
from ..core import themefile
from ..core.paths import AppPaths
from ..core.service.turn import Turn
from ..core.settings import SettingsStore
from . import theme
from .languages import speak
from .widgets import button, label

# Usually it takes a second. Only when it takes longer, a window says why.
_QUIET = 1500
_LOOK = 100


class TakeOver(QDialog):
    """Says what the app waits for. Closing it means that the service goes on."""

    def __init__(self) -> None:
        """Builds the window, without showing it yet."""
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setMinimumWidth(420)
        lblText = label(
            "The service finishes what it is doing now, for example a backup. Then this window takes over.", "soft"
        )
        lblText.setWordWrap(True)
        layAll, layButtons = QVBoxLayout(self), QHBoxLayout()
        layAll.setContentsMargins(24, 22, 24, 20)
        layAll.setSpacing(14)
        layAll.addWidget(label("Taking over from the service", "section"))
        layAll.addWidget(lblText)
        layAll.addStretch()
        layButtons.addStretch()
        layButtons.addWidget(button("Leave it to the service", self.reject))
        layAll.addLayout(layButtons)


def take_over(objTurn: Turn, objPaths: AppPaths) -> bool:
    """Asks the service to make room and waits for it. Says if this window may look after the server now."""
    objChosen = SettingsStore(objPaths.settings).objValue.objInterface
    objApp = QApplication.instance()
    if isinstance(objApp, QApplication):
        theme.load_fonts()
        objApp.setStyle("Fusion")
        speak(objChosen, objPaths)
        objFile = themefile.find(objChosen.strThemeFile, objPaths.themes)
        theme.apply(objApp, objChosen.strTheme, objChosen.strAccent, objChosen.strTouch == "on", objFile)
    frmWait, objLoop = TakeOver(), QEventLoop()
    frmWait.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
    frmWait.rejected.connect(objLoop.quit)
    tmrShow = QTimer(frmWait, singleShot=True, interval=_QUIET)
    tmrShow.timeout.connect(frmWait.show)
    tmrLook = QTimer(frmWait, interval=_LOOK)

    def look() -> None:
        """Tries once more. The wish is renewed, so that the service sees that somebody still waits."""
        objTurn.wish()
        if objTurn.take():
            objLoop.quit()

    tmrLook.timeout.connect(look)
    objTurn.wish()
    tmrShow.start()
    tmrLook.start()
    objLoop.exec()
    tmrLook.stop()
    tmrShow.stop()
    objTurn.end_wish()
    frmWait.hide()
    frmWait.deleteLater()
    return objTurn.mine
