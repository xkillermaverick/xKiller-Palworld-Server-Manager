"""Opens every page of the built app once. Used by the automatic build, never by people."""

from __future__ import annotations

import faulthandler
import logging
import os
import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication, QImage
from PySide6.QtWidgets import QApplication

from ..core import desktop, power
from ..core.layout import MAC, WINDOWS
from ..core.paths import AppPaths
from . import logo
from .pages import PAGES
from .pages.trouble import Trouble
from .window import Window

# Seconds until a test that stands still says where, and ends. The slowest computer needs about 60.
_LONGEST = 200


def check_logo(frmWindow: Window) -> list[str]:
    """Finds places where the logo would be missing, each one said in words."""
    lstMissing = []
    for strPlace, icoShown in (("window", frmWindow.windowIcon()), ("clock", frmWindow.wgtTray.icon())):
        lstMissing += [
            f"The icon for the {strPlace} is empty at {intSize} dots"
            for intSize in (16, 24, 32, 48, 256)
            if logo.empty(icoShown.pixmap(intSize, intSize).toImage())
        ]
    pthIcon = desktop.icon_file(frmWindow.objEngine.objPaths)
    if logo.empty(QImage(str(pthIcon))):
        lstMissing.append("The icon for the taskbar was not written")
    # An update is tried out without a screen. Its window is not a real one, so Windows cannot give it a name.
    if WINDOWS and QGuiApplication.platformName() == "windows":
        frmWindow.show()
        desktop.name_window(int(frmWindow.winId()), frmWindow.objEngine.objPaths)
    return lstMissing + check_places(frmWindow)


def check_places(frmWindow: Window) -> list[str]:
    """Puts the app in the menu and on a desktop, and takes it away again. Says what did not work."""
    objPaths, lstProblems = frmWindow.objEngine.objPaths, []
    # A name of its own, so that neither a real installation nor a second test at the same moment is ever touched.
    strOwn = f"Self test {os.getpid()}"
    objOwn = AppPaths(objPaths.pthRoot, strOwn)
    desktop.set_in_menu(True, objOwn)
    if not desktop.in_menu(strOwn):
        lstProblems.append(f"The app is missing here: {desktop.IN_MENU}")
    desktop.set_on_desktop(True, objPaths.pthRoot, objOwn)
    pthEntry = desktop.on_desktop(objPaths.pthRoot, strOwn)
    if not pthEntry.exists():
        lstProblems.append("The app is not on the desktop")
    desktop.set_on_desktop(False, objPaths.pthRoot, objOwn)
    desktop.set_in_menu(False, objOwn)
    if pthEntry.exists() or desktop.in_menu(strOwn):
        lstProblems.append("The app stayed in the menu or on the desktop")
    objAwake = power.Awake("Self test")
    blnAwake, blnFast = objAwake.hold(), power.full_speed()
    objAwake.let_go()
    logging.getLogger(__name__).info("Kept awake: %s, full speed while hidden: %s", blnAwake, blnFast)
    if (WINDOWS or MAC) and not (blnAwake and blnFast):
        lstProblems.append("The system did not keep the computer awake or the app at full speed")
    logging.getLogger(__name__).info("Pinning is possible (%s): %s", desktop.ON_BAR, desktop.can_pin())
    return lstProblems


def begin(frmWindow: Window) -> None:
    """Opens every page once and closes the app with a code that says if all went well."""
    import discord  # noqa: F401

    from ..core import vault

    if sys.stderr is not None:
        faulthandler.dump_traceback_later(_LONGEST, exit=True)
    lstFailed: list[str] = []

    class Watch(logging.Handler):
        """Collects everything that goes wrong meanwhile."""

        def emit(self, objRecord: logging.LogRecord) -> None:
            """Remembers one error."""
            if objRecord.levelno >= logging.ERROR:
                lstFailed.append(objRecord.getMessage())

    logging.getLogger().addHandler(Watch())
    # Every Windows PC and Mac has a password store. A Linux computer may have none.
    if WINDOWS or MAC or vault.usable():
        # Two copies can be tested at the same moment, and one must not delete or bring back the value of the other.
        strTry = f"self-test-{os.getpid()}"
        vault.put(strTry, "x" * 1200)
        if vault.get(strTry) != "x" * 1200:
            lstFailed.append(f"{vault.NAME} did not keep the test value")
        vault.forget(strTry)
        if vault.get(strTry):
            lstFailed.append(f"{vault.NAME} did not forget the test value")
    lstFailed += check_logo(frmWindow)
    lstNames = [objEntry.strId for objEntry in PAGES if objEntry is not None]

    def step() -> None:
        """Opens the next page, or reports the result after the last one."""
        if lstNames:
            strName = lstNames.pop(0)
            logging.getLogger(__name__).info("Opening the page %s", strName)
            frmWindow.open(strName)
            # A page that fails is replaced by a message, which is good for the user and wrong for this test.
            if isinstance(frmWindow.page, Trouble):
                lstFailed.append(f"The page {strName} could not be built")
            QTimer.singleShot(250, step)
        else:
            for strWords in lstFailed:
                print(strWords, flush=True)
            QApplication.exit(3 if lstFailed else 0)

    QTimer.singleShot(500, step)
