"""Shown in place of the dashboard until there is a server."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QCheckBox, QFileDialog

from ...core import migrate
from ...core.features import BY_ID
from ...core.layout import CAN_HOST, ServerLayout, find_installed_servers
from ...core.paths import program_folder
from ..widgets import Banner, Page, Section, button, label
from .distant import CONNECT_HELP, Connect

if TYPE_CHECKING:
    from ..window import Window


PROGRAM = ServerLayout(Path()).launcher.name
HOST = "Use a server you already have, or let the app download a new one from Steam."
MAC_ONLY = (
    "Palworld's server runs on Windows and Linux only. From this Mac you can look after one that runs on another computer."
)


class Setup(Page):
    def __init__(self, window: Window) -> None:
        super().__init__("Set up your server", HOST if CAN_HOST else MAC_ONLY)
        self.window_ = window
        self.engine = window.engine
        self.old = migrate.find_old_settings(program_folder())
        self.banner = Banner()
        self.add(self.banner)
        if self.old is not None:
            self.banner.show_for(
                f"Settings from the old version of this app were found in {self.old[0]}.", ("Bring them over", self._import)
            )

        if CAN_HOST:
            self._add_local()
        away = Section("Use a server on another computer", CONNECT_HELP)
        away.add(Connect(window))
        self.add(away)
        self.finish()

    def _add_local(self) -> None:
        extras = Section("Turn on while you are here", "Both can be changed later under Automation.")
        self.extras: dict[str, QCheckBox] = {}
        for feature_id in ("backups", "crash_restart"):
            feature = BY_ID[feature_id]
            box = QCheckBox(f"{feature.title}. {feature.help}")
            box.setChecked(True)
            self.extras[feature_id] = box
            extras.add(box)

        self.found = Section("Use a server on this computer")
        self.places = self.found.add(label("Looking for servers.", "soft"))
        self.found.add_row(button("Choose a folder", self._choose), 1)
        self.add(self.found)

        fresh = Section(
            "Install a new server",
            "Needs about 5 GB. The app downloads Valve's SteamCMD and then the free Palworld server. No Steam account is needed.",
        )
        fresh.add_row(button("Choose where to install", self._install, "primary"), 1)
        self.add(fresh)
        self.add(extras)
        self.window_.bridge.run(find_installed_servers, self._show_found)

    def _show_found(self, folders: list[Path]) -> None:
        self.places.setText("" if folders else "None was found in your Steam libraries.")
        self.places.setVisible(not folders)
        for index, folder in enumerate(folders):
            words = label(str(folder))
            line = self.found.add_row(words, button("Use this server", lambda folder=folder: self._use(folder), "primary"))
            line.setStretch(0, 1)
            self.found.outer.removeItem(line)
            self.found.outer.insertLayout(1 + index, line)

    def _choose(self) -> None:
        folder = QFileDialog.getExistingDirectory(self.window_, f"Choose the folder with {PROGRAM} in it")
        if folder:
            self._use(Path(folder))

    def _use(self, folder: Path) -> None:
        for place in (folder, folder / "PalServer", folder / "steamapps" / "common" / "PalServer"):
            if ServerLayout(place).installed:
                break
        else:
            self.window_.say(f"There is no Palworld server in that folder. Choose the one with {PROGRAM} in it.", "bad")
            return
        if self.window_.bridge.attempt(lambda: self.engine.use_server(place)):
            self._finish()

    def _install(self) -> None:
        folder = QFileDialog.getExistingDirectory(self.window_, "Choose where to install the server")
        if not folder:
            return
        target = Path(folder)
        try:
            if any(target.iterdir()):
                target = target / "PalServer"
        except OSError as error:
            self.window_.say(f"That folder cannot be used: {error.strerror}", "bad")
            return
        self._turn_on()
        if self.window_.bridge.attempt(lambda: self.engine.install_server(target)):
            self.window_.say(f"Installing in {target}. Progress is shown at the top.")

    def _turn_on(self) -> None:
        self.engine.settings.features.update({name: box.isChecked() for name, box in self.extras.items()})
        self.engine.save_settings()

    def _finish(self) -> None:
        self._turn_on()
        self.window_.reload()

    def _import(self) -> None:
        assert self.old is not None
        done = migrate.apply_old_settings(self.old[1], self.engine.settings, self.engine.secrets)
        folder = self.engine.settings.server.folder
        if folder and ServerLayout(Path(folder)).installed:
            self.engine.use_server(Path(folder))
        self.engine.save_settings()
        self.banner.hide()
        self.window_.say(f"Brought over: {', '.join(done)}." if done else "There was nothing in them to bring over.", "good")
        self.window_.reload()

    def refresh(self) -> None:
        if not self.window_.needs_setup and self.window_.latest.task is None:
            self.window_.reload()


create = Setup
