"""Opens the window, or brings forward the one that is already open."""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import platform
import sys
import threading
from pathlib import Path

from PySide6.QtCore import SIGNAL, QFile, QObject, QStandardPaths, QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMessageBox

from .. import APP_ID, APP_NAME, __version__, start
from ..core import administrator, agreement, autostart, brand, desktop, pieces, power, preloader, uninstall, unpack
from ..core.engine import Engine
from ..core.files import read_json
from ..core.language import shown
from ..core.layout import LINUX
from ..core.logs import set_up_logging
from ..core.paths import AppPaths, clean_profile
from ..core.service.deputy import Deputy, alive
from ..core.service.turn import Turn
from . import logo, theme
from .languages import speak
from .links import show_place
from .opening import Opening
from .takeover import take_over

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


def _saved_choice(objPaths: AppPaths, strName: str) -> object:
    """One choice about the app itself, from the file, before the settings are opened."""
    varSaved = read_json(objPaths.settings)
    dicInterface = varSaved.get("interface") if isinstance(varSaved, dict) else None
    return dicInterface.get(strName) if isinstance(dicInterface, dict) else None


def _use_scale(objPaths: AppPaths) -> None:
    """Qt reads this once, before the first window, so it is taken from the settings file early."""
    intScale = _saved_choice(objPaths, "scale")
    if isinstance(intScale, int) and intScale != 100 and 70 <= intScale <= 200:
        os.environ["QT_SCALE_FACTOR"] = f"{intScale / 100:.2f}"


def _opens_as_administrator(objPaths: AppPaths, objOptions: argparse.Namespace) -> bool:
    """Starts this app once more as administrator when the user wants that. Says if this copy can end now.

    At sign-in nobody asked for the app, so Windows would show its question out of nowhere. It opens without it then.
    """
    if (
        objOptions.minimized
        or objOptions.asked
        or objOptions.self_test
        or not administrator.may_ask()
        or administrator.all_rights()
    ):
        return False
    lstProfile = ["--profile", objPaths.strProfile] if objPaths.strProfile else []
    try:
        administrator.run_as_administrator(pieces.start_command("--asked", *lstProfile), blnWait=False)
    except administrator.NotAllowed as excError:
        logApp.info("The app opens without administrator rights: %s", excError)
        return False
    return True


def _show_installer() -> None:
    """Holds a name that the installer on Windows looks for. It then asks to close the app before it changes files."""
    if sys.platform == "win32":
        import ctypes

        # The name goes away with the program, so nothing has to be closed.
        ctypes.windll.kernel32.CreateMutexW(None, False, APP_ID)


def leave_icon_alone(objApp: QApplication) -> None:
    """Keeps Qt from asking macOS for the icon of the app whenever a window comes to the front.

    Qt only wants to know if the app has an icon of its own, and it has one. On an Intel Mac with macOS 26 the icon
    service may never answer, and the app then stood still for ever with its first window.
    """
    if sys.platform == "darwin":
        QObject.disconnect(objApp, SIGNAL("focusWindowChanged(QWindow*)"), None, None)


def show_logo(objApp: QApplication, objPaths: AppPaths, pthBrand: Path | None = None) -> None:
    """Puts the logo on every window and in the places the desktop looks for it."""
    logo.use(objPaths.pthRoot, pthBrand)
    objApp.setWindowIcon(logo.icon())
    if not logo.write_icon(desktop.icon_file(objPaths)):
        logApp.warning("The logo could not be written for the taskbar")
    # A test keeps its files in a folder of its own, which the desktop must not remember.
    if objPaths == AppPaths.default(objPaths.strProfile):
        desktop.introduce(objPaths)


