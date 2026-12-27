"""How this app looks and behaves, and the servers it looks after."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import QColorDialog, QFileDialog

from ...core import autostart, report
from ...core.layout import SYSTEM
from ...core.paths import AppPaths, clean_profile, is_frozen, profiles
from .. import sky, theme
from ..forms import FeatureForm, Form
from ..looks import OWN, Gallery, Swatches, paint_scene, paint_theme
from ..widgets import Ask, Card, Group, Line, Page, Switch, button, label

if TYPE_CHECKING:
    from ..window import Window


class Choices(Page):
    def __init__(self, window: Window) -> None:
        super().__init__("App settings")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        options = self.engine.settings.interface

        look = Form(self.bridge, "Appearance")
        themes = [
            ("light", "Light", paint_theme),
            ("dark", "Dark", paint_theme),
            ("system", f"Same as {SYSTEM}", paint_theme),
        ]
        look.add(Line("Theme", "", Gallery("Theme", themes, options.theme, self._theme), stacked=True))
        self.colors = Swatches(options.accent, self._accent)
        look.add(Line("Accent color", "Used for what is chosen and for the main button.", self.colors, stacked=True))
        scenes = [(key, name, paint_scene) for key, (name, _, _) in sky.LANDSCAPES.items()]
        self.scenes = Gallery(
            "Landscape", [*scenes, ("own", "Your picture", self._paint_own)], options.landscape, self._scene
        )
        look.add(
            Line(
                "Landscape",
                "The view behind the server's name. The sky always shows how the server is doing.",
                self.scenes,
                stacked=True,
            )
        )
        look.choice(
            "Touch controls",
            "Larger buttons and rows. Automatic follows what you use, also when you control this computer from a phone.",
            options,
            "touch",
            [("auto", "Automatic"), ("on", "Always"), ("off", "Never")],
            lambda _: self.window_.use_theme(),
        )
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

        care = Card("Help", "The report leaves out passwords, addresses and player IDs, so it is safe to share.")
        care.add_row(
            button("Save a problem report", self._report),
            button(
                "Open the app's folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.engine.paths.root)))
            ),
            1,
        )
        self.add(care)
        self.finish()

    def _keep(self, name: str, value: str) -> None:
        setattr(self.engine.settings.interface, name, value)
        self.bridge.save_soon()
        self.window_.use_theme()

    def _theme(self, value: str) -> None:
        self._keep("theme", value)

    def _accent(self, value: str) -> None:
        if value == OWN:
            start = self.engine.settings.interface.accent
            picked = QColorDialog.getColor(
                QColor(start if start.startswith("#") else "#0071E3"), self.window_, "Accent color"
            )
            if not picked.isValid():
                self.colors.choose(start)
                return
            value = picked.name()
        self.colors.choose(value)
        self._keep("accent", value)

    def _scene(self, value: str) -> None:
        options = self.engine.settings.interface
        if value == "own":
            path, _ = QFileDialog.getOpenFileName(
                self.window_, "Choose a picture", "", "Pictures (*.png *.jpg *.jpeg *.webp)"
            )
            if path:
                options.picture = path
            elif not options.picture:
                self.scenes.choose(options.landscape)
                return
        self._keep("landscape", value)

    def _paint_own(self, painter: QPainter, box: QRectF, _key: str) -> None:
        path = self.engine.settings.interface.picture
        if path:
            size = int(box.width()), int(box.height())
            painter.drawPixmap(box.topLeft(), sky.picture("day", *size, 0, 2.0, "own", path))
        else:
            painter.fillRect(box, theme.color("raised"))
            theme.draw_tile(painter, QRectF(box.center().x() - 15, box.center().y() - 15, 30, 30), "image", "blue")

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
