"""The app's own control panel: who may sign in, how it is reached, which files it has, and how it is protected."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QCheckBox, QGridLayout, QLineEdit, QVBoxLayout, QWidget

from ..core import access, addresses, colors, themefile
from ..core.events import Kind
from ..core.language import shown
from ..core.layout import LINUX
from ..core.site import company, numbers
from ..core.site.certificate import fingerprint
from ..core.site.host import PAGES
from ..core.site.people import SiteError
from ..core.site.shield import networks
from .folds import FeatureForm, Fold
from .forms import Form, Lines
from .links import go
from .managers import LinkedManagers
from .sitelists import Accounts, Blocked, PluginList
from .wall import WallLine
from .webaddress import WebAddress
from .widgets import EDGE, Group, Line, Pane, Panes, Tabs, button, label, row, set_role

if TYPE_CHECKING:
    from ..core.parts.site import Site
    from ..core.site.host import Host
    from .window import Window

TABS = ("People", "Address", "Files", "Protection", "Appearance", "Plug-ins")
REACHES = (
    ("here", "Only this computer"),
    ("home", "This network"),
    ("everywhere", "Everyone on the internet"),
)
WARNINGS = {
    "open": "Turn it off only when another program adds encryption.",
    "everywhere": "Your router has to forward port {port} to this computer.",
}


class OwnSite(QWidget):
    """Everything about the control panel: its switch and its address, and a tab for each kind of choice."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the switch and the tabs."""
        super().__init__()
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.objOptions = self.objEngine.settings.objSite
        layMain = QVBoxLayout(self)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(12)
        self.pnlPower = FeatureForm(
            self.objBridge,
            "site",
            lambda _blnOn: self.refresh(),
            lstPoints=(
                ("smartphone", "Phone, tablet or computer"),
                ("users", "An account for each helper"),
                ("lock", "Encrypted"),
            ),
        )
        self.lblState = label("")
        self.pnlPower.pnlInside.add(self.lblState, blnJoined=True)
        self.btnOpen = button("Open website", lambda: go(self._address()), "primary")
        self.btnEdit = button("Edit website", lambda: self._inside("maker"))
        self.btnControl = button("Control panel", lambda: self._inside("overview"))
        self.btnCopy = button("Copy address", lambda: self._copy(self._address(), "The address was copied."))
        self.wgtButtons = QWidget()
        self.wgtButtons.setLayout(row(self.btnOpen, self.btnEdit, self.btnControl, self.btnCopy, 1))
        self.wgtButtons.layout().setContentsMargins(EDGE[0], 0, EDGE[2], EDGE[3] + 2)
        self.pnlPower.pnlInside.add(self.wgtButtons, blnJoined=True)
        layMain.addWidget(self.pnlPower)

        self.wgtTabs = Tabs(TABS)
        layMain.addWidget(self.wgtTabs)
        self.pnlAccounts = Accounts(self)
        self.pnlManagers = LinkedManagers(self)
        self.pnlPlugins = PluginList(self)
        self.pnlBlocked = Blocked(self)
        self.wgtPanes = Panes(
            self.wgtTabs, (self._people, self._reach, self._files, self._protection, self._looks, self._plugins)
        )
        layMain.addWidget(self.wgtPanes)
        layMain.addStretch(1)
        self.refresh()

    # What is running

    @property
    def objSite(self) -> Site | None:
        """The site while it is on."""
        return self.objEngine.objFeatures.get("site")

    @property
    def objHost(self) -> Host | None:
        """What holds the accounts and the blocks. There is none while the site is off."""
        return self.objSite.objHost if self.objSite is not None else None

    def _address(self) -> str:
        """What to type in a browser."""
        if self.objSite is None or self.objHost is None:
            return ""
        return self.objSite.objDoor.address or self.objHost.address()

    def refresh(self) -> None:
        """Shows how the site is doing now."""
        objSite, blnOn = self.objSite, bool(self.objEngine.settings.dicFeatures.get("site"))
        self.pnlPower.show_as(blnOn)
        blnOpen = objSite is not None and objSite.objServer is not None and objSite.objServer.open
        self.wgtTabs.setVisible(blnOn)
        self.wgtPanes.setVisible(blnOn)
        self.wgtButtons.setVisible(blnOpen)
        self.btnOpen.setVisible(self.objOptions.blnWebsite)
        if not blnOn:
            return
        if blnOpen:
            self.lblState.setText(shown(f"Open at {self._address()}"))
            set_role(self.lblState, "good")
        else:
            self.lblState.setText(shown((objSite.strProblem if objSite is not None else "") or "Opening the website."))
            set_role(self.lblState, "warn" if objSite is not None and objSite.strProblem else "soft")
        self._show_certificate()
        self._show_warnings()
        self.pnlAddress.refresh()
        self.pnlAccounts.show_accounts()
        self.pnlManagers.show_managers()
        self.pnlBlocked.show_blocks()
        self.pnlPlugins.show_plugins()

    def _inside(self, strPage: str) -> None:
        """Opens a page of the control panel in this computer's browser, already signed in."""
        if self.objHost is not None:
            go(self.objHost.own_address(strPage))

    def _copy(self, strText: str, strSaid: str) -> None:
        """Puts a text on the clipboard."""
        QGuiApplication.clipboard().setText(strText)
        self.frmWindow.say(strSaid, "good")

    def note(self, strTitle: str, strDetail: str = "") -> None:
        """Writes down that something about the people was changed here."""
        self.objBridge.attempt(lambda: self.objEngine.announce_event(Kind.PERSON, strTitle, strDetail))

    def _list(self, strName: str) -> Callable[[list[str]], None]:
        """Keeps a list from the page in the settings."""

        def keep(lstNew: list[str]) -> None:
            """Saves the list when it changed."""
            if getattr(self.objOptions, strName) != lstNew:
                setattr(self.objOptions, strName, lstNew)
                self.objBridge.save_soon()

        return keep

    # The tabs

    def _people(self, wgtPane: Pane) -> None:
        """Accounts, other managers, and how long somebody stays signed in."""
        wgtPane.layColumn.addWidget(self.pnlAccounts)
        wgtPane.layColumn.addWidget(self.pnlManagers)
        wgtPane.layColumn.addWidget(self._numbers())
        pnlStay = Form(self.objBridge, "Signing in")
        pnlStay.choice(
            "Two-step sign-in",
            "A code from the phone after the password.",
            self.objOptions,
            "strTwoStep",
            (("offered", "Optional"), ("needed", "Required")),
        )
        pnlStay.number("Sign out after", "", self.objOptions, "intStayDays", "days")
        pnlStay.number("Sign out when unused for", "", self.objOptions, "intIdleHours", "hours")
        wgtPane.layColumn.addWidget(pnlStay)
        wgtPane.layColumn.addWidget(self._company())
        pnlRecall = Form(self.objBridge, "Bring back one player")
        pnlRecall.number(
            "Times a week",
            "For people who may restore backups but have no save editor.",
            self.objOptions,
            "intRecalls",
            strZero="Off",
        )
        wgtPane.layColumn.addWidget(pnlRecall)
        pnlSecond = Form(self.objBridge)
        pnlSecond.switch(
            "Two people for dangerous things",
            "Restoring a backup, removing people or customers and emptying the bin wait until somebody else agrees.",
            self.objOptions,
            "blnSecond",
        )
        wgtPane.layColumn.addWidget(pnlSecond)

    def _company(self) -> Fold:
        """The sign-in of a company: where it is, and who gets in by it."""
        objOptions = self.objOptions

        def turn(blnOn: bool) -> None:
            """The button appears on the sign-in page, or goes."""
            objOptions.blnCompanyOn = blnOn

        pnlCompany = Fold(
            self.objBridge,
            "Company sign-in",
            "Google Workspace, Microsoft Entra, Okta, Keycloak and others with OpenID Connect.",
            objOptions.blnCompanyOn,
            turn,
        )
        frmInside = pnlCompany.pnlInside
        frmInside.text("Address", "", objOptions, "strCompany", "https://accounts.google.com", blnWide=True)
        frmInside.text("Client ID", "", objOptions, "strCompanyId", blnWide=True)
        frmInside.secret("Client secret", "", company.KEPT_AS)
        frmInside.text("Name on the button", "", objOptions, "strCompanyName", "Google")
        lstRoles = [
            objRole for objRole in access.roles(self.objEngine.settings.objAccess.lstRoles) if objRole.strId != "owner"
        ]
        frmInside.choice(
            "New people",
            "What somebody from the company gets who has no account here.",
            objOptions,
            "strCompanyRole",
            (("", "No access"), *((objRole.strId, objRole.strName) for objRole in lstRoles)),
        )
        wgtDomains = Lines(objOptions.lstCompanyDomains, "example.com", self._list("lstCompanyDomains"), "Add ending")
        strText = "Only these new people. Google needs at least one."
        frmInside.add(Line("Email addresses ending in", strText, wgtDomains, blnStacked=True))

        def copy() -> None:
            """Copies what the company's settings ask for."""
            strAddress = self._address() or f"https://{addresses.home()}:{objOptions.intPort}"
            self._copy(f"{strAddress}{company.PLACE}/back", "The return address was copied.")

        def test() -> None:
            """Asks the company about itself."""
            if self.objHost is not None:
                self.objBridge.run(self.objHost.objCompany.test, strSaid="The address is right.")

        frmInside.add_row(button("Copy return address", copy), button("Test", test), 1, blnJoined=False)
        return pnlCompany

    def _numbers(self) -> Fold:
        """The address for a program that collects numbers. Its key is made when this is turned on."""
        pnlNumbers = Fold(
            self.objBridge,
            "Numbers for Prometheus",
            "For Grafana and other programs that draw graphs.",
            self.objEngine.objSecrets.has(numbers.KEPT_AS),
            lambda blnOn: numbers.turn(self.objEngine, blnOn),
        )

        def copy() -> None:
            """Copies what belongs into the other program's settings, with the address and the key."""
            strKey = self.objEngine.objSecrets.get(numbers.KEPT_AS)
            strAddress = self._address() or f"https://{addresses.home()}:{self.objOptions.intPort}"
            self._copy(numbers.setup(strAddress, strKey), "The settings were copied.")

        pnlNumbers.pnlInside.add_row(button("Copy the settings", copy), 1, blnJoined=False)
        return pnlNumbers

    def _reach(self, wgtPane: Pane) -> None:
        """Who can reach the site, and under which address."""
        self._strReach = self.objOptions.strReach
        self.pnlAddress = WebAddress(self.frmWindow, lambda: self.objSite, self.refresh)
        wgtPane.layColumn.addWidget(self.pnlAddress)

        pnlReach = Form(self.objBridge, "Direct access")
        pnlReach.choice("Open for", "", self.objOptions, "strReach", REACHES, self._opened)
        self.lblEverywhere = label("", "warn")
        pnlReach.add(self.lblEverywhere, blnJoined=True)
        pnlReach.number("Port", "", self.objOptions, "intPort")
        self.wgtWall = WallLine(self.frmWindow, "tcp")
        pnlReach.add(self.wgtWall)
        wgtNames = Lines(self.objOptions.lstNames, "palworld.example.com", self._list("lstNames"), "Add name")
        pnlReach.add(Line("Names", "A name of your own that leads to this computer.", wgtNames, blnStacked=True))
        wgtPane.layColumn.addWidget(pnlReach)

        self.pnlSecure = pnlSecure = Fold(
            self.objBridge,
            "Encryption",
            "Your browser warns once. That is normal.",
            self.objOptions.blnSecure,
            self._secured,
        )
        self.lblPrint = label("", "soft")
        self.lblPrint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        pnlSecure.pnlInside.add(self.lblPrint)
        for strTitle, strText, strName in (
            ("Your own certificate", "A PEM file.", "strCertificate"),
            ("Private key", "A second PEM file, without a password.", "strCertificateKey"),
        ):
            pnlSecure.pnlInside.file(strTitle, strText, self.objOptions, strName, "Certificates (*.pem *.crt *.key)")
        self.lblOpen = label(WARNINGS["open"], "warn")
        pnlSecure.add(self.lblOpen, blnJoined=True)
        wgtPane.layColumn.addWidget(pnlSecure)

        pnlBehind = Group("Reverse proxy")
        wgtProxies = Lines(self.objOptions.lstProxies, "127.0.0.1", self._list("lstProxies"), "Add address")
        strText = "The address of nginx, Apache or the like, if you run one yourself."
        pnlBehind.add(Line("Passes visitors on", strText, wgtProxies, blnStacked=True))
        wgtPane.layColumn.addWidget(pnlBehind)

    def _opened(self, strReach: str) -> None:
        """Lets other people in, or keeps them out. Encryption comes on with the first one from elsewhere."""
        if strReach != "here" and not self.objOptions.blnSecure and self._strReach == "here":
            self.pnlSecure.chkPower.setChecked(True)
        self._strReach = strReach
        self._show_warnings()

    def _secured(self, blnOn: bool) -> None:
        """Turns the encryption on or off."""
        self.objOptions.blnSecure = blnOn
        self._show_warnings()

    def _show_warnings(self) -> None:
        """Says what is dangerous about the choices, only when something is."""
        self.lblEverywhere.setText(shown(WARNINGS["everywhere"].format(port=self.objOptions.intPort)))
        self.lblEverywhere.setVisible(self.objOptions.strReach == "everywhere")
        blnOthers = self.objOptions.strReach != "here"
        self.lblOpen.setVisible(not self.objOptions.blnSecure and blnOthers)
        # Windows asks about this by itself, the first time the port is used.
        if LINUX and blnOthers:
            self.wgtWall.look(self.objOptions.intPort)
        elif self.wgtWall.intPort:
            self.wgtWall.forget()

    def _show_certificate(self) -> None:
        """Shows the number to compare with the one in the browser."""
        objServer = self.objSite.objServer if self.objSite is not None else None
        strPrint = ""
        if objServer is not None and objServer.pthCertificate is not None and objServer.pthCertificate.is_file():
            strPrint = fingerprint(objServer.pthCertificate)
        # In two halves, because a line without a space cannot wrap.
        self.lblPrint.setText(shown(f"Fingerprint to compare with the browser's:\n{strPrint[:47]}\n{strPrint[48:]}"))
        self.lblPrint.setVisible(bool(strPrint))

    def _files(self, wgtPane: Pane) -> None:
        """The one folder that can be reached, and what may be done there."""
        pnlFiles = Form(
            self.objBridge,
            "Files",
            "Nothing outside this folder can be reached.",
        )
        self.txtFolder = pnlFiles.folder("Folder", "", self.objOptions.strFolder, self._folder, "Choose")
        pnlFiles.switch("View files", "", self.objOptions, "blnLook")
        pnlFiles.switch("Upload files", "", self.objOptions, "blnUpload")
        pnlFiles.switch("Delete files", "They go to a bin first.", self.objOptions, "blnRemove")
        wgtPane.layColumn.addWidget(pnlFiles)
        pnlLimits = Form(self.objBridge, "Limits")
        pnlLimits.number("Largest file", "", self.objOptions, "intFileMb", "MB")
        pnlLimits.number("Empty bin after", "", self.objOptions, "intBinDays", "days")
        pnlLimits.switch(
            "Allow programs",
            "Such as .exe, .bat and .sh.",
            self.objOptions,
            "blnPrograms",
        )
        wgtPane.layColumn.addWidget(pnlLimits)

    def _folder(self, strFolder: str) -> None:
        """Keeps a folder when it is safe to open."""
        from pathlib import Path

        if self.objHost is None:
            return
        try:
            strFolder = str(self.objHost.check_folder(Path(strFolder)))
        except SiteError as excError:
            self.txtFolder.setText(self.objOptions.strFolder)
            self.frmWindow.say(str(excError), "bad")
            return
        self.objOptions.strFolder = strFolder
        self.txtFolder.setText(strFolder)
        self.objBridge.save_soon()

    def _protection(self, wgtPane: Pane) -> None:
        """What keeps attackers and bots away."""
        pnlShield = Fold(
            self.objBridge,
            "Protection",
            "Blocks bots and password guessers.",
            self.objOptions.blnShield,
            lambda blnOn: setattr(self.objOptions, "blnShield", blnOn),
        )
        pnlInside = pnlShield.pnlInside
        pnlInside.number("Failed sign-ins", "", self.objOptions, "intTries")
        pnlInside.number(
            "Block for", "Twice as long each time, up to a week.", self.objOptions, "intBlockMinutes", "minutes"
        )
        pnlInside.number("Requests per minute", "For each address.", self.objOptions, "intPerMinute")
        pnlInside.switch(
            "Bot traps",
            "Blocks whoever looks for security holes for a day.",
            self.objOptions,
            "blnTraps",
        )
        wgtPane.layColumn.addWidget(pnlShield)
        wgtPane.layColumn.addWidget(self.pnlBlocked)
        pnlLists = Form(self.objBridge, "Restrictions")
        for strTitle, strText, strName in (
            ("Allowed addresses", "Leave empty to allow everyone.", "lstOnly"),
            ("Blocked addresses", "", "lstRefused"),
        ):
            wgtLines = Lines(getattr(self.objOptions, strName), "203.0.113.9", self._addresses(strName), "Add address")
            pnlLists.add(Line(strTitle, strText, wgtLines, blnStacked=True))
        txtCountries = QLineEdit(", ".join(self.objOptions.lstCountries))
        txtCountries.setPlaceholderText(shown("US, CA, MX"))
        txtCountries.setAccessibleName(shown("Countries"))
        txtCountries.setMaxLength(300)
        txtCountries.setFixedWidth(270)
        txtCountries.editingFinished.connect(lambda: self._countries(txtCountries))
        pnlLists.add(Line("Countries", "Two letters each. Needs Cloudflare.", txtCountries))
        pnlLists.switch(
            "Allow only these countries", "When off, only these are blocked.", self.objOptions, "blnOnlyCountries"
        )
        wgtPane.layColumn.addWidget(pnlLists)

    def _addresses(self, strName: str) -> Callable[[list[str]], None]:
        """Keeps a list of addresses, and says when one cannot be read."""
        fncKeep = self._list(strName)

        def keep(lstNew: list[str]) -> None:
            """Keeps the ones that are right."""
            lstWrong = [strOne for strOne in lstNew if not networks([strOne])]
            if lstWrong:
                self.frmWindow.say(f"{lstWrong[0]} is not an address, so it does not count.", "warn")
            fncKeep([strOne for strOne in lstNew if strOne not in lstWrong])

        return keep

    def _countries(self, txtField: QLineEdit) -> None:
        """Keeps the countries that are two letters."""
        lstNew = [strOne.strip().upper() for strOne in txtField.text().replace(";", ",").split(",")]
        lstNew = list(
            dict.fromkeys(strOne for strOne in lstNew if len(strOne) == 2 and strOne.isascii() and strOne.isalpha())
        )
        txtField.setText(", ".join(lstNew))
        self._list("lstCountries")(lstNew)

    def _looks(self, wgtPane: Pane) -> None:
        """What the site looks like, and which pages it has."""
        pnlLooks = Form(self.objBridge, "Appearance")
        pnlLooks.switch("Website for visitors", "", self.objOptions, "blnWebsite", lambda _blnOn: self.refresh())
        pnlLooks.text("Name", "", self.objOptions, "strTitle", "Server name", intLimit=60)
        pnlLooks.text("Sign-in message", "", self.objOptions, "strWelcome", "Ask Maverick for an account", intLimit=200)
        lstThemes, _dicWrong = themefile.available(self.objEngine.objPaths.themes)
        lstFiles = [("", "Same as the app"), (themefile.NONE, "Standard")]
        lstFiles += [(objTheme.strId, objTheme.strName) for objTheme in lstThemes]
        pnlLooks.choice(
            "Theme",
            "",
            self.objOptions,
            "strThemeFile",
            lstFiles,
        )
        lstColors = [
            ("", "Same as the app or the theme"),
            *((strId, strName) for strId, (strName, _strHex) in colors.ACCENTS.items()),
        ]
        pnlLooks.choice("Accent color", "", self.objOptions, "strAccent", lstColors)
        pnlLooks.file("Picture", "", self.objOptions, "strPicture", "Pictures (*.png *.jpg *.jpeg *.webp)")
        pnlLooks.switch(
            "Public status",
            "Its state and number of players, without signing in.",
            self.objOptions,
            "blnPublic",
        )
        wgtPane.layColumn.addWidget(pnlLooks)
        pnlPages = Group("Pages", "")
        wgtBoxes = QWidget()
        layGrid = QGridLayout(wgtBoxes)
        layGrid.setContentsMargins(EDGE[0], EDGE[1], EDGE[2], EDGE[3] + 2)
        layGrid.setVerticalSpacing(8)
        for intAt, (strPage, strTitle) in enumerate(PAGES):
            chkPage = QCheckBox(shown(strTitle))
            chkPage.setChecked(strPage not in self.objOptions.lstHidden)
            chkPage.toggled.connect(lambda blnOn, strPage=strPage: self._page(strPage, blnOn))
            layGrid.addWidget(chkPage, intAt // 3, intAt % 3)
        pnlPages.add(wgtBoxes)
        wgtPane.layColumn.addWidget(pnlPages)

    def _page(self, strPage: str, blnOn: bool) -> None:
        """Shows or hides one page of the site."""
        lstOthers = [strOne for strOne in self.objOptions.lstHidden if strOne != strPage]
        self._list("lstHidden")(lstOthers if blnOn else [*lstOthers, strPage])

    def _plugins(self, wgtPane: Pane) -> None:
        """Pages that other people made."""
        wgtPane.layColumn.addWidget(self.pnlPlugins)
