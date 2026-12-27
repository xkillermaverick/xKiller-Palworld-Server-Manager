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


def go(strAddress: str) -> None:
    """Opens an address in the user's own browser."""
    QDesktopServices.openUrl(QUrl(strAddress))


class About(Page):
    """The page with the version, the credits and the licenses."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("About")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        lblCrest = QLabel()
        pixPicture = QPixmap(str(asset("images", "crest.png")))
        dblRatio = self.devicePixelRatioF()
        pixPicture = pixPicture.scaledToHeight(round(120 * dblRatio), Qt.TransformationMode.SmoothTransformation)
        pixPicture.setDevicePixelRatio(dblRatio)
        lblCrest.setPixmap(pixPicture)
        wgtApp = Section(APP_NAME)
        wgtApp.add(label(f"Version {__version__}, by xKillerMaverick"))
        wgtApp.add(label("Completely free. No features will ever be behind a paywall.", "soft"))
        self.lblNews = label("", "soft")
        wgtApp.add(self.lblNews)
        self.btnCheck = button("Check for updates", self._check)
        wgtApp.add_row(
            self.btnCheck,
            button("GitHub page", lambda: go(HOMEPAGE)),
            button("Report a bug", lambda: go(f"{HOMEPAGE}/issues")),
            1,
        )
        pnlTop = Card()
        layLine = pnlTop.add_row(lblCrest, wgtApp, intSpacing=24)
        layLine.setStretch(1, 1)
        self.add(pnlTop)

        pnlFirst = Card("Where it started")
        pnlFirst.add(
            label(
                "Andrew Rutherford (Andrew1175) made the original Palworld Dedicated Server Manager. This project exists because of "
                "his work, and began as a fork of it. Version 2 is written from the beginning, and his credit stays."
            )
        )
        pnlFirst.add(label("With his thanks to his supporters daisame.bsky.social and CBesty.", "soft"))
        pnlFirst.add_row(
            button("Buy Andrew a beer", lambda: go("https://www.buymeacoffee.com/thewisestguy"), "primary"),
            button("Original project", lambda: go(ORIGINAL)),
            1,
        )
        self.add(pnlFirst)

        pnlMine = Card("Support this version")
        pnlMine.add_row(
            button("Buy xKillerMaverick a coffee", lambda: go("https://www.buymeacoffee.com/xkillermaverick")), 1
        )
        self.add(pnlMine)

        pnlIdeas = Group(
            "The community",
            "These projects showed what server owners need. Their ideas helped. None of their code is used here.",
        )
        for strName, strLicense, strAddress, strIdea in PROJECTS:
            pnlIdeas.add(self._credit(strName, f"{strIdea[0].upper()}{strIdea[1:]}. {strLicense}.", strAddress))
        self.add(pnlIdeas)
        pnlTools = Group("Tools this app can install for you")
        for strName, strLicense, strAddress in TOOLS:
            pnlTools.add(self._credit(strName, strLicense, strAddress))
        self.add(pnlTools)
        pnlParts = Group("Built with")
        for strName, strLicense, strAddress in PARTS:
            pnlParts.add(self._credit(strName, strLicense, strAddress))
        self.add(pnlParts)

        wgtChanges = Section("What changed")
        txtLog = QPlainTextEdit()
        txtLog.setReadOnly(True)
        txtLog.setMinimumHeight(260)
        txtLog.setAccessibleName("Changelog")
        try:
            txtLog.setPlainText(asset("changelog.txt").read_text(encoding="utf-8"))
        except OSError:
            txtLog.setPlainText("The list of changes is on the GitHub page.")
        wgtChanges.add(txtLog)
        self.add(wgtChanges)
        self.add(label("Not affiliated with or endorsed by Pocketpair. Palworld is their trademark.", "soft"))
        self.finish()

    @staticmethod
    def _credit(strName: str, strText: str, strAddress: str):
        """One line with a name, what they made and a link to it."""
        from PySide6.QtWidgets import QWidget

        wgtHolder = QWidget()
        btnLink = button(strName, lambda: go(strAddress), "link")
        layLine = row(btnLink, 1, label(strText, "soft", blnWrap=False), intSpacing=14)
        # The link has its own space around the words, so they start where other rows do.
        layLine.setContentsMargins(EDGE[0] - 11, 5, EDGE[2], 5)
        wgtHolder.setLayout(layLine)
        return wgtHolder

    def refresh(self) -> None:
        """Shows if there is a new version of the app."""
        objUpdates = self.objEngine.objFeatures.get("app_updates")
        if objUpdates is None:
            self.lblNews.setText("Update checks are off. Turn them on under App settings.")
            self.btnCheck.setVisible(False)
            return
        self.btnCheck.setVisible(True)
        self.btnCheck.setEnabled(not self.frmWindow.blnUpdating)
        if objUpdates.objRelease is not None:
            self.lblNews.setText(f"Version {objUpdates.objRelease.strVersion} is out.")
            self.btnCheck.setText("See what is new")
        else:
            self.btnCheck.setText("Check for updates")
            if objUpdates.strProblem:
                self.lblNews.setText(objUpdates.strProblem)
            elif objUpdates.dblCheckedAt:
                self.lblNews.setText(f"This is the newest version. Last checked {text.when(objUpdates.dblCheckedAt)}.")
            else:
                self.lblNews.setText("Not checked yet.")

    def _check(self) -> None:
        """Looks for a new version now, or shows the one that was found."""
        objUpdates = self.objEngine.objFeatures.get("app_updates")
        if objUpdates is None:
            return
        if objUpdates.objRelease is not None:
            self._offer(objUpdates.objRelease)
            return
        self.btnCheck.setEnabled(False)

        def done(objRelease) -> None:
            """Shows what was found."""
            self.refresh()
            if objRelease is not None:
                self._offer(objRelease)

        self.objBridge.run(objUpdates.check, done, fncEnded=lambda: self.btnCheck.setEnabled(True))

    def _offer(self, objRelease) -> None:
        """Shows the notes of a new version and asks before anything is installed."""
        from ...core.parts import updater

        blnItself = updater.can_self_install(objRelease)
        frmDialog = Ask(
            self.frmWindow,
            f"Version {objRelease.strVersion} is out",
            "Your server keeps running while the app updates." if blnItself else "Get it from the download page.",
            "Update" if blnItself else "Open the download page",
        )
        txtNotes = QPlainTextEdit(objRelease.strNotes or "No notes were written for this version.")
        txtNotes.setReadOnly(True)
        txtNotes.setMinimumSize(520, 260)
        txtNotes.setAccessibleName("What is new")
        frmDialog.layFields.addWidget(txtNotes)
        frmDialog.btnBack.setText("Not now")
        if not frmDialog.exec():
            return
        if not blnItself:
            go(updater.RELEASES)
            return
        self._install(objRelease)

    def _install(self, objRelease) -> None:
        """Downloads the new version and shows how far it is."""
        from ...core import swap
        from ...core.parts import updater
        from ...core.tasks import Task

        # Kept by the window, because this page can be built again before the download ends.
        self.frmWindow.blnUpdating = True
        self.refresh()
        self.frmWindow.say(f"Downloading version {objRelease.strVersion}.")

        def ready(pthFolder) -> None:
            """The download is checked: closes the app and lets the new version take over."""
            self.frmWindow.save_now()
            swap.hand_over(pthFolder, self.objEngine.objPaths.strProfile)
            QApplication.quit()

        def ended() -> None:
            """The download ended, well or not."""
            self.frmWindow.blnUpdating = False
            self.frmWindow._refresh()

        self.objBridge.run(
            lambda: updater.fetch(objRelease, self.objEngine.objPaths.downloads, Task("Updating the app")),
            ready,
            fncEnded=ended,
        )


create = About
