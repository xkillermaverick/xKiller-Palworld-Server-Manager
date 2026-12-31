"""Virus scanners: which ones look at files, what they found, and what happens with it."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QWidget

from ..core import text
from ..core.heldback import Held
from ..core.language import Name, shown
from ..core.layout import WINDOWS
from ..core.scanners import Answer, ClamAv, Defender, OtherAntivirus, clamav, virustotal
from ..core.tasks import Task
from .forms import Form
from .links import go
from .widgets import Ask, Empty, Group, Line, Pane, Switch, button, row

if TYPE_CHECKING:
    from ..core.parts.scanner import Finding, Looked, VirusScanner
    from .window import Window

FEATURE = "virus_scanner"
KEY = "virustotal_key"
_ANSWERS = {Answer.CLEAN: "found nothing", Answer.FOUND: "warns", Answer.UNSURE: "could not say"}


def answers(lstSaid: list[list[str]]) -> str:
    """What each scanner said about a file, in one line."""
    lstParts = []
    for strScanner, strAnswer, strWords in lstSaid:
        strPart = f"{strScanner} {_ANSWERS.get(Answer(strAnswer), strAnswer)}"
        lstParts.append(f"{strPart}: {strWords}".rstrip(".") + "." if strWords else f"{strPart}.")
    return " ".join(lstParts) or "You trust this file."


class Scanners(Pane):
    """The tab about virus scanners."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the tab."""
        super().__init__()
        self.layColumn.setSpacing(26)
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.objClam = ClamAv(self.objEngine.objPaths.tools)
        self._objSetUp: Task | None = None
        self._strShown = ""

        self.pnlHeld = Group("Quarantine", "Nothing opens them until you decide.")
        self.layColumn.addWidget(self.pnlHeld)
        self._scanners()
        self.pnlServer = Group("Server folder", "Programs, mods and downloads.")
        self.pnlServer.setVisible(not self.objEngine.distant)
        self.layColumn.addWidget(self.pnlServer)
        self._choices()
        self.pnlLooked = Group("Last scanned")
        self.layColumn.addWidget(self.pnlLooked)
        self.objBridge.sigScan.connect(self.show_news)
        self.show_news()

    # Building

    def _scanners(self) -> None:
        """The scanners, each with its own switch."""
        objChoice = self.objEngine.settings.objScanner
        pnlWhich = Group("Virus scanners", "One warning is enough to quarantine a file.")
        if WINDOWS:
            strProblem = Defender().problem()
            chkDefender = self._switch("Microsoft Defender", "blnDefender", blnReady=not strProblem)
            pnlWhich.add(Line("Microsoft Defender", strProblem or "Comes with Windows.", chkDefender))
            objOther = OtherAntivirus()
            strProblem = objOther.problem()
            chkOther = self._switch(objOther.strName, "blnOther", blnReady=not strProblem)
            strWhich = strProblem or "The antivirus that is installed here."
            pnlWhich.add(Line(objOther.strName, strWhich, chkOther))
        self.btnClam = button("Set up", self._set_up)
        self.btnClamGone = button("Remove", self._remove_clam)
        self.chkClam = self._switch("ClamAV", "blnClam", blnReady=True)
        self.wgtClam = Line("ClamAV", "", self._beside(self.btnClamGone, self.btnClam, self.chkClam))
        pnlWhich.add(self.wgtClam)
        chkOnline = self._switch("VirusTotal", "blnLookUp", blnReady=True)
        strOnline = "Asks about 70 scanners at once. Only the file's fingerprint is sent, never the file."
        pnlWhich.add(Line("VirusTotal", strOnline, chkOnline))
        self.layColumn.addWidget(pnlWhich)

        self.pnlOnline = Form(self.objBridge, "VirusTotal")
        self.pnlOnline.secret(
            "API key",
            "Free with an account there, for private use only. A business needs a premium key.",
            KEY,
            "Paste your key",
        )
        self.pnlOnline.number(
            "Quarantine after", "Single scanners there are wrong too often.", objChoice, "intEngines", "or more warn"
        )
        btnKey = button("Get key", lambda: go(virustotal.KEY_PAGE))
        self.pnlOnline.add_row(btnKey, 1, blnJoined=False)
        self.pnlOnline.setVisible(objChoice.blnLookUp)
        self.layColumn.addWidget(self.pnlOnline)

    @staticmethod
    def _beside(*wgtItems: QWidget) -> QWidget:
        """Several controls next to each other, as one."""
        wgtBox = QWidget()
        layAcross = row(*wgtItems, intSpacing=10)
        layAcross.setContentsMargins(0, 0, 0, 0)
        wgtBox.setLayout(layAcross)
        return wgtBox

    def _switch(self, strTitle: str, strName: str, *, blnReady: bool) -> Switch:
        """The switch of one scanner. The feature runs as long as any of them is on."""
        objChoice = self.objEngine.settings.objScanner
        chkUse = Switch(strTitle, getattr(objChoice, strName) and blnReady)
        chkUse.setEnabled(blnReady)

        def flip(blnOn: bool) -> None:
            """Uses a scanner, or no longer."""
            setattr(objChoice, strName, blnOn)
            blnAny = objChoice.blnDefender or objChoice.blnOther or objChoice.blnClam or objChoice.blnLookUp
            self.objEngine.settings.dicFeatures[FEATURE] = blnAny
            self.objBridge.save_soon()
            if strName == "blnLookUp":
                self.pnlOnline.setVisible(blnOn)
            if strName == "blnClam" and blnOn and self.objClam.problem() and self._objSetUp is None:
                self._set_up()
            self.show_news()

        chkUse.toggled.connect(flip)
        return chkUse

    def _choices(self) -> None:
        """What is looked at, and when."""
        objChoice = self.objEngine.settings.objScanner
        self.pnlChoices = Form(self.objBridge, "What is scanned")
        self.pnlChoices.switch("Downloads, uploads and mods", "Before they are used.", objChoice, "blnDownloads")
        self.pnlChoices.switch(
            "Quarantine unscanned files",
            "For example because a file is too large.",
            objChoice,
            "blnHoldUnsure",
        )
        if not self.objEngine.distant:
            self.pnlChoices.number(
                "Scan the server folder every",
                "",
                objChoice,
                "intEveryDays",
                "days",
                strZero="Only when asked",
            )
        self.layColumn.addWidget(self.pnlChoices)
        pnlPictures = Form(self.objBridge)
        strWhy = "Nothing hidden in a picture gets through."
        pnlPictures.switch("Redraw added pictures", strWhy, objChoice, "blnRedraw")
        self.layColumn.addWidget(pnlPictures)

    # Keeping up to date

    @property
    def _objScanner(self) -> VirusScanner | None:
        """The running feature, or nothing while no scanner is on."""
        return self.objEngine.objFeatures.get(FEATURE)

    def show_news(self) -> None:
        """Shows what changed. The feature starts a moment after its switch, so this is asked for again and again."""
        objScanner = self._objScanner
        blnAny = bool(self.objEngine.settings.dicFeatures.get(FEATURE))
        self.pnlChoices.setVisible(blnAny)
        self._show_clam()
        objTask = objScanner.objTask if objScanner is not None else None
        lstFindings = objScanner.lstFindings if objScanner is not None else []
        lstLooked = list(objScanner.lstLooked) if objScanner is not None else []
        strNow = repr(
            (
                [objHeld.strId for objHeld in self.objEngine.objHeld.lstItems],
                objTask.strDetail if objTask is not None else "",
                [objFinding.strPath for objFinding in lstFindings],
                objScanner is not None and objScanner.strLast,
                [objLooked.dblAt for objLooked in lstLooked],
                blnAny,
            )
        )
        if strNow == self._strShown:
            return
        self._strShown = strNow
        self._show_held()
        self._show_server(objTask, lstFindings)
        self._show_looked(lstLooked)

    def _show_clam(self) -> None:
        """What is known about ClamAV on this computer."""
        strProblem = self.objClam.problem()
        blnThere = self.objClam.folder() is not None
        if self._objSetUp is not None:
            strWords = f"{self._objSetUp.strDetail or 'Starting'}. This can take a few minutes."
        elif not blnThere:
            strHow = "Installed with your system's own packages."
            if WINDOWS:
                strHow = "The app downloads it from its makers, only for itself."
            elif self.objClam.from_makers():
                strHow = "Your Mac asks for the password."
            strWords = f"Free, for every system. Not on this computer yet. {strHow}"
        elif strProblem:
            strWords = strProblem
        else:
            strKind = "Set up by this app." if self.objClam.portable else "Installed on this computer."
            strWords = f"{strKind} Its list of viruses is from {self.objClam.signs_day()}."
        self.wgtClam.lblHelp.setText(shown(strWords))
        self.wgtClam.lblHelp.setVisible(True)
        self.btnClam.setVisible(bool(strProblem) and self._objSetUp is None)
        self.btnClamGone.setVisible(self.objClam.portable and not self.chkClam.isChecked() and self._objSetUp is None)

    def _show_held(self) -> None:
        """The files in the closed folder, newest first."""
        lstHeld = list(self.objEngine.objHeld.lstItems)
        self.pnlHeld.setVisible(bool(lstHeld))
        self.pnlHeld.empty()
        for objHeld in reversed(lstHeld):
            btnThrough = button("Allow", lambda objHeld=objHeld: self._let_through(objHeld))
            btnDelete = button("Delete", lambda objHeld=objHeld: self._delete(objHeld), strKind="danger")
            for btnItem in (btnThrough, btnDelete):
                btnItem.setAccessibleDescription(objHeld.strName)
            strFrom = f" From {objHeld.strFrom}." if objHeld.strFrom else ""
            strWords = f"{answers(objHeld.lstSaid)}{strFrom} {text.when(objHeld.dblAt)}."
            wgtLine = Line(
                Name(objHeld.strName), strWords, self._beside(self._look_up(objHeld.strSha256), btnThrough, btnDelete)
            )
            self.pnlHeld.add(wgtLine)

    @staticmethod
    def _look_up(strSha256: str) -> QWidget:
        """Opens what VirusTotal has about a file, in the browser."""
        btnOnline = button("Details", lambda: go(virustotal.PAGE + strSha256))
        btnOnline.setToolTip(shown("Opens its page at VirusTotal."))
        return btnOnline

    def _show_server(self, objTask: Task | None, lstFindings: list[Finding]) -> None:
        """How the last look at the server folder went, and what was found."""
        self.pnlServer.empty()
        objScanner = self._objScanner
        if objScanner is None:
            self.pnlServer.add(
                Empty(
                    "shield-check",
                    "Turn on Microsoft Defender or ClamAV to scan it." if WINDOWS else "Turn on ClamAV to scan it.",
                )
            )
            return
        if objTask is not None:
            self.pnlServer.add(Line("Scanning", objTask.strDetail, button("Stop", objTask.cancel)))
        else:
            strWhen = f"{text.when(objScanner.dblLast)}" if objScanner.dblLast else "Not scanned yet"
            self.pnlServer.add(Line(strWhen, objScanner.strLast, button("Scan now", self._scan)))
        for objFinding in lstFindings:
            strMore = f" {objFinding.strMore}" if objFinding.strMore else ""
            strWords = f"{objFinding.strScanner}: {objFinding.strThreat}.{strMore}\n{objFinding.strPath}"
            btnHold = button("Quarantine", lambda objFinding=objFinding: self._hold(objFinding))
            btnLeave = button("Keep file", lambda objFinding=objFinding: self._leave(objFinding))
            wgtButtons = self._beside(self._look_up(objFinding.strSha256), btnLeave, btnHold)
            self.pnlServer.add(Line(Path(objFinding.strPath).name, strWords, wgtButtons))

    def _show_looked(self, lstLooked: list[Looked]) -> None:
        """The files that were looked at last."""
        self.pnlLooked.setVisible(bool(lstLooked))
        self.pnlLooked.empty()
        for objLooked in reversed(lstLooked[-10:]):
            strEnd = " Quarantined." if objLooked.blnHeld else ""
            self.pnlLooked.add(
                Line(Name(objLooked.strName), f"{answers(objLooked.lstSaid)}{strEnd} {text.when(objLooked.dblAt)}.")
            )

    # What people do here

    def _scan(self) -> None:
        """Looks at the server folder now."""
        objScanner = self._objScanner
        if objScanner is None or objScanner.scan_server() is None:
            self.frmWindow.say("VirusTotal only knows single files. Turn on another scanner for the server folder.")

    def _set_up(self) -> None:
        """Puts ClamAV on this computer, or gets its list of viruses."""
        if self.objClam.folder() is None and not self.objClam.can_install():
            go(clamav.PAGE)
            self.frmWindow.say("Install it with your system's packages.")
            return
        objTask = Task("ClamAV", lambda _objTask: self.objBridge.sigScan.emit())
        objTask.objTransfers = self.objEngine.objTransfers
        self._objSetUp = objTask

        def work() -> None:
            """Installs what is missing."""
            if self.objClam.folder() is None:
                self.objClam.install(objTask)
            else:
                self.objClam.renew(objTask)

        def ended() -> None:
            """Shows the buttons again, whatever happened."""
            self._objSetUp = None
            self._show_clam()

        self._show_clam()
        self.objBridge.run(work, strSaid="ClamAV is ready.", fncEnded=ended)

    def _remove_clam(self) -> None:
        """Deletes the copy of ClamAV this app set up."""
        if Ask.sure(
            self.frmWindow, "Remove ClamAV?", "Deletes the copy this app set up, with its list of viruses.", "Remove"
        ):
            self.objBridge.run(self.objClam.remove, lambda _: self._show_clam())

    def _let_through(self, objHeld: Held) -> None:
        """Puts a file where it was going, after asking."""
        strText = f"{answers(objHeld.lstSaid)} Only do this when you know where the file comes from."
        if not Ask.sure(self.frmWindow, f"Allow {objHeld.strName}?", strText, "Allow", blnDanger=True):
            return
        objScanner = self._objScanner
        if objScanner is None:
            self.objBridge.run(lambda: self.objEngine.objHeld.let_through(objHeld), lambda _: self._again())
        else:
            self.objBridge.run(lambda: objScanner.let_through(objHeld), self._went_through)

    def _went_through(self, strSaid: str) -> None:
        """Says where a file went that was let through."""
        self._again()
        self.frmWindow.say(strSaid, "good")

    def _delete(self, objHeld: Held) -> None:
        """Deletes a held file, after asking."""
        if Ask.sure(self.frmWindow, f"Delete {objHeld.strName}?", "This cannot be undone.", "Delete", blnDanger=True):
            self.objBridge.run(lambda: self.objEngine.objHeld.delete(objHeld), lambda _: self._again())

    def _hold(self, objFinding: Finding) -> None:
        """Takes a file out of the server folder."""
        strText = "It goes to the closed folder and can go back later. The server may need it, so stop the server first."
        objScanner = self._objScanner
        if objScanner is not None and Ask.sure(self.frmWindow, "Quarantine this file?", strText, "Quarantine"):
            self.objBridge.run(lambda: objScanner.hold(objFinding), lambda _: self._again())

    def _leave(self, objFinding: Finding) -> None:
        """Trusts a file in the server folder from now on."""
        objScanner = self._objScanner
        if objScanner is not None:
            self.objBridge.run(lambda: objScanner.leave(objFinding), lambda _: self._again())

    def _again(self) -> None:
        """Shows everything anew."""
        self._strShown = ""
        self.show_news()
