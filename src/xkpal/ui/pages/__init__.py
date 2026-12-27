"""The pages, in the order they are listed. Each one is loaded the first time it is opened."""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..widgets import Page
    from ..window import Window


@dataclass(frozen=True, slots=True)
class Entry:
    id: str
    title: str
    icon: str
    shade: str
    # Needs the server's files, so it is left out when the server is on another computer.
    here: bool = False
    # Pocketpair supports mods on the Windows server only.
    windows: bool = False


PAGES: tuple[Entry | None, ...] = (
    Entry("dashboard", "Dashboard", "gauge", "blue"),
    Entry("players", "Players", "users", "green"),
    Entry("map", "Map", "map", "teal"),
    None,
    Entry("world", "World settings", "globe", "indigo", True),
    Entry("tuneup", "Tune-up", "zap", "yellow", True),
    Entry("backups", "Backups and worlds", "archive", "orange", True),
    Entry("automation", "Automation", "timer", "purple"),
    Entry("mods", "Mods and tools", "puzzle", "pink", True, True),
    None,
    Entry("alerts", "Alerts", "bell", "red"),
    Entry("bot", "Discord bot", "bot", "indigo"),
    Entry("remote", "Remote control", "radio-tower", "blue", True),
    None,
    Entry("console", "Console", "square-terminal", "black", True),
    Entry("server", "Server setup", "server", "gray"),
    Entry("choices", "App settings", "settings", "gray"),
    Entry("about", "About", "info", "blue"),
)


def build(page_id: str, window: Window) -> Page:
    return importlib.import_module(f"{__name__}.{page_id}").create(window)
