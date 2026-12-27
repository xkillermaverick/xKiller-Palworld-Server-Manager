"""The app's own control site: who may sign in, how it is reached, which files it has, and how it is protected."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QCheckBox, QFileDialog, QGridLayout, QLineEdit, QMenu, QVBoxLayout, QWidget

from ..core import colors, text, themefile
from ..core.access import BY_ID
from ..core.events import Kind
from ..core.language import Name, shown
from ..core.site.certificate import fingerprint
from ..core.site.host import PAGES
from ..core.site.people import SHORTEST, Member, SiteError, check_password
from ..core.site.shield import name, networks
from .forms import FeatureForm, Fold, Form, Lines
from .managers import LinkedManagers
from .people import role_name, role_picker
from .widgets import EDGE, Ask, Group, Line, Pane, Panes, Tabs, button, label, row, set_role

if TYPE_CHECKING:
    from ..core.parts.site import Site
    from ..core.site.host import Host
    from .window import Window

TABS = ("People", "Address", "Files", "Protection", "Looks", "Plug-ins")
REACHES = (
    ("here", "Only this computer"),
    ("home", "This network"),
    ("everywhere", "Everybody with the address"),
)
WARNINGS = {
    "open": "Without encryption, passwords cross the network in the open. Only turn it off when another program on this "
    "computer adds it.",
    "everywhere": "For people outside your network, use a tunnel such as Cloudflare Tunnel, or let your router pass port "
    "{port} on to this computer. Ask everybody for two-step sign-in then.",
}


class OwnSite(QWidget):
    """Everything about the control site: its switch and its address, and a tab for each kind of choice."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the switch and the tabs."""
        super().__init__()
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.objOptions = self.objEngine.settings.objSite
        layMain = QVBoxLayout(self)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(12)
        self.pnlPower = FeatureForm(self.objBridge, "site", lambda _blnOn: self.refresh(), "Your own control site")
        self.lblState = label("")
        self.pnlPower.pnlInside.add(self.lblState, blnJoined=True)
        self.btnOpen = button("Open it", self._open)
        self.btnCopy = button("Copy the address", lambda: self._copy(self._address(), "The address was copied."))
        self.wgtButtons = QWidget()
        self.wgtButtons.setLayout(row(self.btnOpen, self.btnCopy, 1))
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
        return self.objHost.address() if self.objHost is not None else ""

    def refresh(self) -> None:
        """Shows how the site is doing now."""
        objSite, blnOn = self.objSite, bool(self.objEngine.settings.dicFeatures.get("site"))
        self.pnlPower.show_as(blnOn)
        blnOpen = objSite is not None and objSite.objServer is not None and objSite.objServer.open
        self.wgtTabs.setVisible(blnOn)
        self.wgtPanes.setVisible(blnOn)
        self.wgtButtons.setVisible(blnOpen)
        if not blnOn:
            return
        if blnOpen:
            self.lblState.setText(shown(f"Open at {self._address()}"))
            set_role(self.lblState, "good")
        else:
            self.lblState.setText(shown((objSite.strProblem if objSite is not None else "") or "Opening the site."))
            set_role(self.lblState, "warn" if objSite is not None and objSite.strProblem else "soft")
        self._show_certificate()
        self._show_warnings()
        self.pnlAccounts.show_accounts()
        self.pnlManagers.show_managers()
        self.pnlBlocked.show_blocks()
        self.pnlPlugins.show_plugins()

    def _open(self) -> None:
        """Opens the site in this computer's browser."""
        QDesktopServices.openUrl(QUrl(self._address()))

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
        pnlStay = Form(self.objBridge, "Signing in")
        pnlStay.choice(
            "Two-step sign-in",
            "A code from the phone after the password. A stolen password alone is not enough then.",
            self.objOptions,
            "strTwoStep",
            (("offered", "Everybody decides"), ("needed", "Everybody needs it")),
        )
        pnlStay.number("Sign out after", "However often somebody comes back.", self.objOptions, "intStayDays", "days")
        pnlStay.number("Sign out when unused for", "", self.objOptions, "intIdleHours", "hours")
        wgtPane.layColumn.addWidget(pnlStay)

    def _reach(self, wgtPane: Pane) -> None:
        """Who can reach the site, and under which address."""
        pnlReach = Form(self.objBridge, "Who can reach it")
        pnlReach.choice("Open for", "", self.objOptions, "strReach", REACHES, lambda _varNew: self._show_warnings())
        self.lblEverywhere = label("", "warn")
        pnlReach.add(self.lblEverywhere, blnJoined=True)
        pnlReach.number("Port", "The number after the colon in the address.", self.objOptions, "intPort")
        wgtNames = Lines(self.objOptions.lstNames, "palworld.example.com", self._list("lstNames"), "Add a name")
        pnlReach.add(Line("Names", "A name of your own that leads to this computer.", wgtNames, blnStacked=True))
        wgtPane.layColumn.addWidget(pnlReach)

        pnlSecure = Fold(
            self.objBridge,
            "Encryption",
            "Nobody on the way can read along. The browser asks once, because the app made the certificate itself.",
            self.objOptions.blnSecure,
            self._secured,
        )
        self.lblPrint = label("", "soft")
        self.lblPrint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        pnlSecure.pnlInside.add(self.lblPrint)
        for strTitle, strText, strName in (
            ("Your own certificate", "A PEM file. The browser no longer asks then.", "strCertificate"),
            ("Its key", "A second PEM file, without a password.", "strCertificateKey"),
        ):
            pnlSecure.pnlInside.file(strTitle, strText, self.objOptions, strName, "Certificates (*.pem *.crt *.key)")
        self.lblOpen = label(WARNINGS["open"], "warn")
        pnlSecure.add(self.lblOpen, blnJoined=True)
        wgtPane.layColumn.addWidget(pnlSecure)

        pnlBehind = Group("Behind another program")
        wgtProxies = Lines(self.objOptions.lstProxies, "127.0.0.1", self._list("lstProxies"), "Add an address")
        strText = (
            "The address of a program that passes visitors on, such as Cloudflare Tunnel, Caddy or nginx. "
            "Only such a program may say who the visitor is, so blocking works for the visitor and not for the program."
        )
        pnlBehind.add(Line("Passes visitors on", strText, wgtProxies, blnStacked=True))
        wgtPane.layColumn.addWidget(pnlBehind)

    def _secured(self, blnOn: bool) -> None:
        """Turns the encryption on or off."""
        self.objOptions.blnSecure = blnOn
        self._show_warnings()

    def _show_warnings(self) -> None:
        """Says what is dangerous about the choices, only when something is."""
        self.lblEverywhere.setText(shown(WARNINGS["everywhere"].format(port=self.objOptions.intPort)))
        self.lblEverywhere.setVisible(self.objOptions.strReach == "everywhere")
        self.lblOpen.setVisible(not self.objOptions.blnSecure and self.objOptions.strReach != "here")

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
            "Only this folder and what is in it can be reached, and only by people whose list allows it.",
        )
        self.txtFolder = pnlFiles.folder(
            "Folder", "Best an empty one of its own.", self.objOptions.strFolder, self._folder, "Choose"
        )
        pnlFiles.switch("Look at files", "Show what is there, and download it.", self.objOptions, "blnLook")
        pnlFiles.switch("Upload files", "", self.objOptions, "blnUpload")
        pnlFiles.switch("Remove files", "They go to a bin first.", self.objOptions, "blnRemove")
        wgtPane.layColumn.addWidget(pnlFiles)
        pnlLimits = Form(self.objBridge, "Limits")
        pnlLimits.number("Largest file", "", self.objOptions, "intFileMb", "MB")
        pnlLimits.number("Empty the bin after", "", self.objOptions, "intBinDays", "days")
        pnlLimits.switch(
            "Take programs too",
            "Such as .exe, .bat and .sh. Leave this off unless you trust everybody who can upload.",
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
            "Slows bots down and keeps out whoever guesses passwords or looks for holes. Never this computer.",
            self.objOptions.blnShield,
            lambda blnOn: setattr(self.objOptions, "blnShield", blnOn),
        )
        pnlInside = pnlShield.pnlInside
        pnlInside.number("Wrong tries", "After this many, the address is kept out.", self.objOptions, "intTries")
        pnlInside.number(
            "Keep out for", "Twice as long each time, up to a week.", self.objOptions, "intBlockMinutes", "minutes"
        )
        pnlInside.number("Requests a minute", "For each address.", self.objOptions, "intPerMinute")
        pnlInside.switch(
            "Traps for bots",
            "Keeps an address out for a day when it asks for pages only a break-in tool asks for.",
            self.objOptions,
            "blnTraps",
        )
        wgtPane.layColumn.addWidget(pnlShield)
        wgtPane.layColumn.addWidget(self.pnlBlocked)
        pnlLists = Form(self.objBridge, "Who may come at all")
        for strTitle, strText, strName in (
            ("Only these addresses", "Empty lets everybody try. 192.168.1.0/24 means a whole network.", "lstOnly"),
            ("Never these addresses", "", "lstRefused"),
        ):
            wgtLines = Lines(getattr(self.objOptions, strName), "203.0.113.9", self._addresses(strName), "Add an address")
            pnlLists.add(Line(strTitle, strText, wgtLines, blnStacked=True))
        txtCountries = QLineEdit(", ".join(self.objOptions.lstCountries))
        txtCountries.setPlaceholderText(shown("US, CA, MX"))
        txtCountries.setAccessibleName(shown("Countries"))
        txtCountries.setMaxLength(300)
        txtCountries.setFixedWidth(270)
        txtCountries.editingFinished.connect(lambda: self._countries(txtCountries))
        pnlLists.add(Line("Countries", "Two letters each. Works when Cloudflare passes the visitors on.", txtCountries))
        pnlLists.switch("Let in only these countries", "Off keeps exactly these out.", self.objOptions, "blnOnlyCountries")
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
        pnlLooks = Form(self.objBridge, "Looks")
        pnlLooks.text("Name", "", self.objOptions, "strTitle", "The name of the server", intLimit=60)
        pnlLooks.text(
            "Words on the sign-in page", "", self.objOptions, "strWelcome", "Ask Maverick for an account", intLimit=200
        )
        lstThemes, _dicWrong = themefile.available(self.objEngine.objPaths.themes)
        lstFiles = [("", "Same as the app"), (themefile.NONE, "Standard")]
        lstFiles += [(objTheme.strId, objTheme.strName) for objTheme in lstThemes]
        pnlLooks.choice(
            "Theme",
            "Light or dark follows the phone or computer of each visitor.",
            self.objOptions,
            "strThemeFile",
            lstFiles,
        )
        lstColors = [
            ("", "Same as the app or the theme"),
            *((strId, strName) for strId, (strName, _strHex) in colors.ACCENTS.items()),
        ]
        pnlLooks.choice("Accent color", "", self.objOptions, "strAccent", lstColors)
        pnlLooks.file(
            "Picture", "Behind the sign-in page.", self.objOptions, "strPicture", "Pictures (*.png *.jpg *.jpeg *.webp)"
        )
        pnlLooks.switch(
            "Show the server to everybody",
            "If it is running and how many people play, before anybody signs in.",
            self.objOptions,
            "blnPublic",
        )
        wgtPane.layColumn.addWidget(pnlLooks)
        pnlPages = Group("Pages", "A page that is off is there for nobody, whatever they may do.")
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


