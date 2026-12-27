"""Mods on the server, and the community tools that go with them."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from ...core import addons, mods
from ..forms import FeatureForm
from ..widgets import EDGE, Ask, Group, Line, Page, Picked, Switch, Table, button, label

if TYPE_CHECKING:
    from ..window import Window


class Tool(QWidget):
    """One community tool: what it is, who made it, and whether it is installed."""

    def __init__(self, page: Mods, addon: addons.Addon) -> None:
        super().__init__()
        self.page, self.addon = page, addon
        across = QHBoxLayout(self)
        across.setContentsMargins(*EDGE)
        across.setSpacing(10)
        words = QVBoxLayout()
        words.setSpacing(1)
        words.addWidget(label(addon.name, "name"))
        words.addWidget(label(addon.help, "soft"))
        self.state = label("", "soft")
        words.addWidget(self.state)
        across.addLayout(words, 1)
        site = button("Website", lambda: QDesktopServices.openUrl(QUrl(addon.page)), "link")
        site.setAccessibleName(f"{addon.name} website")
        self.remove = button("Remove", self._remove)
        self.install = button("Install", self._install)
        for item in (site, self.remove, self.install):
            across.addWidget(item)

    def refresh(self, idle: bool) -> None:
        engine = self.page.engine
        have = engine.addons.version(self.addon, engine.layout)
        self.state.setText(
            f"License: {self.addon.license}. " + (f"Version {have} is installed." if have else "Not installed.")
        )
        self.install.setText("Update" if have else "Install")
        self.install.setEnabled(idle and engine.layout is not None)
        self.remove.setVisible(bool(have))
        self.remove.setEnabled(idle)

    def _install(self) -> None:
        running = self.addon is not addons.SAVE_TOOLS and self.page.window_.latest.running
        note = "The server restarts to load it. " if running else ""
        if Ask.sure(
            self.page.window_,
            f"Get {self.addon.name}?",
            f"{note}It is downloaded from its authors' own GitHub page and checked before it is unpacked. "
            "It is not part of this app, so ask its authors for help with it.",
            "Get it",
        ):
            self.page.bridge.attempt(lambda: self.page.engine.install_addon(self.addon))

    def _remove(self) -> None:
        if Ask.sure(
            self.page.window_, f"Remove {self.addon.name}?", "Its own settings and logs stay.", "Remove", danger=True
        ):
            self.page.bridge.run(lambda: self.page.engine.remove_addon(self.addon), lambda _: self.page.again())


class Mods(Page):
    def __init__(self, window: Window) -> None:
        super().__init__("Mods and tools")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        tools = Group("Community tools", "Made by other people, and installed only when you ask for them.")
        self.tools = [Tool(self, addon) for addon in addons.ALL]
        for tool in self.tools:
            tools.add(tool)
        self.add(tools)

        form = FeatureForm(self.bridge, "mods", lambda _on: self.again())
        self.allowed = Switch("Load Workshop mods")
        self.allowed.toggled.connect(self._allow)
        form.inside.add(Line("Load Workshop mods", "Palworld's own switch for mods from the Steam Workshop.", self.allowed))
        self.table = Table(
            [
                ("Mod", lambda m: m.name, lambda m: m.name.lower()),
                ("Kind", lambda m: m.kind, lambda m: m.kind),
                ("Version", lambda m: m.version, None),
                ("State", self._state, None),
            ],
            "No mods found.",
            icon="puzzle",
            height=300,
            name="Mods",
        )
        form.inside.add(self.table)
        self.flip = button("Turn on", self._flip)
        self.remove = button("Remove", self._remove, "danger")
        form.inside.add(
            Picked(
                self.table,
                "Choose a mod to turn it on or off, or to remove it.",
                self.flip,
                button("Show in folder", self._show),
                self.remove,
                always=[button("Add from a file", self._add)],
            ),
            joined=True,
        )
        form.inside.add(
            label(
                "Changes take effect at the next restart. Mods can break when Palworld updates, so make a backup first.",
                "soft",
            )
        )
        self.table.picked.connect(self._picked)
        self.add(form)
        self.finish()
        self._seen: object = None

    @staticmethod
    def _state(mod: mods.Mod) -> str:
        if not mod.server_ready:
            return "Players only"
        return "On" if mod.enabled else "Off"

    def again(self) -> None:
        self._seen = None
        self.refresh()

    def refresh(self) -> None:
        idle = self.window_.latest.task is None
        for tool in self.tools:
            tool.refresh(idle)
        layout = self.engine.layout
        if not self.engine.settings.features.get("mods") or layout is None:
            return
        self._picked()
        state = (layout, idle)
        if state != self._seen:
            self._seen = state
            self.bridge.run(lambda: (mods.list_mods(layout), mods.mods_allowed(layout)), self._fill)

    def _fill(self, found: tuple[list[mods.Mod], bool]) -> None:
        self.table.fill(found[0])
        self.allowed.blockSignals(True)
        self.allowed.setChecked(found[1])
        self.allowed.place = float(found[1])
        self.allowed.blockSignals(False)

    def _picked(self) -> None:
        mod = self.table.current
        self.flip.setEnabled(mod is not None and mod.can_switch)
        self.flip.setText("Turn off" if mod is not None and mod.enabled else "Turn on")
        self.remove.setEnabled(mod is not None and mod.kind not in ("Mod loader", "Anti-cheat"))

    def _allow(self, on: bool) -> None:
        self.bridge.run(lambda: mods.set_mods_allowed(self.engine.layout, on), lambda _: self.again())

    def _flip(self) -> None:
        mod = self.table.current
        self.bridge.run(lambda: mods.set_enabled(self.engine.layout, mod.package, not mod.enabled), lambda _: self.again())

    def _show(self) -> None:
        place = self.table.current.location
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(place if place.is_dir() else place.parent)))

    def _add(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self.window_, "Choose a mod", "", "Mods (*.zip *.pak)")
        if path:
            self.bridge.run(
                lambda: mods.add_file(self.engine.layout, Path(path)),
                lambda added: (
                    self.again(),
                    self.window_.say(f"Added {', '.join(added)}. It loads at the next restart.", "good"),
                ),
            )

    def _remove(self) -> None:
        mod = self.table.current
        if Ask.sure(self.window_, f"Remove {mod.name}?", "Its files are deleted from the server.", "Remove", danger=True):
            self.bridge.run(lambda: mods.remove(self.engine.layout, mod), lambda _: self.again())


create = Mods
