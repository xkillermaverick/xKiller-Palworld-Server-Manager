"""Who made this, what changed, and new versions."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import QApplication, QLabel, QPlainTextEdit

from ... import APP_NAME, HOMEPAGE, __version__
from ...core import text
from ...core.paths import asset
from ..widgets import EDGE, Ask, Card, Group, Page, Section, button, label, row

if TYPE_CHECKING:
    from ..window import Window

ORIGINAL = "https://github.com/Andrew1175/Palworld-Dedicated-Server-Manager"
# Name, license, address and what it inspired. No code from any of these is in this app.
PROJECTS = (
    (
        "palworld-server-docker by thijsvanloef",
        "MIT",
        "https://github.com/thijsvanloef/palworld-server-docker",
        "how a server is best run",
    ),
    (
        "palworld-server-tool by zaigie",
        "Apache-2.0",
        "https://github.com/zaigie/palworld-server-tool",
        "player history and invited players",
    ),
    (
        "PalServerTools by HaitaoJin",
        "Apache-2.0",
        "https://github.com/HaitaoJin/PalServerTools",
        "memory limit and save checks",
    ),
    (
        "PalworldServerManager by tianyu-00",
        "MIT",
        "https://github.com/tianyu-00/PalworldServerManager",
        "repeating messages",
    ),
    ("palworld-ds-gui by diogomartino", "MIT", "https://github.com/diogomartino/palworld-ds-gui", "easy setup"),
    (
        "Auto Start Stop by nomomo",
        "MIT",
        "https://github.com/nomomo/PalWorld-Dedicated-Server-Auto-Start-Stop",
        "sleeping when empty",
    ),
    ("PalworldServerLauncher by SSyl", "GPL-3.0", "https://github.com/SSyl/PalworldServerLauncher", "start options"),
    ("PalworldServerTools by shupershuff", "GPL-3.0", "https://github.com/shupershuff/PalworldServerTools", "theme days"),
    (
        "palworld-server-manager by PrakashMandal-IV",
        "GPL-3.0",
        "https://github.com/PrakashMandal-IV/palworld-server-manager",
        "more than one server",
    ),
    ("palworld-server-dashboard by RNZ01", "MIT", "https://github.com/RNZ01/palworld-server-dashboard", "live charts"),
    ("AutoPalExpress by Kvitekvist", "MIT", "https://github.com/Kvitekvist/AutoPalExpress", "moving worlds"),
    ("MystTiq Server Manager by Wad3M", "MIT", "https://github.com/Wad3M/MystTiq-Palworld-Server-Manager", "backup checks"),
    ("palworld-admin by Lukium", "No license", "https://github.com/Lukium/palworld-admin", "server controls"),
    ("palworld-server-manager by TRRabbit", "No license", "https://github.com/TRRabbit/palworld-server-manager", "presets"),
    ("palworld-coord by palworldlol", "MIT", "https://github.com/palworldlol/palworld-coord", "the map's numbers"),
    ("palcenter by shanebionic", "Its own license", "https://github.com/shanebionic/palcenter", "the map's edges"),
    ("Takaro", "A paid service", "https://takaro.io/games/palworld", "bans that end by themselves"),
)
TOOLS = (
    ("PalDefender by Zvendson", "MIT", "https://github.com/Zvendson/PalDefender"),
    ("UE4SS for Palworld by Okaetsu", "MIT", "https://github.com/Okaetsu/RE-UE4SS"),
    (
        "PalworldSaveTools by Pylar and contributors",
        "MIT, with GPL-3.0 parts",
        "https://github.com/deafdudecomputers/PalworldSaveTools",
    ),
)
PARTS = (
    ("Python", "PSF", "https://www.python.org"),
    ("Qt and PySide6", "LGPL-3.0", "https://www.qt.io/qt-for-python"),
    ("psutil", "BSD-3-Clause", "https://github.com/giampaolo/psutil"),
    ("discord.py", "MIT", "https://github.com/Rapptz/discord.py"),
    ("keyring", "MIT", "https://github.com/jaraco/keyring"),
    ("Inter by Rasmus Andersson", "OFL-1.1", "https://github.com/rsms/inter"),
    ("Lucide icons", "ISC", "https://github.com/lucide-icons/lucide"),
)


def go(address: str) -> None:
    QDesktopServices.openUrl(QUrl(address))


class About(Page):
    def __init__(self, window: Window) -> None:
        super().__init__("About")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        crest = QLabel()
        picture = QPixmap(str(asset("images", "crest.png")))
        ratio = self.devicePixelRatioF()
        picture = picture.scaledToHeight(round(120 * ratio), Qt.TransformationMode.SmoothTransformation)
        picture.setDevicePixelRatio(ratio)
        crest.setPixmap(picture)
        app = Section(APP_NAME)
        app.add(label(f"Version {__version__}, by xKillerMaverick"))
        app.add(label("Completely free. No features will ever be behind a paywall.", "soft"))
        self.news = label("", "soft")
        app.add(self.news)
        self.check = button("Check for updates", self._check)
        app.add_row(
            self.check,
            button("GitHub page", lambda: go(HOMEPAGE)),
            button("Report a bug", lambda: go(f"{HOMEPAGE}/issues")),
            1,
        )
        top = Card()
        line = top.add_row(crest, app, spacing=24)
        line.setStretch(1, 1)
        self.add(top)

        first = Card("Where it started")
        first.add(
            label(
                "Andrew Rutherford (Andrew1175) made the original Palworld Dedicated Server Manager. This project exists because of "
                "his work, and began as a fork of it. Version 2 is written from the beginning, and his credit stays."
            )
        )
        first.add(label("With his thanks to his supporters daisame.bsky.social and CBesty.", "soft"))
        first.add_row(
            button("Buy Andrew a beer", lambda: go("https://www.buymeacoffee.com/thewisestguy"), "primary"),
            button("Original project", lambda: go(ORIGINAL)),
            1,
        )
        self.add(first)

        mine = Card("Support this version")
        mine.add_row(button("Buy xKillerMaverick a coffee", lambda: go("https://www.buymeacoffee.com/xkillermaverick")), 1)
        self.add(mine)

        ideas = Group(
            "The community",
            "These projects showed what server owners need. Their ideas helped. None of their code is used here.",
        )
        for name, license, address, idea in PROJECTS:
            ideas.add(self._credit(name, f"{idea[0].upper()}{idea[1:]}. {license}.", address))
        self.add(ideas)
        tools = Group("Tools this app can install for you")
        for name, license, address in TOOLS:
            tools.add(self._credit(name, license, address))
        self.add(tools)
        parts = Group("Built with")
        for name, license, address in PARTS:
            parts.add(self._credit(name, license, address))
        self.add(parts)

        changes = Section("What changed")
        log = QPlainTextEdit()
        log.setReadOnly(True)
        log.setMinimumHeight(260)
        log.setAccessibleName("Changelog")
        try:
            log.setPlainText(asset("changelog.txt").read_text(encoding="utf-8"))
        except OSError:
            log.setPlainText("The list of changes is on the GitHub page.")
        changes.add(log)
        self.add(changes)
        self.add(label("Not affiliated with or endorsed by Pocketpair. Palworld is their trademark.", "soft"))
        self.finish()

    @staticmethod
    def _credit(name: str, text: str, address: str):
        from PySide6.QtWidgets import QWidget

        holder = QWidget()
        link = button(name, lambda: go(address), "link")
        line = row(link, 1, label(text, "soft", wrap=False), spacing=14)
        # The link has its own space around the words, so they start where other rows do.
        line.setContentsMargins(EDGE[0] - 11, 5, EDGE[2], 5)
        holder.setLayout(line)
        return holder

    def refresh(self) -> None:
        updates = self.engine.features.get("app_updates")
        if updates is None:
            self.news.setText("Update checks are off. Turn them on under App settings.")
            self.check.setVisible(False)
            return
        self.check.setVisible(True)
        self.check.setEnabled(not self.window_.updating)
        if updates.release is not None:
            self.news.setText(f"Version {updates.release.version} is out.")
            self.check.setText("See what is new")
        else:
            self.check.setText("Check for updates")
            if updates.problem:
                self.news.setText(updates.problem)
            elif updates.checked_at:
                self.news.setText(f"This is the newest version. Last checked {text.when(updates.checked_at)}.")
            else:
                self.news.setText("Not checked yet.")

    def _check(self) -> None:
        updates = self.engine.features.get("app_updates")
        if updates is None:
            return
        if updates.release is not None:
            self._offer(updates.release)
            return
        self.check.setEnabled(False)

        def done(release) -> None:
            self.refresh()
            if release is not None:
                self._offer(release)

        self.bridge.run(updates.check, done, ended=lambda: self.check.setEnabled(True))

    def _offer(self, release) -> None:
        from ...core.parts import updater

        itself = updater.can_self_install(release)
        dialog = Ask(
            self.window_,
            f"Version {release.version} is out",
            "Your server keeps running while the app updates." if itself else "Get it from the download page.",
            "Update" if itself else "Open the download page",
        )
        notes = QPlainTextEdit(release.notes or "No notes were written for this version.")
        notes.setReadOnly(True)
        notes.setMinimumSize(520, 260)
        notes.setAccessibleName("What is new")
        dialog.fields.addWidget(notes)
        dialog.back.setText("Not now")
        if not dialog.exec():
            return
        if not itself:
            go(updater.RELEASES)
            return
        self._install(release)

    def _install(self, release) -> None:
        from ...core import swap
        from ...core.parts import updater
        from ...core.tasks import Task

        # Kept by the window, because this page can be built again before the download ends.
        self.window_.updating = True
        self.refresh()
        self.window_.say(f"Downloading version {release.version}.")

        def ready(folder) -> None:
            self.window_.save_now()
            swap.hand_over(folder, self.engine.paths.profile)
            QApplication.quit()

        def ended() -> None:
            self.window_.updating = False
            self.window_._refresh()

        self.bridge.run(
            lambda: updater.fetch(release, self.engine.paths.downloads, Task("Updating the app")), ready, ended=ended
        )


create = About