class _Changing(Group):
    """A list that is only built again when something in it changed, so that nobody's click gets lost."""

    def __init__(self, pnlSite: OwnSite, strTitle: str, strText: str = "") -> None:
        """Starts empty."""
        super().__init__(strTitle, strText)
        self.pnlSite, self.frmWindow, self.objBridge = pnlSite, pnlSite.frmWindow, pnlSite.objBridge
        self._tupShown: tuple[object, ...] | None = None

    def _changed(self, itrNow: Iterable[object]) -> bool:
        """Says if the list has to be built again, and empties it then."""
        tupNow = tuple(itrNow)
        if tupNow == self._tupShown:
            return False
        self._tupShown = tupNow
        self.empty()
        return True


class Accounts(_Changing):
    """Who may sign in to the site, and what each of them may do there."""

    def __init__(self, pnlSite: OwnSite) -> None:
        """Starts with nobody until the site is open."""
        super().__init__(pnlSite, "People who can sign in", "Permission lists are made on the page Bots and commands.")

    def show_accounts(self, *, blnAgain: bool = False) -> None:
        """Shows every account."""
        objHost = self.pnlSite.objHost
        if objHost is None:
            return
        if blnAgain:
            self._tupShown = None
        lstAll = objHost.objPeople.everyone()
        lstRoles = [(objRole.strId, objRole.strName) for objRole in self.frmWindow.objEngine.settings.objAccess.lstRoles]
        lstNow = [
            (objOne.strId, objOne.strRole, objOne.blnStopped, objOne.two_step, bool(objOne.strProof), self._seen(objOne))
            for objOne in lstAll
        ]
        if not self._changed((True, *lstNow, *lstRoles)):
            return
        if not lstAll:
            self.add(label("Nobody can sign in yet. Start with your own account.", "soft"))
            self.add_row(button("Make my account", self._first, "primary"), 1)
            return
        for objOne in lstAll:
            self._account(objOne)
        self.add_row(button("Invite somebody", self._invite, "primary"), 1, blnJoined=False)

    @staticmethod
    def _seen(objOne: Member) -> str:
        """When somebody was here last, for the line under the name."""
        return text.when(objOne.dblSeen, blnInside=True) if objOne.dblSeen else ""

    def _account(self, objOne: Member) -> None:
        """One account with its list and what can be done with it."""
        if objOne.blnStopped:
            strNote = "Kept out for now."
        elif not objOne.strProof:
            strNote = "Invited, not here yet."
        else:
            strNote = f"Last here {self._seen(objOne)}." if objOne.dblSeen else "Not here yet."
            strNote += " Two-step sign-in is on." if objOne.two_step else ""
        cboRole = role_picker(self.frmWindow, objOne.strRole)
        cboRole.currentIndexChanged.connect(lambda _intIndex: self._give(objOne, cboRole.currentData()))
        btnMore = button("More")
        btnMore.setAccessibleName(shown(f"More about {objOne.strName}"))
        mnuMore = QMenu(btnMore)
        mnuMore.addAction(shown("New link for the password"), lambda: self._again(objOne))
        mnuMore.addAction(shown("Let in again" if objOne.blnStopped else "Keep out for now"), lambda: self._stop(objOne))
        mnuMore.addSeparator()
        mnuMore.addAction(shown("Remove"), lambda: self._remove(objOne))
        btnMore.setMenu(mnuMore)
        wgtBoth = QWidget()
        wgtBoth.setLayout(row(cboRole, btnMore))
        wgtBoth.layout().setContentsMargins(0, 0, 0, 0)
        self.add(Line(Name(objOne.strName), strNote, wgtBoth))

    def _first(self) -> None:
        """Makes the owner's account. The password is typed here, on this computer."""
        objDialog = Ask(self.frmWindow, "Your account", "You can do everything on the site with it.", "Make it")
        txtName, txtWord, txtAgain = QLineEdit(), QLineEdit(), QLineEdit()
        for strTitle, txtField in (("Name", txtName), ("Password", txtWord), ("The password again", txtAgain)):
            lblTitle = label(strTitle, "name")
            lblTitle.setBuddy(txtField)
            txtField.setAccessibleName(shown(strTitle))
            txtField.setMaxLength(200)
            objDialog.layFields.addWidget(lblTitle)
            objDialog.layFields.addWidget(txtField)
            objDialog.layFields.addSpacing(6)
        for txtField in (txtWord, txtAgain):
            txtField.setEchoMode(QLineEdit.EchoMode.Password)
        txtWord.setPlaceholderText(shown(f"At least {SHORTEST} characters"))

        def check() -> None:
            """Only closes when the account can be made."""
            strWrong = ""
            try:
                if len(txtName.text().strip()) < 2:
                    raise SiteError("Enter a name.")
                check_password(txtWord.text(), txtName.text().strip())
            except SiteError as excError:
                strWrong = str(excError)
            if not strWrong and txtWord.text() != txtAgain.text():
                strWrong = "The two passwords are not the same."
            if not strWrong:
                objDialog.accept()
                return
            objDialog.lblProblem.setText(shown(strWrong))
            objDialog.lblProblem.show()

        objDialog.btnGo.clicked.disconnect()
        objDialog.btnGo.clicked.connect(check)
        txtName.setFocus()
        if objDialog.exec():
            strName, strWord = txtName.text().strip(), txtWord.text()
            self._work(
                lambda objHost: objHost.objPeople.add(strName, "owner", strWord),
                lambda _varMade: self._done(f"{strName} can sign in now.", f"Control site: {strName}", "Account made"),
            )

    def _invite(self) -> None:
        """Asks who it is and what they may do, and makes a link for them."""
        objDialog = Ask(self.frmWindow, "Invite somebody", "They choose their own password with the link.", "Make a link")
        txtName, cboRole = QLineEdit(), role_picker(self.frmWindow, "viewer")
        txtName.setMaxLength(40)
        for strTitle, wgtField in (("Name", txtName), ("Permission list", cboRole)):
            lblTitle = label(strTitle, "name")
            lblTitle.setBuddy(wgtField)
            wgtField.setAccessibleName(shown(strTitle))
            objDialog.layFields.addWidget(lblTitle)
            objDialog.layFields.addWidget(wgtField)
            objDialog.layFields.addSpacing(6)
        txtName.setFocus()
        if objDialog.exec():
            strName, strRole = txtName.text(), cboRole.currentData()

            def made(varMade: Any) -> None:
                """Shows the link."""
                self._done("", f"{varMade[0].strName} was invited to the control site", role_name(self.frmWindow, strRole))
                self._link(varMade[0].strName, varMade[1])

            self._work(lambda objHost: objHost.objPeople.add(strName, strRole), made)

    def _link(self, strName: str, strInvite: str) -> None:
        """Shows an invitation, which cannot be shown again later."""
        if self.pnlSite.objHost is None:
            return
        strLink = f"{self.pnlSite.objHost.address()}/#invite={strInvite}"
        objDialog = Ask(
            self.frmWindow, f"A link for {strName}", "It works once and for 7 days. Send it to nobody else.", "Copy"
        )
        txtLink = QLineEdit(strLink)
        txtLink.setReadOnly(True)
        txtLink.setAccessibleName(shown("Link"))
        txtLink.setCursorPosition(0)
        objDialog.layFields.addWidget(txtLink)
        objDialog.btnBack.setText(shown("Close"))
        if objDialog.exec():
            QGuiApplication.clipboard().setText(strLink)
            self.frmWindow.say("The link was copied.", "good")

    def _again(self, objOne: Member) -> None:
        """A new link for somebody who lost the password or the phone."""
        self._work(
            lambda objHost: objHost.objPeople.invite_again(objOne.strId),
            lambda strInvite: (
                self._done("", f"{objOne.strName} was invited again"),
                self._link(objOne.strName, strInvite),
            ),
        )

    def _give(self, objOne: Member, strRole: str) -> None:
        """Gives somebody another permission list."""
        self._work(
            lambda objHost: objHost.objPeople.set_role(objOne.strId, strRole),
            lambda _varNone: self._done(
                "", f"Control site: {objOne.strName}", f"May do now: {role_name(self.frmWindow, strRole)}"
            ),
        )

    def _stop(self, objOne: Member) -> None:
        """Keeps somebody out for now, or lets them in again."""
        blnStopped = not objOne.blnStopped
        strName = objOne.strName
        strWords = f"{strName} is kept out of the control site" if blnStopped else f"{strName} may use the control site"
        self._work(
            lambda objHost: objHost.objPeople.stop(objOne.strId, blnStopped),
            lambda _varNone: self._done("", strWords),
        )

    def _remove(self, objOne: Member) -> None:
        """Removes an account after asking."""
        strText = "The account is gone and signed out everywhere. You can invite them again later."
        if Ask.sure(self.frmWindow, f"Remove {objOne.strName}?", strText, "Remove", blnDanger=True):
            self._work(
                lambda objHost: objHost.objPeople.remove(objOne.strId),
                lambda _varNone: self._done("", f"{objOne.strName} was removed from the control site"),
            )

    def _work(self, fncWork: Callable[[Host], Any], fncDone: Callable[[Any], object]) -> None:
        """Does something with the accounts, away from the window."""
        objHost = self.pnlSite.objHost
        if objHost is None:
            self.frmWindow.say("Turn the site on first.", "warn")
            return
        self.objBridge.run(
            lambda: fncWork(objHost), lambda varMade: fncDone(varMade), fncEnded=lambda: self.show_accounts(blnAgain=True)
        )

    def _done(self, strSaid: str, strTitle: str, strDetail: str = "") -> None:
        """Writes it down and shows the list again."""
        self.pnlSite.note(strTitle, strDetail)
        if strSaid:
            self.frmWindow.say(strSaid, "good")


