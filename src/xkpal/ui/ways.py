"""Where people choose how the server runs: by itself, with Wine, in a container, or through a program that keeps it.

Nothing changes while somebody looks around here. The choices are kept in a draft until "Use this" is pressed.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QButtonGroup, QLineEdit, QVBoxLayout

from ..core import packages, ways
from ..core.language import shown
from ..core.layout import LINUX, MAC, WINDOWS, ServerLayout
from ..core.settings import WaySettings
from ..core.tasks import Task
from ..core.ways.choices import WAYS
from ..core.ways.container import IMAGE, TOOLS, ContainerServer, Tool, package
from ..core.ways.keeper import Found
from ..core.ways.kept import KINDS
from ..core.ways.services import OtherContainer
from ..core.ways.survey import Survey, look_around
from .forms import Choice, Form
from .widgets import Ask, Line, Option, Panel, Section, button, clear, label

if TYPE_CHECKING:
    from .window import Window

SANDBOX_HELP = (
    "The server can change nothing outside its own folder."
    if WINDOWS
    else "The server sees only its own folder. Your files, other programs and other disks are out of its reach."
)


class KeeperForm(Form):
    """Which program looks after the server, and how this app reaches it."""

    def __init__(
        self,
        frmWindow: Window,
        objDraft: WaySettings,
        objSurvey: Survey | None,
        fncDraft: Callable[[], object],
        *,
        blnDistant: bool = False,
    ) -> None:
        """Shows the fields for the program that is chosen in the draft."""
        super().__init__(frmWindow.objBridge, fncDraft=fncDraft)
        self.frmWindow, self.objDraft, self.objSurvey = frmWindow, objDraft, objSurvey
        self.lstKinds = [objKind for objKind in KINDS if objKind.strNeeds or not blnDistant]
        self.txtPassword: QLineEdit | None = None
        self.cboServer: Choice | None = None
        if objDraft.strKeeper not in [objKind.strId for objKind in self.lstKinds]:
            tupKept = objSurvey.tupKept if objSurvey else ()
            # What was found on this computer is most likely what is meant.
            objDraft.strKeeper = tupKept[0][0] if tupKept and not blnDistant else self.lstKinds[0].strId
        self._fill()

    def _fill(self) -> None:
        """Shows only the fields the chosen program needs."""
        self.empty()
        objKind = next(objKind for objKind in self.lstKinds if objKind.strId == self.objDraft.strKeeper)
        lstNames = [(objItem.strId, objItem.strTitle) for objItem in self.lstKinds]
        self.choice("Which program", objKind.strHelp, self.objDraft, "strKeeper", lstNames, lambda _strId: self._changed())
        if objKind.strNeeds:
            self._add_sign_in(objKind.strNeeds == "user")
            return
        self.txtPassword = None
        lstFound = [Found(strId, strTitle) for strKind, strId, strTitle in self._found() if strKind == objKind.strId]
        if self.objDraft.strKept and self.objDraft.strKept not in [objFound.strId for objFound in lstFound]:
            lstFound.append(Found(self.objDraft.strKept, self.objDraft.strKept))
        if lstFound:
            self._add_servers(lstFound)
        else:
            strWords = "Looking" if self.objSurvey is None else "None was found that has to do with this server's folder."
            self.add(Line("Server", strWords))

    def _found(self) -> tuple[tuple[str, str, str], ...]:
        """The programs that already look after this folder."""
        return self.objSurvey.tupKept if self.objSurvey else ()

    def _changed(self) -> None:
        """Another program was chosen, which calls its servers something else."""
        self.objDraft.strKept = ""
        self._fill()

    def _add_sign_in(self, blnUser: bool) -> None:
        """The address, the user and the password of a panel, and a button that looks for its servers."""
        objSaved = self.objBridge.objEngine.settings.objServer.objWay
        self.text(
            "Address", "", self.objDraft, "strUrl", "http://127.0.0.1:8080" if blnUser else "https://panel.example.com"
        )
        if blnUser:
            self.text("User", "", self.objDraft, "strUser", "")
        self.txtPassword = QLineEdit()
        self.txtPassword.setEchoMode(QLineEdit.EchoMode.Password)
        self.txtPassword.setMaxLength(1000)
        self.txtPassword.setFixedWidth(270)
        if objSaved.strKeeper == self.objDraft.strKeeper and self.objBridge.objEngine.objSecrets.has("keeper_password"):
            self.txtPassword.setPlaceholderText(shown("Saved"))
        self.txtPassword.returnPressed.connect(self._look)
        self.txtPassword.textChanged.connect(lambda _strText: self._tell())
        self.add(Line("Password" if blnUser else "API key", "", self.txtPassword))
        self.btnLook = button("Find my servers", self._look)
        self.add_row(self.btnLook, 1, blnJoined=False)
        if self.objDraft.strKept:
            self._add_servers([Found(self.objDraft.strKept, self.objDraft.strKept)])

    def _add_servers(self, lstFound: list[Found]) -> None:
        """The list to choose the server from. The first one is chosen when there is no choice yet."""
        if self.cboServer is not None:
            self.cboServer.parentWidget().setParent(None)
            self.cboServer = None
        if self.objDraft.strKept not in [objFound.strId for objFound in lstFound]:
            self.objDraft.strKept = lstFound[0].strId
        lstNames = [
            (objFound.strId, f"{objFound.strTitle} ({objFound.strDetail})" if objFound.strDetail else objFound.strTitle)
            for objFound in lstFound
        ]
        self.cboServer = self.choice("Server", "", self.objDraft, "strKept", lstNames)
        self._tell()

    def _tell(self) -> None:
        """Lets the page know that something is different now."""
        if self._fncDraft is not None:
            self._fncDraft()

    @property
    def password(self) -> str | None:
        """The password that was typed, or nothing when the saved one is meant."""
        return self.txtPassword.text() or None if self.txtPassword is not None else None

    def _look(self) -> None:
        """Signs in and asks which servers there are."""
        objAsked = replace(self.objDraft)
        strPassword = self.password or self.objBridge.objEngine.objSecrets.get("keeper_password")
        self.btnLook.setEnabled(False)
        self.btnLook.setText(shown("Looking"))

        def show(lstFound: list[Found]) -> None:
            """Lists the servers."""
            if objAsked.strKeeper != self.objDraft.strKeeper:
                return
            if lstFound:
                self._add_servers(lstFound)
            else:
                self.frmWindow.say("This user can sign in, but may not see any server there.", "warn")

        def ended() -> None:
            """Brings the button back."""
            self.btnLook.setEnabled(True)
            self.btnLook.setText(shown("Find my servers"))

        self.objBridge.run(lambda: ways.keeper(objAsked, strPassword).find(), show, fncEnded=ended)


class PanelLink(Section):
    """Connects AMP or a panel to a server on another computer, so that it can be started from here too."""

    def __init__(self, frmWindow: Window) -> None:
        """Shows the fields, and whether something is connected now."""
        super().__init__(
            "Start it from here too",
            "The server's own connection cannot start it. If AMP, Pelican or Pterodactyl runs it, this app can ask them to "
            "start, stop and update it.",
        )
        self.frmWindow, self.objEngine = frmWindow, frmWindow.objEngine
        self.layOuter.addSpacing(6)
        objNow = self.objEngine.settings.objServer.objWay
        self.objDraft = replace(objNow, strWay="kept")
        self.frmKeeper = KeeperForm(frmWindow, self.objDraft, None, lambda: None, blnDistant=True)
        self.layOuter.addWidget(self.frmKeeper)
        self.btnStop = button("Disconnect", self._stop)
        self.lblState = label("", "soft")
        self.btnUpdate = button("Update the server", self._update)
        self.add_row(button("Connect", self._use), self.btnUpdate, self.btnStop, self.lblState)
        self._show()

    def _show(self) -> None:
        """Says if something is connected."""
        blnOn = self.objEngine.can_start
        self.btnStop.setVisible(blnOn)
        self.btnUpdate.setVisible(blnOn)
        self.lblState.setText(shown("Connected. The start button is at the top." if blnOn else ""))

    def _use(self) -> None:
        """Connects it, after asking the program about the server once."""
        objDraft, strPassword = replace(self.objDraft), self.frmKeeper.password
        if not objDraft.strKept:
            self.frmWindow.say("Press Find my servers and choose one first.", "bad")
            return
        strSecret = strPassword or self.objEngine.objSecrets.get("keeper_password")

        def work() -> None:
            """Asks first, so that nothing is kept that does not work."""
            ways.keeper(objDraft, strSecret).phase()
            self.objEngine.use_way(objDraft, strPassword)

        self.frmWindow.objBridge.run(work, lambda _varNothing: self._show(), strSaid="Connected.")

    def _update(self) -> None:
        """Lets the program update the server. Players are warned first when it runs."""
        if self.objEngine.objSnapshot.running and not Ask.sure(
            self.frmWindow, "Update the server now?", "It stops for a few minutes. Players are warned first.", "Update"
        ):
            return
        self.frmWindow.objBridge.attempt(lambda: self.objEngine.install_server(intSeconds=60))

    def _stop(self) -> None:
        """Forgets the program and its password."""
        if self.frmWindow.objBridge.attempt(lambda: self.objEngine.use_way(WaySettings(), "")):
            self._show()


class WayPicker(Section):
    """The choices, the details of the chosen one, and the button that makes it so."""

    def __init__(self, frmWindow: Window, fncUsed: Callable[[], object] | None = None) -> None:
        """Shows what is in use and looks around for the rest."""
        super().__init__(
            "How it runs", "Whatever you choose, the server's folder, worlds and settings stay on this computer."
        )
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self._fncUsed = fncUsed
        self.objDraft = replace(self.objEngine.settings.objServer.objWay)
        self.objSurvey: Survey | None = None
        self._objSetUp: Task | None = None
        self._frmKeeper: KeeperForm | None = None
        self.layOuter.addSpacing(6)
        self.pnlWays = Panel()
        self.objWays = QButtonGroup(self)
        self.dicOptions: dict[str, Option] = {}
        for objWay in WAYS:
            if objWay.strId == "wine" and WINDOWS:
                continue
            wgtOption = Option(objWay.strTitle, objWay.strHelp, lambda strId=objWay.strId: self._pick(strId))
            wgtOption.setEnabled(objWay.strId != "direct" or not MAC)
            self.objWays.addButton(wgtOption.chkMark)
            self.dicOptions[objWay.strId] = wgtOption
            self.pnlWays.add(wgtOption)
        if self.objDraft.strWay not in self.dicOptions or (MAC and self.objDraft.strWay == "direct"):
            self.objDraft.strWay = "container" if MAC else "direct"
        self.dicOptions[self.objDraft.strWay].chkMark.setChecked(True)
        self.layOuter.addWidget(self.pnlWays)
        self.layOuter.addSpacing(8)
        self.layMore = QVBoxLayout()
        self.layOuter.addLayout(self.layMore)
        self.btnUse = button("Use this", self._use, "primary")
        self.lblState = label("", "soft")
        self.add_row(self.btnUse, self.lblState)
        self._show()

    # Looking

    def look(self) -> None:
        """Looks for everything a way needs. This starts other programs, so it is only done while the page is seen."""
        strFolder = self.objEngine.settings.objServer.strFolder
        self.objBridge.run(lambda: look_around(strFolder), self._looked)

    def _looked(self, objSurvey: Survey) -> None:
        """Shows what was found. Fields somebody is typing in stay as they are."""
        blnFirst, self.objSurvey = self.objSurvey is None, objSurvey
        if self.objDraft.strWay != "kept" or blnFirst:
            self._show()
        else:
            self._show_words()

    # Showing

    def _pick(self, strWay: str) -> None:
        """Another way was picked, but is not used yet."""
        self.objDraft.strWay = strWay
        self._show()

    def _show(self) -> None:
        """Shows the details of the picked way."""
        clear(self.layMore)
        self._frmKeeper = None
        if self.objDraft.strWay == "kept":
            frmMore = self._frmKeeper = KeeperForm(self.frmWindow, self.objDraft, self.objSurvey, self._show_words)
        else:
            frmMore = Form(self.objBridge, fncDraft=self._show_words)
            if self.objDraft.strWay == "container":
                self._add_container(frmMore)
            elif self.objDraft.strWay == "wine":
                self._add_wine(frmMore)
            if self.objDraft.strWay != "container" and not MAC:
                self._add_sandbox(frmMore)
        self.layMore.addWidget(frmMore)
        self._show_words()

    def _show_words(self) -> None:
        """Says which way is in use, and which others would work."""
        objNow = self.objEngine.settings.objServer.objWay
        blnServer = bool(self.objEngine.settings.objServer.strFolder)
        for strId, wgtOption in self.dicOptions.items():
            if strId == objNow.strWay and blnServer:
                wgtOption.tell("In use", "good")
            elif self.objSurvey is None:
                wgtOption.tell("")
            else:
                wgtOption.tell(self.objSurvey.status(strId, self.objDraft.strTool))
        if self._objSetUp is not None:
            self.lblState.setText(shown(f"{self._objSetUp.strDetail or 'Starting'}. This can take a few minutes."))
        else:
            self.lblState.setText("")
        blnTyped = self._frmKeeper is not None and self._frmKeeper.password is not None
        self.btnUse.setEnabled(self._objSetUp is None and (blnTyped or self.objDraft != objNow))

    def _add_wine(self, frmMore: Form) -> None:
        """Which Wine or Proton to use, or how to get one."""
        tupWines = self.objSurvey.tupWines if self.objSurvey else ()
        if self.objSurvey is not None and not tupWines:
            strWords = "Not on this computer yet. " + (
                "On a Mac with an Apple processor it also needs Rosetta, so a container is easier there."
                if MAC
                else "Proton, which comes with Steam, works too."
            )
            frmMore.add(Line("Wine", strWords, self._installer(packages.WINE)))
            return
        lstWines = [
            ("", f"Automatic, now {tupWines[0].strTitle}" if tupWines else "Automatic"),
            *((objWine.strProgram, objWine.strTitle) for objWine in tupWines),
        ]
        if self.objDraft.strWine and self.objDraft.strWine not in dict(lstWines):
            lstWines.append((self.objDraft.strWine, Path(self.objDraft.strWine).name))
        frmMore.choice("Which Wine", "It gets a folder of its own, apart from yours.", self.objDraft, "strWine", lstWines)

    def _add_container(self, frmMore: Form) -> None:
        """Docker or Podman, and the image the server runs in."""
        objFirst = self.objSurvey.tool("") if self.objSurvey else None
        strFirst = f"Automatic, now {objFirst.strTitle}" if objFirst else "Automatic"
        lstTools = [("", strFirst), *((strId, strId.capitalize()) for strId in TOOLS)]
        frmMore.choice("Program", "", self.objDraft, "strTool", lstTools, lambda _strId: self._show())
        objTool = self.objSurvey.tool(self.objDraft.strTool) if self.objSurvey else None
        if self.objSurvey is not None and objTool is None:
            strWanted = self.objDraft.strTool
            # Podman is free for everyone and works without rights on Linux. On the others Docker is easier to set up.
            strWanted = strWanted or ("podman" if LINUX else "docker")
            frmMore.add(
                Line(strWanted.capitalize(), "Not on this computer yet. It is free.", self._installer(package(strWanted)))
            )
        elif objTool is not None and objTool.strProblem:
            btnWake = button(
                f"Start {objTool.strTitle}", lambda: self._set_up(Tool(objTool.strProgram).wake, "It runs now.")
            )
            frmMore.add(Line(objTool.strTitle, objTool.strProblem, btnWake if objTool.asleep else None))
        frmMore.text(
            "Image",
            "What the container is made from. Leave it empty for the usual one, by thijsvanloef.",
            self.objDraft,
            "strImage",
            IMAGE,
        )
        objProcess = self.objEngine.objProcess
        if isinstance(objProcess, ContainerServer) and objTool is not None and objTool.ready:
            btnRenew = button("Get the newest", lambda: self._set_up(objProcess.renew_image, "You have the newest one."))
            frmMore.add(Line("Newer image", "Used the next time the server starts.", btnRenew))

    def _add_sandbox(self, frmMore: Form) -> None:
        """The switch for the sandbox."""
        chkSandbox = frmMore.switch("Keep it in a sandbox", SANDBOX_HELP, self.objDraft, "blnSandbox")
        if self.objSurvey is not None and self.objSurvey.strSandbox:
            if self.objSurvey.blnSandboxMissing:
                frmMore.add(
                    Line("Bubblewrap", "The sandbox needs this small program.", self._installer(packages.BUBBLEWRAP))
                )
            else:
                frmMore.add(label(self.objSurvey.strSandbox, "soft"))
            chkSandbox.setEnabled(self.objDraft.blnSandbox)

    # Getting what is missing

    def _installer(self, objPackage: packages.Package):
        """The button that installs a program."""
        return button("Install", lambda: self._set_up(objPackage.install, f"{objPackage.strName} is installed."))

    def _set_up(self, fncWork: Callable[[Task], object], strSaid: str) -> None:
        """Does something slow with a program, shows how it goes, and looks around again."""
        if self._objSetUp is not None:
            return
        self._objSetUp = objTask = Task("Getting ready", lambda _objTask: self.objBridge.sigScan.emit())
        self.objBridge.sigScan.connect(self._show_words)

        def ended() -> None:
            """Whatever happened, shows how things are now."""
            self._objSetUp = None
            self.objBridge.sigScan.disconnect(self._show_words)
            self._show_words()
            self.look()

        self._show_words()
        self.objBridge.run(lambda: fncWork(objTask), strSaid=strSaid, fncEnded=ended)

    # Using it

    def _use(self) -> None:
        """Changes the way, after saying what that means when files have to be downloaded."""
        objDraft, strPassword = replace(self.objDraft), self._frmKeeper.password if self._frmKeeper else None
        strFolder = self.objEngine.settings.objServer.strFolder
        blnFetch = False
        if objDraft.strWay == "kept" and not objDraft.strKept:
            self.frmWindow.say("Choose the server first.", "bad")
            return
        if strFolder and self.objEngine.objLayout is not None and self.objEngine.objLayout.installed:
            objNew = ways.layout(Path(strFolder), objDraft)
            blnFetch = not objNew.installed
            if blnFetch and not self._sure_to_fetch(objNew):
                return

        def work() -> str:
            """Makes the change, and looks for a container that would undo changes to the world settings."""
            self.objEngine.use_way(objDraft, strPassword)
            if objDraft.strWay == "kept" and objDraft.strKeeper == "container":
                objKeeper = ways.keeper(objDraft)
                if isinstance(objKeeper, OtherContainer) and objKeeper.rewrites():
                    return (
                        "This container writes the world settings again at each start, so changes made here are lost. "
                        "Set DISABLE_GENERATE_SETTINGS to true in its own settings to prevent that."
                    )
            return ""

        def done(strWarning: str) -> None:
            """Shows the server the new way."""
            if blnFetch:
                self.objBridge.attempt(lambda: self.objEngine.install_server(Path(strFolder)))
            # Mods are for the Windows server, so the list at the side can be another one now.
            self.frmWindow.forget_pages(self.frmWindow.strCurrent)
            self.frmWindow.fill_nav()
            self._show()
            if strWarning:
                self.frmWindow.say(strWarning, "warn")
            else:
                self.frmWindow.say("Used from the next start on." if strFolder else "Chosen.", "good")
            if self._fncUsed is not None:
                self._fncUsed()

        self.objBridge.run(work, done)

    def _sure_to_fetch(self, objNew: ServerLayout) -> bool:
        """Asks before the server's program is replaced by the one for another system."""
        strNew, strOld = ("Windows", "Linux") if objNew.blnWindows else ("Linux", "Windows")
        return Ask.sure(
            self.frmWindow,
            f"Download the server for {strNew}?",
            f"This folder holds the server for {strOld}, which does not run this way. Steam replaces its program files, "
            "about 5 GB. Your worlds and settings stay.",
            "Download",
        )
