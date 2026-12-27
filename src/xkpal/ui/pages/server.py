"""Where the server is and how it starts."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QMenu

from ...core import addresses, firewall
from ...core.layout import WINDOWS, ServerLayout
from ..forms import Form
from ..widgets import Ask, Group, Line, Page, button, label

if TYPE_CHECKING:
    from ..window import Window


class Server(Page):
    def __init__(self, window: Window) -> None:
        super().__init__("Server setup", "Start options take effect the next time the server starts.")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        engine, options = self.engine, self.engine.settings.server
        launch = options.launch

        place = Form(self.bridge, "Server")
        self.folder = place.folder("Folder", "", options.folder, self._use)
        self.build = label("", "soft")
        place.add(self.build, joined=True)
        files = button("Open a settings file")
        self.files = QMenu(files)
        self.files.aboutToShow.connect(self._fill_files)
        files.setMenu(self.files)
        place.add_row(
            button("Update or repair", self._repair),
            files,
            button("Open folder", lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.engine.settings.server.folder))),
            1,
        )
        self.add(place)

        join = Group("How players join")
        self.home = label("")
        join.add(Line("In your home", "", self.home))
        self.away = button("Look it up", self._look)
        join.add(
            Line(
                "Over the internet",
                "Your router must send the game port (UDP) to this computer. "
                "Looking it up asks a Cloudflare page what your address is.",
                self.away,
            )
        )
        self.wall = button("Allow it", self._allow)
        self.wall_line = Line("Windows Firewall", "", self.wall)
        join.add(self.wall_line)
        self.add(join)

        start = Form(self.bridge, "Start options")
        start.number("Game port", "", launch, "port")
        start.switch(
            "Show in the community server list",
            "Anyone can find it, so set a server password under World settings.",
            launch,
            "community",
        )
        start.text(
            "Public address",
            "Only for the community list, and only when it shows the wrong one.",
            launch,
            "public_ip",
            "Automatic",
        )
        start.number("Public port", "", launch, "public_port", zero="Same as game")
        start.switch("Start the server when this app opens", "", options, "start_with_app")
        start.number("Give the server time to close", "After this, it is ended.", options, "stop_timeout", "seconds")
        self.add(start)

        speed = Form(self.bridge, "Performance")
        speed.switch(
            "Use the multithreading options",
            "Pocketpair says these help up to about four cores and can slow the server down beyond that.",
            launch,
            "performance_flags",
        )
        speed.number("Worker threads", "", launch, "worker_threads", zero="Automatic")
        if WINDOWS:
            speed.choice(
                "Priority",
                "How much Windows favors the server over other programs.",
                launch,
                "priority",
                (("normal", "Normal"), ("above", "Above normal"), ("high", "High")),
            )
        speed.number("Processor cores", f"This PC has {os.cpu_count()}.", launch, "cores", zero="All of them")
        self.add(speed)

        extra = Form(self.bridge, "Advanced")
        if WINDOWS:
            extra.switch(
                "Show the server's own window", "The Console page stays empty while this is on.", launch, "show_console"
            )
        extra.switch("Write logs as JSON", "", launch, "json_log")
        extra.text("Extra start options", "Added to the end of the command.", launch, "extra", wide=True)
        self.command = label("", "soft")
        self.command.setTextInteractionFlags(self.command.textInteractionFlags().TextSelectableByMouse)
        extra.add(Line("The exact command", "", self.command, stacked=True))
        extra.add_row(button("Copy command", self._copy), 1)
        self.steam = extra.folder(
            "SteamCMD folder",
            "Valve's downloader. The app gets its own copy when this is not set.",
            options.steamcmd_folder,
            self._steam,
        )
        self.steam.setPlaceholderText(str(engine.paths.default_steamcmd))
        self.add(extra)
        self.finish()
        self._asked_port = 0

    def refresh(self) -> None:
        layout, launch = self.engine.layout, self.engine.settings.server.launch
        build = layout.installed_build() if layout else ""
        self.build.setText(
            f"Installed build {build}." if build else "Not installed yet, or Steam's record of it is missing."
        )
        self.folder.setText(self.engine.settings.server.folder)
        self.home.setText(f"{addresses.home() or '127.0.0.1'}:{launch.port}")
        if self.engine.process is not None:
            features = self.engine.settings.features
            command = self.engine.process.command(launch, map_data=bool(features.get("world_map")))
            self.command.setText(subprocess.list2cmdline(command))
        if launch.port != self._asked_port:
            self._asked_port = launch.port
            self.bridge.run(lambda: firewall.is_open(launch.port), self._show_wall)

    def _show_wall(self, is_open: bool | None) -> None:
        self.wall_line.setVisible(is_open is not None)
        self.wall_line.help.setVisible(True)
        self.wall_line.help.setText("The game port is allowed." if is_open else "This app has not opened the game port yet.")
        self.wall.setVisible(not is_open)

    def _allow(self) -> None:
        port = self.engine.settings.server.launch.port
        if firewall.open_port(port):
            self._asked_port = 0
            self.window_.say("Windows is adding the rule.")
        else:
            self.window_.say("Windows did not allow it, so nothing changed.", "warn")

    def _look(self) -> None:
        def show(address: str) -> None:
            words = f"{address}:{self.engine.settings.server.launch.port}"
            self.away.setText("Look it up again")
            QGuiApplication.clipboard().setText(words)
            self.window_.say(
                f"Your internet address is {words}. It was copied. Share it only with people you want on the server."
            )

        self.bridge.run(addresses.internet, show)

    def _use(self, folder: str) -> None:
        if not ServerLayout(Path(folder)).installed:
            self.window_.say("There is no Palworld server in that folder.", "bad")
        elif self.bridge.attempt(lambda: self.engine.use_server(Path(folder))):
            self.window_.forget_pages("server")
        self.refresh()

    def _repair(self) -> None:
        running = self.window_.latest.running
        words = "Players get a 1 minute warning, then the server stops and starts again. " if running else ""
        if Ask.sure(
            self.window_,
            "Update or repair the server?",
            f"{words}Steam checks every file. Your worlds and settings are kept.",
            "Update",
        ):
            self.bridge.attempt(lambda: self.engine.install_server(seconds=60 if running else 0))

    def _fill_files(self) -> None:
        self.files.clear()
        layout = self.engine.layout
        if layout is None:
            return
        config = layout.world_settings.parent
        loaders = [layout.binaries / "ue4ss" / "UE4SS-settings.ini", layout.binaries / "UE4SS-settings.ini"]
        for path in (layout.world_settings, config / "Engine.ini", config / "GameUserSettings.ini", *loaders):
            if path.is_file():
                self.files.addAction(path.name, lambda path=path: self._open_file(path))
        if self.files.isEmpty():
            self.files.addAction("None yet. The server makes them when it first runs.").setEnabled(False)

    def _open_file(self, path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
        if self.window_.latest.running:
            self.window_.say("Close the server before you change this file, or it writes over your changes.", "warn")

    def _copy(self) -> None:
        QGuiApplication.clipboard().setText(self.command.text())
        self.window_.say("Command copied.")

    def _steam(self, folder: str) -> None:
        self.engine.settings.server.steamcmd_folder = folder
        self.bridge.save_soon()


create = Server
