"""Opens every page of the built app once. Used by the automatic build, never by people."""

from __future__ import annotations

import logging

from PySide6.QtCore import QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from ..core import shell
from ..core.layout import WINDOWS
from . import logo
from .pages import PAGES
from .pages.trouble import Trouble
from .window import Window


def check_logo(frmWindow: Window) -> list[str]:
    """Finds places where the logo would be missing, each one said in words."""
    lstMissing = []
    for strPlace, icoShown in (("window", frmWindow.windowIcon()), ("clock", frmWindow.wgtTray.icon())):
        lstMissing += [
            f"The icon for the {strPlace} is empty at {intSize} dots"
            for intSize in (16, 24, 32, 48, 256)
            if logo.empty(icoShown.pixmap(intSize, intSize).toImage())
        ]
    pthIcon = shell.icon_file(frmWindow.objEngine.objPaths)
    if logo.empty(QImage(str(pthIcon))):
        lstMissing.append("The icon for the taskbar was not written")
    if WINDOWS:
        frmWindow.show()
        shell.name_window(int(frmWindow.winId()), frmWindow.objEngine.objPaths)
        pthLink = pthIcon.with_name("Self test.lnk")
        shell.write_shortcut(pthLink, shell.start_command(""), pthIcon, "Self test")
        if not pthLink.is_file():
            lstMissing.append("The shortcut was not written")
    return lstMissing


def begin(frmWindow: Window) -> None:
    """Opens every page once and closes the app with a code that says if all went well."""
    import discord  # noqa: F401

    from ..core import vault
    from ..core.layout import MAC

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
        vault.put("self-test", "x" * 1200)
        if vault.get("self-test") != "x" * 1200:
            lstFailed.append(f"{vault.NAME} did not keep the test value")
        vault.forget("self-test")
        if vault.get("self-test"):
            lstFailed.append(f"{vault.NAME} did not forget the test value")
    lstFailed += check_logo(frmWindow)
    lstNames = [objEntry.strId for objEntry in PAGES if objEntry is not None]

    def step() -> None:
        """Opens the next page, or reports the result after the last one."""
        if lstNames:
            strName = lstNames.pop(0)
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
