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
    """One page. Several of them can stand behind one name in the list at the side, as tabs."""

    strId: str
    # Its full name, for the search and as its title, and the short one for its tab.
    strTitle: str
    strIcon: str
    strShade: str
    strHub: str
    strTab: str = ""
    # Needs the server's files, so it is left out when the server is on another computer.
    blnHere: bool = False
    # Pocketpair supports mods on the Windows server only.
    blnWindows: bool = False


PAGES: tuple[Entry, ...] = (
    Entry("dashboard", "Dashboard", "gauge", "blue", "dashboard"),
    Entry("players", "Players", "users", "green", "players"),
    Entry("map", "Map", "map", "teal", "map"),
    Entry("console", "Console", "square-terminal", "black", "console", blnHere=True),
    Entry("world", "World settings", "globe", "indigo", "world", "Settings", blnHere=True),
    Entry("tuneup", "Tune-up", "zap", "yellow", "world", "Tune-up", blnHere=True),
    Entry("worldtools", "World tools", "hammer", "teal", "world", "Tools", blnHere=True),
    Entry("backups", "Backups", "archive", "orange", "backups", blnHere=True),
    Entry("mods", "Mods", "puzzle", "pink", "mods", "Mods", blnHere=True, blnWindows=True),
    Entry("paldefender", "PalDefender", "shield", "teal", "mods", "PalDefender", blnHere=True),
    Entry("automation", "Automation", "timer", "purple", "automation", "Schedule"),
    Entry("alerts", "Alerts", "bell", "orange", "automation", "Alerts"),
    Entry("bot", "Bots and commands", "bot", "indigo", "automation", "Bots"),
    Entry("protection", "Protection", "shield-check", "red", "protection"),
    Entry("remote", "Remote control", "radio-tower", "blue", "remote", blnHere=True),
    Entry("servers", "Servers", "layers", "purple", "servers", "Palworld"),
    Entry("games", "Other games", "gamepad-2", "green", "servers", "Other games"),
    Entry("server", "Server setup", "server", "gray", "settings", "Server"),
    Entry("choices", "App settings", "settings", "gray", "settings", "App"),
    Entry("appearance", "Appearance", "palette", "pink", "settings", "Appearance"),
    Entry("transfers", "Downloads", "download", "indigo", "settings", "Downloads"),
    Entry("updates", "Updates", "refresh-cw", "green", "settings", "Updates"),
    Entry("about", "About", "info", "blue", "settings", "About"),
)
BY_ID = {objEntry.strId: objEntry for objEntry in PAGES}
# The icon of each entry in the list at the side, with its color for those who like colored ones. The names and the
# order are in `core/arrangement.py`, as the control panel uses them too.
HUBS = {
    "dashboard": ("gauge", "blue"),
    "players": ("users", "green"),
    "map": ("map", "teal"),
    "console": ("square-terminal", "black"),
    "world": ("globe", "indigo"),
    "backups": ("archive", "orange"),
    "mods": ("puzzle", "pink"),
    "automation": ("timer", "purple"),
    "protection": ("shield-check", "red"),
    "remote": ("radio-tower", "blue"),
    "servers": ("layers", "purple"),
    "settings": ("settings", "gray"),
}


def hub(strPage: str) -> str:
    """The entry at the side that a page belongs to."""
    objEntry = BY_ID.get(strPage)
    return objEntry.strHub if objEntry is not None else strPage


def of_hub(strHub: str, *, blnDistant: bool, blnWindows: bool) -> list[Entry]:
    """The pages behind one entry that there are for this server."""
    return [
        objEntry
        for objEntry in PAGES
        if objEntry.strHub == strHub
        and not (objEntry.blnHere and blnDistant)
        and not (objEntry.blnWindows and not blnWindows)
    ]


def build(strPageId: str, frmWindow: Window) -> Page:
    """Builds a page. Its file is only loaded now, which keeps the start quick."""
    if strPageId.startswith("locked:"):
        from .locked import Locked

        return Locked(frmWindow, strPageId.partition(":")[2])
    try:
        return importlib.import_module(f"{__name__}.{strPageId}").create(frmWindow)
    except Exception as excError:
        # One page that does not work must not take the rest of the app with it.
        logApp.exception("The page %s could not be built", strPageId)
        from .trouble import Trouble

        strTitle = next((objEntry.strTitle for objEntry in PAGES if objEntry.strId == strPageId), strPageId)
        return Trouble(frmWindow, strTitle, excError)
