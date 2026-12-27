"""The pages, in the order they are listed. Each one is loaded the first time it is opened."""

from __future__ import annotations

import importlib
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..widgets import Page
    from ..window import Window

logApp = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Entry:
    """One page in the list at the side."""

    strId: str
    strTitle: str
    strIcon: str
    strShade: str
    # Needs the server's files, so it is left out when the server is on another computer.
    blnHere: bool = False
    # Pocketpair supports mods on the Windows server only.
    blnWindows: bool = False


PAGES: tuple[Entry | None, ...] = (
    Entry("dashboard", "Dashboard", "gauge", "blue"),
    Entry("players", "Players", "users", "green"),
    Entry("map", "Map", "map", "teal"),
    Entry("servers", "Servers", "layers", "purple"),
    None,
    Entry("world", "World settings", "globe", "indigo", True),
    Entry("tuneup", "Tune-up", "zap", "yellow", True),
    Entry("backups", "Backups and worlds", "archive", "orange", True),
    Entry("worldtools", "World tools", "hammer", "teal", True),
    Entry("automation", "Automation", "timer", "purple"),
    Entry("mods", "Mods and tools", "puzzle", "pink", True, True),
    Entry("paldefender", "PalDefender", "shield", "teal", True),
    Entry("protection", "Protection", "shield-check", "red"),
    None,
    Entry("alerts", "Alerts", "bell", "orange"),
    Entry("bot", "Bots and commands", "bot", "indigo"),
    Entry("remote", "Remote control", "radio-tower", "blue", True),
    None,
    Entry("console", "Console", "square-terminal", "black", True),
    Entry("server", "Server setup", "server", "gray"),
    Entry("choices", "App settings", "settings", "gray"),
    Entry("transfers", "Downloads", "download", "indigo"),
    Entry("updates", "Updates", "refresh-cw", "green"),
    Entry("about", "About", "info", "blue"),
)


def build(strPageId: str, frmWindow: Window) -> Page:
    """Builds a page. Its file is only loaded now, which keeps the start quick."""
    try:
        return importlib.import_module(f"{__name__}.{strPageId}").create(frmWindow)
    except Exception as excError:
        # One page that does not work must not take the rest of the app with it.
        logApp.exception("The page %s could not be built", strPageId)
        from .trouble import Trouble

        strTitle = next((objEntry.strTitle for objEntry in PAGES if objEntry and objEntry.strId == strPageId), strPageId)
        return Trouble(frmWindow, strTitle, excError)
