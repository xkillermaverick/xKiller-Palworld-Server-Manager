"""The search box in the sidebar: pages, optional features and world settings."""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from ..core import catalog
from ..core.features import FEATURES

if TYPE_CHECKING:
    from .pages import Entry

# The page each feature is switched on from.
HOMES = {
    "guests": "players",
    "player_log": "players",
    "world_map": "map",
    "mods": "mods",
    "notifications": "alerts",
    "discord_bot": "bot",
    "telegram_bot": "bot",
    "remote": "remote",
    "app_updates": "choices",
}
# Words people use that are not on the page itself.
ALSO = {
    "backups": "restore import convert xbox game pass steam save co-op transfer character",
    "tuneup": "config configuration fixer repair settings file ini engine.ini tick rate ticks fps speed lag rubber banding "
    "60 120 performance threads priority cores optimize tweak",
    "world": "config configuration generator palworldsettings.ini paste copy file",
    "alerts": "pushover telegram slack email ntfy webhook phone notification",
    "bot": "telegram commands token",
    "choices": "theme dark light color startup",
    "server": "port folder install update password firewall",
    "about": "license credits version coffee",
    "console": "log command rcon",
}
MOST = 24


def find(words: Sequence[str], pages: Sequence[Entry], *, world: bool) -> list[tuple[str, str, str, str, str]]:
    """Best matches first: names of pages, then features, then settings by name, then by explanation."""
    entries = {page.id: page for page in pages}

    def fits(text: str) -> bool:
        return all(word in text.lower() for word in words)

    found: dict[str, tuple[str, str, str, str, str]] = {}

    def add(target: str, title: str, page: Entry, note: str) -> None:
        found.setdefault(target, (target, title, page.icon, page.shade, note))

    for page in pages:
        if fits(page.title):
            add(page.id, page.title, page, "Page")
    for feature in FEATURES:
        page = entries.get(HOMES.get(feature.id, "automation"))
        if page is not None and fits(f"{feature.title} {feature.help}"):
            add(f"{page.id}:{feature.title}", feature.title, page, page.title)
    for page in pages:
        if fits(f"{page.title} {ALSO.get(page.id, '')}"):
            add(page.id, page.title, page, "Page")
    if world and "world" in entries:
        for named in (True, False):
            for setting in catalog.SETTINGS:
                if fits(setting.label if named else f"{setting.label} {setting.help} {setting.key}"):
                    add(f"world:{setting.label}", setting.label, entries["world"], "World setting")
    return list(found.values())[:MOST]
