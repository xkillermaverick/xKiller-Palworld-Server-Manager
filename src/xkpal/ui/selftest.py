"""Opens every page of the built app once. Used by the automatic build, never by people."""

from __future__ import annotations

import logging

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from .pages import PAGES
from .window import Window


def begin(frmWindow: Window) -> None:
    """Opens every page once and closes the app with a code that says if all went well."""
    import discord  # noqa: F401

    from ..core import vault
    from ..core.layout import MAC, WINDOWS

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
    lstNames = [objEntry.strId for objEntry in PAGES if objEntry is not None]

    def step() -> None:
        """Opens the next page, or reports the result after the last one."""
        if lstNames:
            frmWindow.open(lstNames.pop(0))
            QTimer.singleShot(250, step)
        else:
            for strWords in lstFailed:
                print(strWords, flush=True)
            QApplication.exit(3 if lstFailed else 0)

    QTimer.singleShot(500, step)
