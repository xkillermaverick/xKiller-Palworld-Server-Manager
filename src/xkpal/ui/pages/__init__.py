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
    # Needs the server's files, so it is left out when the server is on another computer.
    here: bool = False
    # Pocketpair supports mods on the Windows server only.
    windows: bool = False


PAGES: tuple[Entry | None, ...] = (
    Entry("dashboard", "Dashboard", "gauge"),
    Entry("players", "Players", "users"),
    Entry("map", "Map", "map"),
    None,
    Entry("world", "World settings", "globe", True),
    Entry("backups", "Backups and worlds", "archive", True),
    Entry("automation", "Automation", "timer"),
    Entry("mods", "Mods and tools", "puzzle", True, True),
    None,
    Entry("alerts", "Alerts", "bell"),
    Entry("bot", "Discord bot", "bot"),
    Entry("remote", "Remote control", "radio-tower", True),
    None,
    Entry("console", "Console", "square-terminal", True),
    Entry("server", "Server setup", "server"),
    Entry("choices", "App settings", "settings"),
    Entry("about", "About", "info"),
)


def build(page_id: str, window: Window) -> Page:
    return importlib.import_module(f"{__name__}.{page_id}").create(window)
