"""How this app looks and behaves, and the servers it looks after."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import QColorDialog, QFileDialog

from ...core import autostart, report
from ...core.layout import SYSTEM
from ...core.paths import AppPaths, clean_profile, is_frozen, profiles
from ..forms import FeatureForm, Form
from ..widgets import Ask, Group, Line, Page, Section, Switch, button, label

if TYPE_CHECKING:
    from ..window import Window


class Choices(Page):
    def __init__(self, window: Window) -> None:
        super().__init__("App settings")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        options = self.engine.settings.interface

        look = Form(self.bridge, "Appearance")
        look.choice(
            "Theme",
            "",
            options,
            "theme",
            (("dark", "Dark"), ("light", "Light"), ("system", f"Same as {SYSTEM}")),
            lambda _: window.use_theme(),
        )
        accents = [("ice", "Ice blue"), ("blue", "Blue"), ("green", "Green")]
        if options.accent.startswith("#"):
            accents.append((options.accent, "Your own"))
        self.accent = look.choice("Accent color", "", options, "accent", accents, lambda _: window.use_theme())
        look.add_row(button("Choose your own color", self._color), 1)
        look.number("Size", "Makes everything smaller or larger the next time the app opens.", options, "scale", "%")
        self.add(look)

        behave = Form(self.bridge, "Opening and closing")
        startup = Switch("Open when I sign in to this computer", autostart.is_on(self.engine.paths.profile))
        startup.toggled.connect(self._startup)
        behave.add(Line("Open when I sign in to this computer", "", startup))
        behave.switch(
            "Start out of sight", "Opens as an icon next to the clock, without this window.", options, "start_minimized"
        )
        behave.switch(
            "Keep running when I close the window",
            "Backups and restarts only happen while the app is running.",
            options,
            "close_to_tray",
        )
        self.add(behave)
        self.add(FeatureForm(self.bridge, "app_updates"))

        others = Group("More servers", "Each extra server opens in its own window, with its own settings.")
        here = self.engine.paths.profile
        names = [name for name in ["", *profiles()] if name != here]
        for name in names:
            line = others.add_row(
                label(name or "The first server"), button("Open", lambda name=name: self._open(name)), joined=False
            )
            line.setStretch(0, 1)
        others.add_row(button("Add a server", self._add), 1, joined=False)
        self.add(others)

        care = Section("Help", "The report leaves out passwords, addresses and player IDs, so it is safe to share.")
        care.add_row(
            button("Save a problem report", self._report),
            button(
                "Open the app's folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.engine.paths.root)))
            ),
            1,
        )
        self.add(care)
        self.finish()

    def _color(self) -> None:
        start = self.engine.settings.interface.accent
        picked = QColorDialog.getColor(
            QColor(start) if start.startswith("#") else QColor("#BFE6FA"), self.window_, "Accent color"
        )
        if not picked.isValid():
            return
        index = self.accent.findText("Your own")
        if index < 0:
            self.accent.addItem("Your own", picked.name())
            index = self.accent.count() - 1
        self.accent.setItemData(index, picked.name())
        if self.accent.currentIndex() == index:
            self.engine.settings.interface.accent = picked.name()
            self.bridge.save_soon()
            self.window_.use_theme()
        else:
            self.accent.setCurrentIndex(index)

    def _startup(self, on: bool) -> None:
        if self.bridge.attempt(lambda: autostart.set_on(on, self.engine.paths.profile)):
            self.engine.settings.interface.start_with_windows = on
            self.bridge.save_soon()

    def _open(self, name: str) -> None:
        command = [sys.executable] if is_frozen() else [sys.executable, "-m", "xkpal"]
        subprocess.Popen([*command, *(["--profile", name] if name else [])], close_fds=True)

    def _add(self) -> None:
        name = Ask.words(self.window_, "Add a server", "The name is only for you.", "Add", hint="Hard mode")
        if not name:
            return
        name = clean_profile(name)
        if not name:
            self.window_.say("Use letters and numbers in the name.", "bad")
            return
        self.bridge.attempt(lambda: AppPaths.default(name).ensure())
        self._open(name)
        self.window_.forget_pages("choices")

    def _report(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self.window_, "Save a problem report", "Palworld manager report.zip", "Zip (*.zip)"
        )
        if path:
            self.bridge.run(lambda: report.save(self.engine, Path(path)), said="Report saved.")


create = Choices
