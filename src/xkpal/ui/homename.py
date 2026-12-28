"""The card for a name that follows this connection: which service, what it wants, and how it is going."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer

from ..core.hosting import front
from ..core.hosting.namehosts import BY_ID, HOSTS, NameHost
from ..core.language import shown
from ..core.parts.homename import SECRET
from ..core.tasks import Task
from . import names
from .folds import FeatureForm
from .forms import Choice, Form
from .links import go
from .widgets import Ask, Line, button, label, set_role

if TYPE_CHECKING:
    from ..core.parts.homename import HomeName
    from .window import Window


class HomeNameCard(FeatureForm):
    """Asks only for what the chosen service wants."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the card."""
        super().__init__(frmWindow.objBridge, "home_name", lambda _blnOn: QTimer.singleShot(0, self.show_state))
        self.frmWindow, self.objEngine = frmWindow, frmWindow.objEngine
        self.objOptions = self.objEngine.settings.objHomeName
        self.cboService = Choice()
        self.cboService.addItem(shown("Choose"), "")
        strGroup = ""
        for objHost in HOSTS:
            if objHost.strGroup != strGroup:
                strGroup = objHost.strGroup
                self.cboService.insertSeparator(self.cboService.count())
            strWords = shown(objHost.strName) if objHost.strId == "other" else objHost.strName
            self.cboService.addItem(strWords, objHost.strId)
        self.cboService.setMinimumWidth(200)
        self.cboService.setCurrentIndex(max(0, self.cboService.findData(self.objOptions.strService)))
        self.cboService.currentIndexChanged.connect(self._chosen)
        self.pnlInside.add(Line("Service", "", self.cboService))
        self.pnlFields = Form(self.objBridge, blnPlain=True)
        self.pnlInside.add(self.pnlFields, blnJoined=True)
        self.lblState = label("", "soft")
        self.pnlInside.add(self.lblState)
        self.btnPage = button("Open its website", self._open_page)
        self.btnNow = button("Update now", self._now)
        self.btnOwn = button("Use its own program", self._own)
        self.btnNames = button("Get a name", lambda: names.show(self.frmWindow))
        self.pnlInside.add_row(self.btnNow, self.btnPage, self.btnOwn, self.btnNames, 1)
        # It works by itself in the background, so the card looks how it is going while somebody can see it.
        self._tmrLook = QTimer(self)
        self._tmrLook.setInterval(2000)
        self._tmrLook.timeout.connect(lambda: self.show_state() if self.isVisible() else None)
        self._tmrLook.start()
        self._fill()

    @property
    def host(self) -> NameHost | None:
        """The service that is chosen."""
        return BY_ID.get(self.objOptions.strService)

    @property
    def runtime(self) -> HomeName | None:
        """The part that does the work, while it is on."""
        return self.objEngine.objFeatures.get("home_name")

    def _chosen(self) -> None:
        """Another service: its password is another one, so the old one goes and never reaches the new service."""
        self.objOptions.strService = self.cboService.currentData() or ""
        self.objOptions.strUser = self.objOptions.strServer = ""
        if self.objEngine.objSecrets.has(SECRET):
            self.objBridge.attempt(lambda: self.objEngine.objSecrets.set(SECRET, ""))
        self.objBridge.save_soon()
        self._fill()

    def _fill(self) -> None:
        """Shows the fields this service wants, under the words it uses."""
        self.pnlFields.empty()
        objHost = self.host
        self.pnlFields.setVisible(objHost is not None)
        if objHost is not None:
            strHint = "name.duckdns.org" if objHost.strId == "duckdns" else "play.example.com"
            if not objHost.strServer and objHost.strId == "other":
                self.pnlFields.text("Its address", objHost.strNote, self.objOptions, "strServer", "dyndns.example.com")
            self.pnlFields.text(
                "Name", "" if objHost.strId == "other" else objHost.strNote, self.objOptions, "strName", strHint
            )
            if objHost.strUser:
                self.pnlFields.text(objHost.strUser, "", self.objOptions, "strUser")
            self.txtKey = self.pnlFields.secret(objHost.strKey, "", SECRET)
        self.show_state()

    def show_state(self) -> None:
        """Says what is missing, where the name leads, or what went wrong."""
        objHost, objWork = self.host, self.runtime
        self.btnPage.setVisible(bool(objHost and objHost.strPage))
        self.btnOwn.setVisible(bool(objHost and objHost.strProgram))
        self.btnNames.setVisible(objHost is None)
        self.btnNow.setVisible(objWork is not None and not objWork.missing)
        strWords, strRole = "", "soft"
        if objWork is not None and objHost is not None:
            if objWork.missing:
                strWords = objWork.missing
            elif objWork.strProblem:
                strWords, strRole = objWork.strProblem, "warn"
            elif strAddress := objWork.told():
                strName, intPort = (
                    front.clean_name(self.objOptions.strName),
                    self.objEngine.settings.objServer.objLaunch.intPort,
                )
                strWords, strRole = f"{strName} leads to {strAddress}. Players join with {strName}:{intPort}.", "good"
            else:
                strWords = "Telling the service"
        self.lblState.setText(shown(strWords))
        set_role(self.lblState, strRole)
        self.lblState.setVisible(bool(strWords))

    def _open_page(self) -> None:
        """Opens the page where the name and the key are."""
        if self.host is not None:
            go(self.host.strPage)

    def _now(self) -> None:
        """Tells the service at once, also when nothing changed."""
        objWork = self.runtime
        if objWork is None:
            return
        self.btnNow.setEnabled(False)

        def work() -> None:
            """Saves what was typed last, then asks."""
            self.objEngine.save_settings()
            objWork.again()
            objWork.look(blnAnyway=True)

        def ended() -> None:
            """Shows how it went."""
            self.btnNow.setEnabled(True)
            self.show_state()

        self.objBridge.run(work, fncEnded=ended)

    def _own(self) -> None:
        """Lets the service's own program do it instead, and stops doing it here."""
        objHost = self.host
        if objHost is None:
            return
        objPackage = objHost.objPackage
        blnReady = objPackage is not None and bool(objPackage.command())
        if not Ask.sure(
            self.frmWindow,
            f"Use {objHost.strProgram}?",
            "Then this app stops updating the name, so only one of them does it.",
            "Install" if blnReady else "Open its page",
        ):
            return
        if not blnReady or objPackage is None:
            go(objHost.strProgramPage)
            self.chkPower.setChecked(False)
            return
        objTask = Task(f"Installing {objPackage.strName}")
        self.btnOwn.setEnabled(False)

        def done(_varNothing: object) -> None:
            """It is there now."""
            self.chkPower.setChecked(False)
            self.frmWindow.say(f"{objPackage.strName} is installed. Open it and sign in.", "good")

        self.objBridge.run(lambda: objPackage.install(objTask), done, fncEnded=lambda: self.btnOwn.setEnabled(True))