class Blocked(_Changing):
    """The addresses that are kept out now."""

    def __init__(self, pnlSite: OwnSite) -> None:
        """Starts empty."""
        super().__init__(pnlSite, "Kept out now")

    def show_blocks(self) -> None:
        """Shows every address with the reason."""
        objHost = self.pnlSite.objHost
        lstBlocks = objHost.objShield.blocks() if objHost is not None else []
        if not self._changed((True, *((objOne.strNetwork, objOne.dblUntil) for objOne in lstBlocks))):
            return
        if not lstBlocks:
            self.add(label("Nobody.", "soft"))
        for objOne in lstBlocks[:50]:
            strText = f"{objOne.strWhy}. Until {text.when(objOne.dblUntil, blnInside=True)}."
            strShown = name(networks([objOne.strNetwork])[0])
            self.add(Line(strShown, strText, button("Let in", lambda strOne=objOne.strNetwork: self._lift(strOne))))
        if len(lstBlocks) > 50:
            self.add(label(f"And {len(lstBlocks) - 50} more. The site shows all of them under People.", "soft"))

    def _lift(self, strNetwork: str) -> None:
        """Lets an address in again."""
        objHost = self.pnlSite.objHost
        if objHost is not None and objHost.objShield.lift(strNetwork):
            self.pnlSite.note(f"{name(networks([strNetwork])[0])} is let in to the control site again")
        self.show_blocks()


