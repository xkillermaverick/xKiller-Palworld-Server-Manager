"""Who made this, what changed, and new versions."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QButtonGroup, QLabel, QPlainTextEdit

from ... import APP_NAME, HOMEPAGE, __version__
from ...core import identity, usage
from ...core.language import shown
from ...core.paths import asset
from .. import logo
from ..license import License
from ..links import go
from ..reading import NAMES, Paper
from ..renewing import changed, repair
from ..widgets import EDGE, Card, Group, Option, Page, Section, button, label, row

if TYPE_CHECKING:
    from ..window import Window

ORIGINAL = "https://github.com/Andrew1175/Palworld-Dedicated-Server-Manager"
LICENSE = "Commercial license"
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
    ("Takaro", "A paid service", "https://takaro.io/games/palworld", "Temporary bans"),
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
PACKAGES = (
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


class Use(Group):
    """How the app is used. It is free for fun, and a business needs a license."""

    def __init__(self, frmWindow: Window) -> None:
        """Shows the two ways with what belongs to each."""
        super().__init__("Usage")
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
                "Needs a commercial license. Renting out servers, running one for a company, or earning more than the server costs.",
            ),
        ):
            wgtOption = Option(strTitle, strHelp, lambda strUse=strUse: self._pick(strUse))
            self.objMarks.addButton(wgtOption.chkMark)
            self.dicOptions[strUse] = wgtOption
            self.add(wgtOption)
        self.refresh()

    def _pick(self, strUse: str) -> None:
        """Keeps the choice. A business is reminded of its license."""
        self.objUsage.choose(strUse)

    def refresh(self) -> None:
        """Shows the choice, which a reminder can change too."""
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
        self.lblStanding = label("")
        wgtApp.add(self.lblStanding)
        self.lblChanged = label("", "warn")
        self.lblChanged.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        wgtApp.add(self.lblChanged)
        self.btnRepair = button("Repair the app", lambda: repair(frmWindow))
        wgtApp.add_row(self.btnRepair, 1)
        lblInstall = label(f"Install ID {identity.read(self.objEngine)[0]}", "soft")
        lblInstall.setWordWrap(False)
        lblInstall.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        wgtApp.add_row(lblInstall, button("Copy", self._copy_install, "link"), 1)
        self.btnCheck = button("Check activation", self._check)
        self.btnCheck.setToolTip(shown("Asks xkillerclan.com what is free, and if this install may go on."))
        wgtApp.add_row(
            self.btnCheck,
            button("Updates", lambda: frmWindow.open("updates")),
            button("GitHub page", lambda: go(HOMEPAGE)),
            button("Report a bug", lambda: go(f"{HOMEPAGE}/issues")),
            1,
        )
        pnlTop = Card()
        layLine = pnlTop.add_row(lblCrest, wgtApp, intSpacing=24)
        layLine.setStretch(1, 1)
        wgtApp.add_row(
            *(button(strName, partial(self._read, strFile), "link") for strFile, strName in NAMES.items()),
            1,
        )
        self.add(pnlTop)

        self.wgtUse = Use(frmWindow)
        self.add(self.wgtUse)
        self.wgtLicense = License(frmWindow)
        self.add(self.wgtLicense)

        pnlFirst = Card("Original project")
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
        pnlTools = Group("Optional tools")
        for strName, strLicense, strAddress in TOOLS:
            pnlTools.add(self._credit(strName, strLicense, strAddress))
        self.add(pnlTools)
        pnlParts = Group("Built with")
        for strName, strLicense, strAddress in PACKAGES:
            pnlParts.add(self._credit(strName, strLicense, strAddress))
        pnlParts.add_row(button("All licenses", lambda: go(LICENSES)), 1, blnJoined=False)
        self.add(pnlParts)

        wgtChanges = Section("What's new")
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
        """Shows how the app is used now, and the license."""
        self.lblStanding.setText(shown(self.objEngine.objUsage.standing))
        self.lblStanding.setVisible(bool(self.lblStanding.text()))
        self.lblChanged.setText(shown(changed(self.objEngine.objWebsite.objOwn)))
        self.lblChanged.setVisible(bool(self.lblChanged.text()))
        self.btnRepair.setVisible(bool(self.lblChanged.text()))
        self.btnRepair.setEnabled(not self.frmWindow.blnUpdating)
        self.wgtUse.refresh()
        self.wgtLicense.refresh()

    def _check(self) -> None:
        """Asks the website now: the switches, the activation, and what it says about a false alarm."""
        if self.objEngine.objWebsite.offline:
            self.frmWindow.say("Offline mode is on. Turn it off under Remote control first.", "warn")
            return
        self.btnCheck.setEnabled(False)

        def done(blnReached: bool) -> None:
            """Says what came out."""
            self.refresh()
            if not blnReached:
                strProblem = self.objEngine.objWebsite.strProblem
                # When this computer keeps the website away, it does not go on like this for ever.
                blnKept = bool(self.objEngine.objUsage.helps)
                self.frmWindow.say(strProblem if blnKept else f"{strProblem} Everything works as before.", "warn")
            elif not self.objEngine.objUsage.blocked:
                self.frmWindow.say(self.objEngine.objUsage.standing or "Nothing has to be activated now.", "good")

        self.objBridge.run(self.objEngine.objWebsite.ask_now, done, fncEnded=lambda: self.btnCheck.setEnabled(True))

    def _read(self, strFile: str) -> None:
        """Opens the agreement or the page about privacy."""
        Paper(self.frmWindow, strFile).exec()

    def _copy_install(self) -> None:
        """Copies the number of this install. Its owner names it when something about it has to be put right."""
        QGuiApplication.clipboard().setText(identity.read(self.objEngine)[0])
        self.frmWindow.say("Copied.", "good")

    def show_detail(self, strName: str) -> None:
        """Brings the license into view, with the cursor in its field."""
        if strName != LICENSE:
            super().show_detail(strName)
            return
        self.widget().layout().activate()
        self.ensureWidgetVisible(self.wgtLicense, 0, 40)
        self.wgtLicense.txtKey.setFocus()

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
