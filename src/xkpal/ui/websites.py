"""The user's own websites: a row for each one with its state, and how their names get here."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING
from uuid import uuid4

from PySide6.QtWidgets import QHBoxLayout, QMenu, QVBoxLayout, QWidget

from ..core.hosting import backends, front
from ..core.hosting.door import DIRECT, OWN, TUNNEL
from ..core.hosting.tunnel import NameTaken
from ..core.language import Name, shown
from ..core.settings import WebsiteSettings
from ..core.tasks import Cancelled, Task
from ..core.websites import care
from ..core.websites.php import errors_file
from . import names, websitecheck, websitecopies, websiteform
from .folds import FeatureForm
from .links import go, show_place
from .ownserver import OwnServer
from .programs import ask_install, ask_server
from .theirdatabase import choose
from .wall import WallLine
from .widgets import Ask, Group, Line, Option, Switch, button, label, set_role

if TYPE_CHECKING:
    from ..core.parts.websites import Websites
    from .window import Window

logApp = logging.getLogger(__name__)

WAYS = (
    ("", "None", "Only this computer and this network."),
    (DIRECT, "Your domain", "Your router has to forward the ports 80 and 443."),
    (TUNNEL, "Your domain through Cloudflare", "Nothing to change in your router."),
    (OWN, "Your own web server", "nginx, Apache, Caddy or IIS on this computer."),
)


class OtherSites(QWidget):
    """The switch, the list, and what all of them share."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__()
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.objOptions = self.objEngine.settings.objWebsites
        self._objTask: Task | None = None
        self._strPage = ""
        self._varDrawn: object = None
        layMain = QVBoxLayout(self)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(12)
        self.pnlPower = FeatureForm(
            self.objBridge,
            "websites",
            lambda _blnOn: self.refresh(),
            lstPoints=(
                ("folder", "From any folder"),
                ("package", "PHP and MariaDB"),
                ("lock", "Each one kept apart"),
            ),
        )
        layMain.addWidget(self.pnlPower)
        self.pnlSites = Group("Websites")
        layMain.addWidget(self.pnlSites)

        self.pnlShared = Group("Addresses")
        self.dicWays: dict[str, Option] = {}
        for strWay, strTitle, strText in WAYS:
            self.dicWays[strWay] = Option(strTitle, strText, lambda strWay=strWay: self._pick_way(strWay))
            self.pnlShared.add(self.dicWays[strWay])
        self.lblDoor = label("")
        self.pnlShared.add(self.lblDoor)
        self.wgtNameLine = Line(
            "Every website needs a name", "Give it one under More, Edit.", button("Get a domain", self._get_name)
        )
        self.pnlShared.add(self.wgtNameLine)
        self.wgtOwnLine = Line("Settings for your web server", "", button("Show settings", self._show_own))
        self.pnlShared.add(self.wgtOwnLine)
        self.btnServer = button("Change", self._pick_server)
        self.wgtServerLine = Line("Web server", "", self.btnServer)
        self.pnlShared.add(self.wgtServerLine)
        self.wgtWall = WallLine(frmWindow, "tcp")
        self.pnlShared.add(self.wgtWall)
        layMain.addWidget(self.pnlShared)
        self.pnlData = Group("Database")
        self.wgtDataLine = Line("", "", button("Change", self._pick_database))
        self.pnlData.add(self.wgtDataLine)
        layMain.addWidget(self.pnlData)
        layMain.addStretch(1)
        self.refresh()

    @property
    def objWork(self) -> Websites | None:
        """The part that runs them, while it is on."""
        return self.objEngine.objFeatures.get("websites")

    # What is shown

    def refresh(self) -> None:
        """Shows how the websites are doing."""
        blnOn = bool(self.objEngine.settings.dicFeatures.get("websites"))
        self.pnlPower.show_as(blnOn)
        objWork = self.objWork
        self.pnlSites.setVisible(blnOn and objWork is not None)
        self.pnlShared.setVisible(blnOn and objWork is not None and bool(self.objOptions.lstSites))
        self.pnlData.setVisible(self.pnlShared.isVisibleTo(self))
        if not blnOn or objWork is None:
            return
        self._draw(objWork)
        blnTheirs, intPort = self.objOptions.blnTheirs, self.objOptions.intTheirPort
        self.wgtDataLine.lblName.setText(shown("One that was here before" if blnTheirs else "MariaDB, by the app"))
        self.wgtDataLine.lblHelp.setText(shown(f"Port {intPort}") if blnTheirs else "")
        self.wgtDataLine.lblHelp.setVisible(blnTheirs)
        for strWay, wgtOption in self.dicWays.items():
            wgtOption.chkMark.setChecked(strWay == self.objOptions.strWay)
            wgtOption.setEnabled(self._objTask is None)
        objServer = next(objOne for objOne in front.SERVERS if objOne.strId == self.objOptions.strWebServer)
        strVersion = objWork.objKit.version(objServer)
        self.wgtServerLine.lblHelp.setText(f"{objServer.strName} {strVersion}".strip())
        self.wgtServerLine.lblHelp.setVisible(True)
        self.btnServer.setEnabled(self._objTask is None)
        strProblem = objWork.door().strProblem if objWork.names() else ""
        self.lblDoor.setText(shown(strProblem))
        self.lblDoor.setVisible(bool(strProblem))
        set_role(self.lblDoor, "warn")
        blnNamed = any(objSite.strAddress for objSite in self.objOptions.lstSites)
        self.wgtNameLine.setVisible(bool(self.objOptions.strWay) and not blnNamed)
        self.wgtOwnLine.setVisible(self.objOptions.strWay == OWN and blnNamed)
        lstHome = [objSite.intPort for objSite in self.objOptions.lstSites if objSite.blnOn and objSite.blnHome]
        if lstHome:
            self.wgtWall.look(lstHome[0])
        elif self.wgtWall.intPort:
            self.wgtWall.forget()

    def _draw(self, objWork: Websites) -> None:
        """Draws the rows again, but only when one of them says something else."""
        strBusy = ""
        if self._objTask is not None:
            strBusy, _, strPage = self._objTask.strDetail.partition(": https://")
            self._strPage, strBusy = f"https://{strPage}" if strPage else "", strBusy or "Getting ready"
        lstRows = [
            (objSite.strId, objSite.strName, self._about(objWork, objSite), objSite.blnOn, objWork.address(objSite))
            for objSite in self.objOptions.lstSites
        ]
        lstNew = [objSite.strId for objSite in self.objOptions.lstSites if objSite.blnSetup]
        if (varNow := (lstRows, lstNew, strBusy, self._strPage)) == self._varDrawn:
            return
        self._varDrawn = varNow
        self.pnlSites.empty()
        for objSite, (_strId, strName, (strAbout, strRole), _blnOn, _strAddress) in zip(
            self.objOptions.lstSites, lstRows, strict=True
        ):
            wgtLine = Line(Name(strName), strAbout, self._controls(objWork, objSite))
            set_role(wgtLine.lblHelp, strRole)
            self.pnlSites.add(wgtLine)
        if not lstRows:
            self.pnlSites.add(label("Choose a folder with a website, or an empty one for a new website.", "soft"))
        if strBusy:
            self.pnlSites.add(label(strBusy, "soft"))
            lstMore = [button("Open the page", lambda: go(self._strPage), "primary")] if self._strPage else []
            self.pnlSites.add_row(*lstMore, button("Cancel", self._cancel), 1)
        else:
            self.pnlSites.add_row(button("Add website", self._add, "primary"), 1, blnJoined=not lstRows)

    def _about(self, objWork: Websites, objSite: WebsiteSettings) -> tuple[str, str]:
        """How a website is doing, its address and what it runs with, and how good that is."""
        strState, strWhy = objWork.state(objSite)
        if strWhy:
            return shown(strWhy), "warn"
        if objSite.strId in objWork.dicOwners and objSite.blnSetup:
            return shown("WordPress is being set up."), "soft"
        if objSite.blnSetup and strState == "Running":
            return shown("Open it to finish the setup. Until then only this computer can."), "warn"
        objProgram = backends.php(objSite.strPhp)
        lstParts = [shown(strState), objWork.address(objSite).partition("://")[2]]
        if objProgram is not None:
            lstParts.append(shown(objProgram.strName))
        if objSite.strDatabase:
            lstParts.append(objWork.objHouse.objDatabase.strName)
        if strPress := objWork.objCare.notes(objSite.strId).strVersion:
            lstParts.append(f"WordPress {strPress}")
        return " · ".join(lstParts if strState == "Running" else [lstParts[0], *lstParts[2:]]), "soft"

    def _controls(self, objWork: Websites, objSite: WebsiteSettings) -> QWidget:
        """What can be done with one website."""
        wgtBox = QWidget()
        layMain = QHBoxLayout(wgtBox)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(8)
        if objWork.state(objSite)[0] == "Running":
            strRole = "primary" if objSite.blnSetup else ""
            btnOpen = button("Open", lambda: go(objWork.address(objSite)), strRole)
            btnOpen.setAccessibleName(shown(f"Open {objSite.strName}"))
            layMain.addWidget(btnOpen)
        btnMore = button("More")
        btnMore.setAccessibleName(shown(f"More about {objSite.strName}"))
        mnuMore = QMenu(btnMore)
        mnuMore.addAction(shown("Edit"), lambda: self._edit(objSite))
        mnuMore.addAction(shown("Open folder"), lambda: show_place(objSite.strFolder))
        if objSite.strDatabase:
            mnuMore.addAction(shown("Database"), lambda: websitecheck.show_database(self.frmWindow, objWork, objSite))
        mnuMore.addAction(
            shown("Backups"), lambda: websitecopies.show(self.frmWindow, objWork, objSite, self._start_job)
        ).setEnabled(not objSite.blnSetup)
        pthErrors = errors_file(objWork.objHouse.own(objSite.strId))
        if pthErrors.is_file() and pthErrors.stat().st_size:
            mnuMore.addAction(shown("Errors"), lambda: show_place(pthErrors))
        mnuMore.addSeparator()
        if care.fits(objSite) and objWork.state(objSite)[0] == "Running":
            mnuMore.addAction(shown("Update WordPress"), lambda: self._renew(objWork, objSite))
        mnuMore.addAction(shown("Check security"), lambda: websitecheck.check(self.frmWindow, objWork, objSite))
        mnuMore.addAction(shown("Standard files"), lambda: websitecheck.show_files(self.frmWindow, objSite))
        mnuMore.addSeparator()
        mnuMore.addAction(shown("Remove"), lambda: self._remove(objWork, objSite))
        btnMore.setMenu(mnuMore)
        layMain.addWidget(btnMore)
        chkOn = Switch(objSite.strName, objSite.blnOn)
        chkOn.toggled.connect(lambda blnOn: self._turn(objSite, blnOn))
        layMain.addSpacing(6)
        layMain.addWidget(chkOn)
        btnMore.setEnabled(self._objTask is None)
        chkOn.setEnabled(self._objTask is None)
        return wgtBox

    # Changing them

    def _turn(self, objSite: WebsiteSettings, blnOn: bool) -> None:
        """Turns one website on or off."""
        objSite.blnOn = blnOn
        self.objBridge.save_soon()

    def _add(self) -> None:
        """Asks for a new website."""
        objWork = self.objWork
        if objWork is None or self._objTask is not None:
            return
        objNew = websiteform.ask(
            self.frmWindow, objWork, WebsiteSettings(strId=uuid4().hex[:12], intPort=objWork.next_port()), blnNew=True
        )
        if objNew is not None:
            self._save(objWork, objNew)

    def _edit(self, objSite: WebsiteSettings) -> None:
        """Changes a website."""
        objWork = self.objWork
        if objWork is None or self._objTask is not None:
            return
        objNew = websiteform.ask(self.frmWindow, objWork, objSite, blnNew=False)
        if objNew is not None:
            self._save(objWork, objNew)

    def _save(self, objWork: Websites, objSite: WebsiteSettings) -> None:
        """Asks about what has to be installed, and gets the website ready."""
        if ask_install(self.frmWindow, objWork.needed(objSite)):
            self._work(lambda objTask, blnReplace: objWork.save(objSite, objTask, blnReplace=blnReplace))

    def _renew(self, objWork: Websites, objSite: WebsiteSettings) -> None:
        """Updates a WordPress now, and says what came of it."""
        lstSaid: list[str] = []
        if self._objTask is None:
            self._work(
                lambda objTask, _blnReplace: lstSaid.append(objWork.keep_new(objSite, objTask)),
                fncSaid=lambda: lstSaid[0] if lstSaid else "",
            )

    def _start_job(self, fncWork, strSaid: str) -> None:
        """Does something with the backups of a website, unless another job is on its way."""
        if self._objTask is None:
            self._work(lambda objTask, _blnReplace: fncWork(objTask), fncSaid=lambda: strSaid)

    def _work(self, fncWork, *, blnReplace: bool = False, fncSaid: Callable[[], str] = str) -> None:
        """Does something slow, and asks when a name leads somewhere else. ``fncSaid`` gives the words for a good end."""
        objTask = self._objTask = Task("Getting the website ready")
        lstTaken: list[str] = []
        lstDone: list[bool] = []

        def work() -> None:
            """The slow part."""
            try:
                fncWork(objTask, blnReplace)
                lstDone.append(True)
            except NameTaken as excError:
                lstTaken.append(str(excError))
            except Cancelled:
                logApp.info("Getting a website ready was cancelled")

        def ended() -> None:
            """Shows how it went."""
            self._objTask, self._strPage = None, ""
            self.refresh()
            if lstDone and (strSaid := fncSaid()):
                self.frmWindow.say(strSaid, "good")
            if lstTaken and Ask.sure(
                self.frmWindow,
                "Lead the name here?",
                f"{lstTaken[0]} Whatever is there now cannot be reached under this name any more.",
                "Lead it here",
                blnDanger=True,
            ):
                self._work(fncWork, blnReplace=True)

        self.objBridge.run(work, fncEnded=ended)
        self.refresh()

    def _cancel(self) -> None:
        """Stops getting it ready."""
        if self._objTask is not None:
            self._objTask.cancel()

    def _remove(self, objWork: Websites, objSite: WebsiteSettings) -> None:
        """Takes a website out of the list, after asking what happens to its database."""
        frmAsk = Ask(
            self.frmWindow, f"Remove {objSite.strName}?", "Its folder and its files stay.", "Remove", blnDanger=True
        )
        chkData = Switch("Delete its database too", False)
        if objSite.strDatabase:
            frmAsk.layFields.addWidget(Line("Delete its database too", "This cannot be undone.", chkData))
        if frmAsk.exec():
            blnData = chkData.isChecked()
            self._work(lambda _objTask, _blnReplace: objWork.remove(objSite, blnDatabase=blnData))

    # What all of them share

    def _pick_way(self, strWay: str) -> None:
        """Chooses how names lead here, and gets it ready for the websites that have one."""
        objWork = self.objWork
        if objWork is None or self._objTask is not None or strWay == self.objOptions.strWay:
            self.refresh()
            return
        if ask_install(self.frmWindow, objWork.way_needs(strWay)):
            self._work(lambda objTask, blnReplace: objWork.set_way(strWay, objTask, blnReplace=blnReplace))
        else:
            self.refresh()

    def _show_own(self) -> None:
        """Shows what belongs into the settings of the user's web server."""
        dicNames = {objSite.strAddress: objSite.intPort for objSite in self.objOptions.lstSites if objSite.strAddress}
        OwnServer(self.frmWindow, dicNames).exec()

    def _pick_database(self) -> None:
        """Lets the websites use another database server."""
        if self.objWork is not None and self._objTask is None:
            choose(self.frmWindow, self.objWork)
            self.refresh()

    def _get_name(self) -> None:
        """Shows where names can be had."""
        names.show(self.frmWindow)

    def _pick_server(self) -> None:
        """Lets another web server do the same."""
        objWork = self.objWork
        if objWork is None or self._objTask is not None:
            return
        objPick = ask_server(self.frmWindow, objWork.objKit, self.objOptions.strWebServer)
        if objPick is not None:
            self._work(lambda objTask, _blnReplace: objWork.set_server(objPick.strId, objPick.strLine, objTask))
