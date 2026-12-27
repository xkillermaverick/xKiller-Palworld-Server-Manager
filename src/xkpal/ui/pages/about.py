"""Who made this, what changed, and new versions."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QButtonGroup, QLabel, QPlainTextEdit

from ... import APP_NAME, HOMEPAGE, __version__
from ...core import usage
from ...core.language import shown
from ...core.paths import asset
from .. import logo
from ..widgets import EDGE, Card, Group, Option, Page, Section, button, label, row

if TYPE_CHECKING:
    from ..window import Window

ORIGINAL = "https://github.com/Andrew1175/Palworld-Dedicated-Server-Manager"
USE_GUIDE = f"{HOMEPAGE}/blob/main/COMMERCIAL-USE.md"
LICENSES = f"{HOMEPAGE}/blob/main/THIRD-PARTY.md"
# Name, license, address and what it inspired. No code from any of these is in this app.
PROJECTS = (
    (
        "palworld-server-tool by zaigie",
        "Apache-2.0",
        "https://github.com/zaigie/palworld-server-tool",
        "Player history and invited players",
    ),
    (
        "PalServerTools by HaitaoJin",
        "Apache-2.0",
        "https://github.com/HaitaoJin/PalServerTools",
        "Memory limit and save checks",
    ),
    (
        "PalworldServerManager by tianyu-00",
        "MIT",
        "https://github.com/tianyu-00/PalworldServerManager",
        "Repeating messages",
    ),
    ("palworld-ds-gui by diogomartino", "MIT", "https://github.com/diogomartino/palworld-ds-gui", "Easy setup"),
    (
        "Auto Start Stop by nomomo",
        "MIT",
        "https://github.com/nomomo/PalWorld-Dedicated-Server-Auto-Start-Stop",
        "Sleeping when empty",
    ),
    ("PalworldServerLauncher by SSyl", "GPL-3.0", "https://github.com/SSyl/PalworldServerLauncher", "Start options"),
    ("PalworldServerTools by shupershuff", "GPL-3.0", "https://github.com/shupershuff/PalworldServerTools", "Theme days"),
    (
        "palworld-server-manager by PrakashMandal-IV",
        "GPL-3.0",
        "https://github.com/PrakashMandal-IV/palworld-server-manager",
        "More than one server",
    ),
    ("palworld-server-dashboard by RNZ01", "MIT", "https://github.com/RNZ01/palworld-server-dashboard", "Live charts"),
    ("AutoPalExpress by Kvitekvist", "MIT", "https://github.com/Kvitekvist/AutoPalExpress", "Moving worlds"),
    ("MystTiq Server Manager by Wad3M", "MIT", "https://github.com/Wad3M/MystTiq-Palworld-Server-Manager", "Backup checks"),
    ("palworld-admin by Lukium", "No license", "https://github.com/Lukium/palworld-admin", "Server controls"),
    ("palworld-server-manager by TRRabbit", "No license", "https://github.com/TRRabbit/palworld-server-manager", "Presets"),
    ("palworld-coord by palworldlol", "MIT", "https://github.com/palworldlol/palworld-coord", "The map's numbers"),
    ("palcenter by shanebionic", "MIT", "https://github.com/shanebionic/palcenter", "The map's edges"),
    (
        "kraken-decode by Maddison M",
        "MIT",
        "https://github.com/MaddisonM79/kraken-decode",
        "How today's saves are packed",
    ),
    (
        "palworld-coop-migrator by haggyroth",
        "MIT",
        "https://github.com/haggyroth/palworld-coop-migrator",
        "Moving a co-op host safely",
    ),
    (
        "palworld-oodle-hostfix by CraftHell",
        "MIT",
        "https://github.com/CraftHell/palworld-oodle-hostfix",
        "Giving back a host's character",
    ),
    (
        "palworld-save-tools by cheahjs",
        "MIT",
        "https://github.com/cheahjs/palworld-save-tools",
        "Saves as text, and the worlds our tests use",
    ),
    ("palworld-save-repair by YDKK", "MIT", "https://github.com/YDKK/palworld-save-repair", "Repairing damaged saves"),
    ("XGP-save-extractor by Mark Mäkinen", "MIT", "https://github.com/Z1ni/XGP-save-extractor", "Saves of the Xbox app"),
    (
        "palworld-xgp-import by HarukaMa",
        "Public domain",
        "https://github.com/HarukaMa/palworld-xgp-import",
        "Bringing worlds into the Xbox app",
    ),
    ("CityHash by Google", "MIT", "https://github.com/google/cityhash", "Player IDs from Steam IDs"),
    ("Takaro", "A paid service", "https://takaro.io/games/palworld", "Bans that end by themselves"),
    ("AMP by CubeCoders", "A paid product", "https://cubecoders.com/AMP", "Many servers in one place"),
    ("Pterodactyl", "MIT", "https://github.com/pterodactyl/panel", "Servers in containers"),
    ("Pelican", "AGPL-3.0", "https://github.com/pelican/panel", "Servers in containers"),
    ("LinuxGSM by Daniel Gibbs", "MIT", "https://github.com/GameServerManagers/LinuxGSM", "Servers on Linux"),
)
TOOLS = (
    ("PalDefender by Zvendson", "MIT", "https://github.com/Zvendson/PalDefender"),
    ("UE4SS for Palworld by Okaetsu", "MIT", "https://github.com/Okaetsu/RE-UE4SS"),
    (
        "PalworldSaveTools by Pylar and contributors",
        "MIT, with GPL-3.0 parts",
        "https://github.com/deafdudecomputers/PalworldSaveTools",
    ),
    (
        "The container image by thijsvanloef",
        "MIT",
        "https://github.com/thijsvanloef/palworld-server-docker",
    ),
)
PARTS = (
    ("Python", "PSF", "https://www.python.org"),
    ("Qt and PySide6", "LGPL-3.0", "https://www.qt.io/qt-for-python"),
    ("psutil", "BSD-3-Clause", "https://github.com/giampaolo/psutil"),
    ("discord.py", "MIT", "https://github.com/Rapptz/discord.py"),
    ("keyring", "MIT", "https://github.com/jaraco/keyring"),
    ("aiohttp", "Apache-2.0", "https://github.com/aio-libs/aiohttp"),
    ("cryptography", "Apache-2.0 or BSD", "https://github.com/pyca/cryptography"),
    ("Segno by Lars Heuer", "BSD-3-Clause", "https://github.com/heuer/segno"),
    ("Inter by Rasmus Andersson", "OFL-1.1", "https://github.com/rsms/inter"),
    ("Lucide icons", "ISC", "https://github.com/lucide-icons/lucide"),
)


def go(strAddress: str) -> None:
    """Opens an address in the user's own browser."""
    QDesktopServices.openUrl(QUrl(strAddress))


