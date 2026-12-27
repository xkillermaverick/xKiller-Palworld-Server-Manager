"""Opens every page of the built app once. Used by the automatic build, never by people."""

from __future__ import annotations

import logging

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from .pages import PAGES
from .window import Window


def begin(window: Window) -> None:
    import discord  # noqa: F401

    from ..core import vault
    from ..core.layout import MAC, WINDOWS

    failed: list[str] = []

    class Watch(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            if record.levelno >= logging.ERROR:
                failed.append(record.getMessage())

    logging.getLogger().addHandler(Watch())
    # Every Windows PC and Mac has a password store. A Linux computer may have none.
    if WINDOWS or MAC or vault.usable():
        vault.put("self-test", "x" * 1200)
        if vault.get("self-test") != "x" * 1200:
            failed.append(f"{vault.NAME} did not keep the test value")
        vault.forget("self-test")
        if vault.get("self-test"):
            failed.append(f"{vault.NAME} did not forget the test value")
    names = [entry.id for entry in PAGES if entry is not None]

    def step() -> None:
        if names:
            window.open(names.pop(0))
            QTimer.singleShot(250, step)
        else:
            for words in failed:
                print(words, flush=True)
            QApplication.exit(3 if failed else 0)

    QTimer.singleShot(500, step)
