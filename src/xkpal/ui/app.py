"""Opens the window, or brings forward the one that is already open."""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import sys
import threading
from pathlib import Path

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from .. import APP_ID, APP_NAME, __version__
from ..core import autostart, desktop, pieces, power, unpack
from ..core.engine import Engine
from ..core.files import read_json
from ..core.layout import LINUX
from ..core.logs import set_up_logging
from ..core.paths import AppPaths, clean_profile
from . import logo, theme

logApp = logging.getLogger(__name__)

PROVEN = 15000


def _catch_errors() -> None:
    """An error in one button is logged. It must not close the app that looks after the server."""

    def caught(varKind, excError, objTrace) -> None:
        """Writes an unexpected mistake to the log, so that it can be found later."""
        logApp.critical("Unexpected error", exc_info=(varKind, excError, objTrace))

    sys.excepthook = caught
    threading.excepthook = lambda objGiven: caught(objGiven.exc_type, objGiven.exc_value, objGiven.exc_traceback)


def _show_other(strName: str) -> bool:
    """Asks the copy that is already open to show its window. Says if there was one."""
    objLink = QLocalSocket()
    objLink.connectToServer(strName)
    if not objLink.waitForConnected(1000):
        return False
    objLink.write(b"show")
    objLink.waitForBytesWritten(1000)
    return True


def _use_scale(objPaths: AppPaths) -> None:
    """Qt reads this once, before the first window, so it is taken from the settings file early."""
    varSaved = read_json(objPaths.settings)
    dicInterface = varSaved.get("interface") if isinstance(varSaved, dict) else None
    intScale = dicInterface.get("scale") if isinstance(dicInterface, dict) else None
    if isinstance(intScale, int) and intScale != 100 and 70 <= intScale <= 200:
        os.environ["QT_SCALE_FACTOR"] = f"{intScale / 100:.2f}"


def _show_installer() -> None:
    """Holds a name that the installer on Windows looks for. It then asks to close the app before it changes files."""
    if sys.platform == "win32":
        import ctypes

        # The name goes away with the program, so nothing has to be closed.
        ctypes.windll.kernel32.CreateMutexW(None, False, APP_ID)


def show_logo(objApp: QApplication, objPaths: AppPaths) -> None:
    """Puts the logo on every window and in the places the desktop looks for it."""
    logo.use(objPaths.pthRoot)
    objApp.setWindowIcon(logo.icon())
    if not logo.write_icon(desktop.icon_file(objPaths)):
        logApp.warning("The logo could not be written for the taskbar")
    # A test keeps its files in a folder of its own, which the desktop must not remember.
    if objPaths == AppPaths.default(objPaths.strProfile):
        desktop.introduce(objPaths)


def run(objOptions: argparse.Namespace) -> int:
    """Opens the window and stays here until the app closes."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    if objOptions.self_test:
        objPaths = AppPaths(Path(objOptions.self_test).absolute())
    else:
        objPaths = AppPaths.default(clean_profile(objOptions.profile))
    _use_scale(objPaths)
    objApp = QApplication(sys.argv[:1])
    objApp.setApplicationName(APP_NAME)
    objApp.setApplicationVersion(__version__)
    objApp.setDesktopFileName(desktop.menu_entry(objPaths.strProfile).stem if LINUX else APP_ID)
    objApp.setQuitOnLastWindowClosed(False)
    try:
        objPaths.ensure()
    except OSError as excError:
        QMessageBox.critical(None, APP_NAME, f"The app cannot write to its own folder.\n\n{objPaths.pthRoot}\n{excError}")
        return 1

    show_logo(objApp, objPaths)

    strName = "xkpal-" + hashlib.sha256(str(objPaths.pthRoot).lower().encode()).hexdigest()[:24]
    objLock = QLockFile(str(objPaths.pthRoot / "app.lock"))
    objLock.setStaleLockTime(0)
    if not objLock.tryLock(200):
        if _show_other(strName):
            return 0
        QMessageBox.warning(
            None, APP_NAME, "The app is already open, but it is not answering. End it first, then try again."
        )
        return 1

    _show_installer()
    set_up_logging(objPaths.logs, blnShow=bool(objOptions.self_test))
    _catch_errors()
    logApp.info("%s %s", APP_NAME, __version__)
    objEngine = Engine(objPaths)
    theme.load_fonts()
    objApp.setStyle("Fusion")
    objChosen = objEngine.settings.objInterface
    theme.apply(objApp, objChosen.strTheme, objChosen.strAccent, objChosen.strTouch == "on")

    from .window import Window

    frmWindow = Window(objEngine)
    objListener = QLocalServer(objApp)
    QLocalServer.removeServer(strName)
    objListener.listen(strName)

    def asked() -> None:
        """A second copy was started, so this one comes to the front."""
        objLink = objListener.nextPendingConnection()
        if objLink is not None:
            objLink.disconnected.connect(objLink.deleteLater)
            frmWindow.bring_forward()

    objListener.newConnection.connect(asked)
    objApp.styleHints().colorSchemeChanged.connect(lambda _: frmWindow.follow_theme())
    objApp.commitDataRequest.connect(lambda _: frmWindow.save_now())
    objEngine.start()
    power.full_speed()
    if not (objOptions.minimized or objEngine.settings.objInterface.blnStartMinimized) or not frmWindow.tray_ready:
        frmWindow.show()
    if objOptions.updated:
        frmWindow.say(f"Updated to version {__version__}.", "good")
    if objOptions.update_failed:
        frmWindow.say("The update could not be put in place, so nothing was changed.", "bad")
    if objOptions.self_test:
        from .selftest import begin

        begin(frmWindow)
    else:
        QTimer.singleShot(4000, lambda: objEngine.background(lambda: unpack.tidy(objPaths.downloads), "tidy"))
        # After this long without trouble, the launcher may trust this version and its packages.
        QTimer.singleShot(PROVEN, pieces.prove)
        QTimer.singleShot(PROVEN, lambda: objEngine.background(lambda: autostart.refresh(objPaths.strProfile), "autostart"))
    intCode = objApp.exec()
    if not objOptions.self_test:
        pieces.prove()
    objListener.close()
    frmWindow.finish()
    objEngine.close()
    objLock.unlock()
    return intCode