class PluginList(_Changing):
    """Pages that other people made for the site."""

    def __init__(self, pnlSite: OwnSite) -> None:
        """Starts empty."""
        super().__init__(
            pnlSite,
            "Plug-ins",
            "Each adds a page to the site. It runs closed off: it cannot see passwords or other pages, and it can only do what "
            "is listed here and what the person who uses it may do.",
        )

    def show_plugins(self) -> None:
        """Shows every plug-in with what it wants to do."""
        objHost = self.pnlSite.objHost
        lstAll = objHost.objPlugins.all() if objHost is not None else []
        if not self._changed((True, *((objOne.strId, objOne.strVersion, *objOne.lstRights) for objOne in lstAll))):
            return
        if not lstAll:
            self.add(label("There are none yet.", "soft"))
        for objOne in lstAll:
            strRights = ", ".join(BY_ID[strRight].strTitle for strRight in objOne.lstRights) or "Nothing on the server"
            strBy = " ".join(filter(None, (objOne.strVersion, f"by {objOne.strAuthor}" if objOne.strAuthor else "")))
            strText = "\n".join(filter(None, (strBy, objOne.strHelp, f"It can: {strRights}")))
            self.add(Line(Name(objOne.strName), strText, button("Remove", lambda objOne=objOne: self._remove(objOne))))
        self.add_row(button("Add a plug-in", self._add), 1, blnJoined=False)

    def _add(self) -> None:
        """Asks for the file of a plug-in and adds it."""
        from pathlib import Path

        strFile, _strKind = QFileDialog.getOpenFileName(
            self.frmWindow, shown("Add a plug-in"), "", "Plug-ins (*.zip plugin.json)"
        )
        objHost = self.pnlSite.objHost
        if strFile and objHost is not None:
            self.objBridge.run(
                lambda: objHost.objPlugins.add(Path(strFile)),
                lambda objNew: self.frmWindow.say(f"{objNew.strName} was added.", "good"),
                fncEnded=self.show_plugins,
            )

    def _remove(self, objOne: Any) -> None:
        """Removes a plug-in after asking."""
        objHost = self.pnlSite.objHost
        if objHost is not None and Ask.sure(
            self.frmWindow, f"Remove {objOne.strName}?", "Its page disappears from the site.", "Remove", blnDanger=True
        ):
            self.objBridge.run(lambda: objHost.objPlugins.remove(objOne.strId), fncEnded=self.show_plugins)
