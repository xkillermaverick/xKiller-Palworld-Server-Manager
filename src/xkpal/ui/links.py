"""Opens web pages and folders outside the app, in one place for every page."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from .. import HOMEPAGE

logApp = logging.getLogger(__name__)

USE_GUIDE = f"{HOMEPAGE}/blob/main/COMMERCIAL-USE.md"


def go(strAddress: str) -> bool:
    """Opens a web page in the user's own browser.

    Some addresses are written by strangers, like the ones on the page of a mod. The system would also open a program
    or a file on this computer that way, so only real web addresses are passed on.
    """
    objPage = QUrl(strAddress, QUrl.ParsingMode.StrictMode)
    if objPage.scheme().lower() not in ("http", "https") or not objPage.host():
        logApp.warning("An address that is no web page was not opened: %.200r", strAddress)
        return False
    return QDesktopServices.openUrl(objPage)


def show_place(pthPlace: Path | str) -> bool:
    """Opens a folder or a file of this app with the program the system uses for it."""
    return QDesktopServices.openUrl(QUrl.fromLocalFile(str(pthPlace)))