class Use(Group):
    """How the app is used. It is free for fun, and a business needs a product key."""

    def __init__(self, frmWindow: Window) -> None:
        """Shows the two ways with what belongs to each."""
        super().__init__("How you use it", "The number of players or servers never matters. This stays on your computer.")
        self.objUsage = frmWindow.objEngine.objUsage
        self.objMarks = QButtonGroup(self)
        self.dicOptions: dict[str, Option] = {}
        for strUse, strTitle, strHelp in (
            (
                usage.PERSONAL,
                "For fun",
                "Free. Friends, a clan, a public community, a school or a charity. Donations and memberships that help pay for "
                "the server are fine.",
            ),
            (
                usage.BUSINESS,
                "For a business",
                "Needs a product key. Renting out servers, running one for a company, or earning more than the server costs.",
            ),
        ):
            wgtOption = Option(strTitle, strHelp, lambda strUse=strUse: self._pick(strUse))
            self.objMarks.addButton(wgtOption.chkMark)
            self.dicOptions[strUse] = wgtOption
            self.add(wgtOption)
        self.add_row(button("What counts as a business", lambda: go(USE_GUIDE)), 1, blnJoined=False)
        self.refresh()

    def _pick(self, strUse: str) -> None:
        """Keeps the choice. A business without a key sees the message at the top of the window."""
        self.objUsage.choose(strUse)

    def refresh(self) -> None:
        """Shows the choice, which the question at the top can change too."""
        self.dicOptions[self.objUsage.options.strUse].chkMark.setChecked(True)


class About(Page):
    """The page with the version, the credits and the licenses."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("About")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        lblCrest = QLabel()
        lblCrest.setPixmap(logo.picture(120, self.devicePixelRatioF(), blnCrest=True))
        wgtApp = Section(APP_NAME)
        wgtApp.add(label(f"Version {__version__}, by xKillerMaverick"))
        wgtApp.add(label("Free for everyone who plays for fun, however many friends you have.", "soft"))
        wgtApp.add_row(
            button("Updates", lambda: frmWindow.open("updates")),
            button("GitHub page", lambda: go(HOMEPAGE)),
            button("Report a bug", lambda: go(f"{HOMEPAGE}/issues")),
            1,
        )
        pnlTop = Card()
        layLine = pnlTop.add_row(lblCrest, wgtApp, intSpacing=24)
        layLine.setStretch(1, 1)
        self.add(pnlTop)

        self.wgtUse = Use(frmWindow)
        self.add(self.wgtUse)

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
            "Thank you",
            "These projects showed what server owners need. Their ideas helped. None of their code is used here.",
        )
        for strName, strLicense, strAddress, strIdea in PROJECTS:
            pnlIdeas.add(self._credit(strName, f"{strIdea}. {strLicense}.", strAddress))
        self.add(pnlIdeas)
        pnlTools = Group("Tools this app can install for you")
        for strName, strLicense, strAddress in TOOLS:
            pnlTools.add(self._credit(strName, strLicense, strAddress))
        self.add(pnlTools)
        pnlParts = Group("Built with")
        for strName, strLicense, strAddress in PARTS:
            pnlParts.add(self._credit(strName, strLicense, strAddress))
        pnlParts.add_row(button("All licenses", lambda: go(LICENSES)), 1, blnJoined=False)
        self.add(pnlParts)

        wgtChanges = Section("What changed")
        txtLog = QPlainTextEdit()
        txtLog.setReadOnly(True)
        txtLog.setMinimumHeight(260)
        txtLog.setAccessibleName(shown("Changelog"))
        try:
            txtLog.setPlainText(asset("changelog.txt").read_text(encoding="utf-8"))
        except OSError:
            txtLog.setPlainText("The list of changes is on the GitHub page.")
        wgtChanges.add(txtLog)
        self.add(wgtChanges)
        self.add(label("Not affiliated with or endorsed by Pocketpair. Palworld is their trademark.", "soft"))
        self.finish()

    def refresh(self) -> None:
        """Keeps the choice of use the same as the answer to the question at the top."""
        self.wgtUse.refresh()

    @staticmethod
    def _credit(strName: str, strText: str, strAddress: str):
        """One line with a name, what they made and a link to it."""
        from PySide6.QtWidgets import QWidget

        wgtHolder = QWidget()
        btnLink = button(strName, lambda: go(strAddress), "link")
        lblText = label(strText, "soft")
        lblText.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layLine = row(btnLink, lblText, intSpacing=14)
        layLine.setStretch(1, 1)
        # The link has its own space around the words, so they start where other rows do.
        layLine.setContentsMargins(EDGE[0] - 11, 5, EDGE[2], 5)
        wgtHolder.setLayout(layLine)
        return wgtHolder


create = About
