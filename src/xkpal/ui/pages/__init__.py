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
    # Needs the server's files, so it is left out when the server is on another computer.
    here: bool = False
    # Pocketpair supports mods on the Windows server only.
    windows: bool = False


PAGES: tuple[Entry | None, ...] = (
    Entry("dashboard", "Dashboard"),
    Entry("players", "Players"),
    Entry("map", "Map"),
    None,
    Entry("world", "World settings", True),
    Entry("backups", "Backups and worlds", True),
    Entry("automation", "Automation"),
    Entry("mods", "Mods and tools", True, True),
    None,
    Entry("alerts", "Alerts"),
    Entry("bot", "Discord bot"),
    Entry("remote", "Remote control", True),
    None,
    Entry("console", "Console", True),
    Entry("server", "Server setup"),
    Entry("choices", "App settings"),
    Entry("about", "About"),
)


def build(page_id: str, window: Window) -> Page:
    return importlib.import_module(f"{__name__}.{page_id}").create(window)