def _opening(objPaths: AppPaths, objOptions: argparse.Namespace) -> Opening | None:
    """Shows the start screen, unless it is turned off or the app opens out of sight."""
    if objOptions.minimized or objOptions.self_test or _saved_choice(objPaths, "start_minimized") is True:
        return None
    if _saved_choice(objPaths, "start_screen") is False:
        return None
    if preloader.showing():
        # The program people open has shown its own since the first moment, and ends it when the window is there.
        return None
    wgtOpening = Opening(preloader.own(objPaths.pthRoot)[0] or APP_NAME, str(_saved_choice(objPaths, "theme") or "dark"))
    wgtOpening.start()
    return wgtOpening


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
    leave_icon_alone(objApp)
    objApp.setApplicationName(APP_NAME)
    objApp.setApplicationVersion(__version__)
    objApp.setDesktopFileName(desktop.menu_entry(objPaths.strProfile).stem if LINUX else APP_ID)
    objApp.setQuitOnLastWindowClosed(False)
    try:
        objPaths.ensure()
    except OSError as excError:
        QMessageBox.critical(
            None, APP_NAME, shown(f"The app cannot write to its own folder.\n\n{objPaths.pthRoot}\n{excError}")
        )
        return 1

    show_logo(objApp, objPaths, preloader.own(objPaths.pthRoot)[1])

    strName = "xkpal-" + hashlib.sha256(str(objPaths.pthRoot).lower().encode()).hexdigest()[:24]
    objTurn = Turn(objPaths.pthRoot)
    blnFree = objTurn.take(0.2)
    if not blnFree and _show_other(strName):
        return 0
    if _saved_choice(objPaths, "as_administrator") is True:
        objTurn.give_back()
        if _opens_as_administrator(objPaths, objOptions):
            return 0
        blnFree = objTurn.take(0.2)
    if not blnFree:
        if alive(objPaths.pthRoot).fresh:
            # The service has it, and gives it to a window that asks.
            if not take_over(objTurn, objPaths):
                return 0
        else:
            QMessageBox.warning(
                None,
                APP_NAME,
                shown("The app is already open, but it is not answering. End it first, then try again."),
            )
            return 1

    _show_installer()
    set_up_logging(objPaths.logs, blnShow=bool(objOptions.self_test))
    _catch_errors()
    logApp.info("%s %s on Python %s in %s", APP_NAME, __version__, platform.python_version(), sys.base_prefix)
    objOpening = _opening(objPaths, objOptions)
    objEngine = Engine(objPaths)
    objEngine.use_deputy(Deputy(objPaths.pthRoot))
    theme.load_fonts()
    objApp.setStyle("Fusion")
    objChosen = objEngine.settings.objInterface
    speak(objChosen, objPaths)
    theme.wear(objApp, objChosen, objPaths.themes)
    if objOpening is not None:
        objOpening.step(0.6)

    from .window import Window

    if objOptions.self_test:
        agreement.accept(objPaths, "self-test")
    frmWindow = Window(objEngine)
    objListener = QLocalServer(objApp)
    # Nobody else on this computer may talk to it, and a copy with other rights of the same user still can.
    objListener.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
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
    # A service that made room had its own first moment, so a server that is off was turned off by somebody.
    objEngine.start(blnFirst=not alive(objPaths.pthRoot).fresh)
    power.full_speed()
    if not (objOptions.minimized or objEngine.settings.objInterface.blnStartMinimized) or not frmWindow.tray_ready:
        frmWindow.show()
    if objOpening is not None:
        objOpening.end()
    if objOptions.updated:
        frmWindow.say(f"Updated to version {__version__}.", "good")
    if objOptions.update_failed:
        frmWindow.say("The update could not be put in place, so nothing was changed.", "bad")
    if objOptions.app_changed:
        frmWindow.say(
            "Program files of the last update were changed, so the app uses the ones it was installed with.", "bad"
        )
    if objOptions.python_failed and (objOther := start.read_other()) is not None:
        from .pages.updates import tell_python

        strWhy = (
            f"Python {objOther.strVersion} on this computer had an error, so the built-in one is used. {objOther.strWhy}"
        )
        QTimer.singleShot(0, lambda: tell_python(frmWindow, strWhy))
    if objOptions.self_test:
        from .selftest import begin

        begin(frmWindow)
    else:
        QTimer.singleShot(4000, lambda: objEngine.background(lambda: unpack.tidy(objPaths.downloads), "tidy"))
        # After this long without trouble, the launcher may trust this version and its packages.
        QTimer.singleShot(PROVEN, pieces.prove)
        QTimer.singleShot(PROVEN, lambda: objEngine.background(lambda: _tidy_entries(objPaths), "autostart"))
    intCode = objApp.exec()
    if pieces.is_finished():
        objLook = objEngine.settings.objInterface
        blnWanted, pthLogo = objLook.blnStartScreen and not objLook.blnStartMinimized, brand.logo(objEngine)
        strText = brand.loading(objEngine) if brand.works(objEngine) else ""
        preloader.remember(objPaths.pthRoot, blnWanted, objLook.strTheme, strText, pthLogo)
    if not objOptions.self_test:
        pieces.prove()
    objListener.close()
    frmWindow.finish()
    objEngine.close()
    objTurn.give_back()
    if frmWindow.objLeaving is not None:
        _leave(frmWindow.objLeaving)
    return intCode


def _tidy_entries(objPaths: AppPaths) -> None:
    """Brings up to date what opens the app, after an update or a new name."""
    autostart.refresh(objPaths.strProfile)
    desktop.rename(Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation)), objPaths)


def _leave(objWay: uninstall.Way) -> None:
    """Takes the app off this computer, now that nothing of it is in use."""
    uninstall.tidy()
    if objWay.pthTrash is not None and not QFile.moveToTrash(str(objWay.pthTrash)):
        show_place(objWay.pthTrash.parent)
    uninstall.carry_out(objWay)
