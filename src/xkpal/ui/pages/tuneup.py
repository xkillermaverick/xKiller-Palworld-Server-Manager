"""Finds and fixes what is wrong with the settings files, and sets how fast the server runs."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ...core import doctor, presets, text, tuning
from ...core.layout import WINDOWS
from ..forms import Choice, Form
from ..widgets import EDGE, Ask, Banner, Group, Line, Page, Panel, Switch, Table, Tile, button, label, row

if TYPE_CHECKING:
    from ..window import Window


def words_for(intRate: int) -> str:
    """A speed in words."""
    if intRate in (0, tuning.NORMAL):
        return f"{tuning.NORMAL} (the server's own)" if intRate == 0 else f"{intRate} (written down)"
    return str(intRate)


class Verdict(QWidget):
    """The answer in one line, with the button that deals with it."""

    def __init__(self, fncFix: Callable[[], object], fncAgain: Callable[[], object]) -> None:
        """Shows the outcome of the check with its buttons."""
        super().__init__()
        layAcross = QHBoxLayout(self)
        layAcross.setContentsMargins(*EDGE)
        layAcross.setSpacing(14)
        self.wgtTile = Tile("search", "gray", 36)
        layAcross.addWidget(self.wgtTile)
        layWords = QVBoxLayout()
        layWords.setSpacing(1)
        self.lblTitle, self.lblHelp = label("Looking", "name"), label("", "soft")
        layWords.addWidget(self.lblTitle)
        layWords.addWidget(self.lblHelp)
        layAcross.addLayout(layWords, 1)
        layAcross.addWidget(button("Check again", fncAgain))
        self.btnFix = button("Fix all", fncFix, "primary")
        layAcross.addWidget(self.btnFix)

    def show_for(self, intWrong: int, intAdvice: int) -> None:
        """Shows how much there is to fix."""
        # A single problem has its own button already.
        self.btnFix.setVisible(intWrong > 1)
        if intWrong:
            self.wgtTile.show_as("circle-alert", "orange")
            self.lblTitle.setText(f"{text.count(intWrong, 'thing')} to fix")
            self.lblHelp.setText("Your old file is kept beside the new one.")
        else:
            self.wgtTile.show_as("circle-check", "green")
            self.lblTitle.setText("The server can read all of your settings")
            self.lblHelp.setText("There are suggestions below." if intAdvice else "There is nothing to fix.")


class TuneUp(Page):
    """The page that repairs settings and chooses the speed."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Tune-up", "Fix settings that do not work, and choose how fast the server runs.")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.lstFindings: list[doctor.Finding] = []
        self._tupShown: tuple[object, ...] = ()
        self._tupSpeeds: tuple[object, ...] = ()

        self.wgtBanner = Banner()
        self.add(self.wgtBanner)
        self.pnlCheck = Group("Settings check")
        self.wgtVerdict = Verdict(self._fix_all, self._look)
        self.pnlCheck.add(self.wgtVerdict)
        self.pnlWrong = Panel(blnPlain=True)
        self.pnlCheck.add(self.pnlWrong, blnJoined=True)
        self.add(self.pnlCheck)
        self.pnlAdvice = Group("Suggestions", "These can be on purpose, so nothing here changes by itself.")
        self.pnlTips = Panel(blnPlain=True)
        self.pnlAdvice.add(self.pnlTips)
        self.add(self.pnlAdvice)

        objLaunch = self.objEngine.settings.objServer.objLaunch
        pnlSpeed = Form(self.objBridge, "Server speed")
        self.cboRate = Choice()
        self.cboRate.setMinimumWidth(200)
        self.cboRate.currentIndexChanged.connect(lambda _: self._change(intTickRate=self.cboRate.currentData()))
        pnlSpeed.add(
            Line(
                "Ticks each second",
                "How often the server works out the world. 120 can feel smoother, but it needed almost twice the processor "
                "time when it was measured, and it does not cure rubber-banding.",
                self.cboRate,
            )
        )
        self.chkData = Switch("Allow more data for each player")
        self.chkData.toggled.connect(lambda blnOn: self._change(blnRaisedData=blnOn))
        pnlSpeed.add(
            Line(
                "Allow more data for each player",
                "Some hosts suggest it for rubber-banding while the server's speed stays near 60. Nobody has published "
                "numbers for it, so change this alone and compare.",
                self.chkData,
            )
        )
        pnlInside = Form(self.objBridge, blnPlain=True)

        def flags(blnOn: bool) -> None:
            """Shows the fields that belong to the start options for speed."""
            pnlInside.setVisible(blnOn)
            self._look()

        pnlSpeed.switch(
            "Use the multithreading options",
            "These helped older versions. Since 1.0, Pocketpair says leaving them out may run better.",
            objLaunch,
            "blnPerformanceFlags",
            flags,
        )
        pnlInside.number("Worker threads", "", objLaunch, "intWorkerThreads", strZero="Automatic")
        pnlInside.setVisible(objLaunch.blnPerformanceFlags)
        pnlSpeed.add(pnlInside, blnJoined=True)
        if WINDOWS:
            pnlSpeed.choice(
                "Priority",
                "How much Windows favors the server over other programs.",
                objLaunch,
                "strPriority",
                (("normal", "Normal"), ("above", "Above normal"), ("high", "High")),
            )
        pnlSpeed.number("Processor cores", f"This PC has {os.cpu_count()}.", objLaunch, "intCores", strZero="All of them")
        objSmoother = next(objItem for objItem in presets.BUILT_IN if objItem.strName == "Smoother")
        pnlSpeed.add(
            Line(
                "Give the server less to do",
                f"{objSmoother.strHelp} You can look the settings over before you save them.",
                button("Fill it in", lambda: self._use(objSmoother)),
            )
        )
        self.add(pnlSpeed)

        self.pnlLog = Group(
            "What each speed did on this PC",
            "Averages from while people played, without the first minutes after a start. Try one speed for an evening, then "
            "another.",
        )
        self.tblList = Table(
            [
                ("Ticks each second", lambda objSpeed: str(objSpeed.intTickRate), lambda objSpeed: objSpeed.intTickRate),
                ("Speed reached", lambda objSpeed: f"{objSpeed.dblFps:.0f}", lambda objSpeed: objSpeed.dblFps),
                ("Processor", lambda objSpeed: f"{objSpeed.dblCpu:.0f}%", lambda objSpeed: objSpeed.dblCpu),
                ("Players", lambda objSpeed: f"{objSpeed.dblPlayers:.1f}", lambda objSpeed: objSpeed.dblPlayers),
                ("Measured for", lambda objSpeed: text.duration(objSpeed.hours * 3600), lambda objSpeed: objSpeed.hours),
            ],
            "Nothing measured yet. Numbers appear here after someone has played for a few minutes.",
            strIcon="gauge",
            strName="What each speed did",
        )
        self.pnlLog.add(self.tblList)
        self.btnOver = button("Start over", self._forget)
        self.pnlLog.layOuter.addSpacing(6)
        self.pnlLog.layOuter.addLayout(row(self.btnOver, 1))
        self.add(self.pnlLog)
        self.finish()
        self._show_speed()

    def shown(self) -> None:
        """The page is seen: checks the settings."""
        self._look()

    # The check

    def _look(self) -> None:
        """Checks the settings files beside the window."""
        if self.objEngine.objWorld is not None:
            self.objBridge.run(self.objEngine.check_settings, self._show)

    def _show(self, lstFindings: list[doctor.Finding]) -> None:
        """Shows everything that was found."""
        self.lstFindings = lstFindings
        for pnlMain, blnAdvice, strAction in ((self.pnlWrong, False, "Fix"), (self.pnlTips, True, "Change it")):
            pnlMain.empty()
            lstItems = [objItem for objItem in lstFindings if objItem.blnAdvice is blnAdvice]
            for intIndex, objItem in enumerate(lstItems):
                btnGo = button(strAction, lambda objItem=objItem: self._fix([objItem]))
                btnGo.setAccessibleName(f"{strAction}: {objItem.strTitle}")
                pnlMain.add(Line(objItem.strTitle, objItem.strText, btnGo), blnJoined=blnAdvice and not intIndex)
            pnlMain.setVisible(bool(lstItems))
        intWrong = sum(not objItem.blnAdvice for objItem in lstFindings)
        self.wgtVerdict.show_for(intWrong, len(lstFindings) - intWrong)
        self.pnlAdvice.setVisible(intWrong < len(lstFindings))
        self._show_speed()

    def _fix_all(self) -> None:
        """Fixes everything that is wrong, but no advice."""
        self._fix([objItem for objItem in self.lstFindings if not objItem.blnAdvice])

    def _fix(self, lstItems: list[doctor.Finding]) -> None:
        """Fixes the given things, after asking if the server must restart for it."""
        # The world's own settings file can only be set aside while the server is closed.
        if any(objItem.pthWorld is not None for objItem in lstItems) and self.frmWindow.objLatest.running:
            intOnline = len(self.frmWindow.objLatest.tupPlayers)
            strWho = f" {text.count(intOnline, 'player')} will be disconnected." if intOnline else ""
            if not Ask.sure(
                self.frmWindow,
                "Restart the server?",
                f"This fix closes the server and starts it again.{strWho}",
                "Fix and restart",
            ):
                return

        def done(blnNow: bool) -> None:
            """Says how it went and checks again."""
            self.frmWindow.say("Fixed." if blnNow else "Ready. It is put in place at the next restart.", "good")
            # The switches on this page may be what changed.
            self.frmWindow.reload() if any(objItem.dicStart for objItem in lstItems) else self._look()

        self.objBridge.run(lambda: self.objEngine.fix_settings(lstItems), done)

    # Speed

    def _show_speed(self) -> None:
        """Shows the speed that is chosen, without setting anything off."""
        objEngine = self.objEngine.objTuning
        if objEngine is None:
            return
        objWanted = objEngine.wanted()
        for wgtItem in (self.cboRate, self.chkData):
            wgtItem.blockSignals(True)
        lstRates = sorted({*tuning.RATES, objWanted.intTickRate, 0} - ({tuning.NORMAL} - {objWanted.intTickRate}))
        lstRates.sort(key=lambda intRate: intRate or tuning.NORMAL - 0.5)
        if [self.cboRate.itemData(intIndex) for intIndex in range(self.cboRate.count())] != lstRates:
            self.cboRate.clear()
            for intRate in lstRates:
                self.cboRate.addItem(words_for(intRate), intRate)
        self.cboRate.setCurrentIndex(self.cboRate.findData(objWanted.intTickRate))
        self.chkData.setChecked(objWanted.blnRaisedData)
        self.chkData.dblPlace = float(objWanted.blnRaisedData)
        for wgtItem in (self.cboRate, self.chkData):
            wgtItem.blockSignals(False)

    def _change(self, **varChanges: object) -> None:
        """Keeps another speed."""

        def done(blnNow: bool) -> None:
            """Says when it takes effect."""
            self.frmWindow.say("Saved." if blnNow else "Saved. It takes effect at the next restart.", "good")
            self._look()

        self.objBridge.run(lambda: self.objEngine.change_tuning(varChanges), done, fncEnded=self._show_speed)

    def _use(self, objPreset: presets.Preset) -> None:
        """Opens the world settings with a preset filled in. Nothing is saved yet."""
        self.frmWindow.open("world")
        self.frmWindow.page.use(objPreset)

    def _forget(self) -> None:
        """Forgets what was measured."""
        self.objEngine.objSpeeds.clear()
        self.refresh()

    def refresh(self) -> None:
        """Shows what is waiting and what was measured."""
        objNow = self.frmWindow.objLatest
        intWaiting = objNow.intSettingsWaiting if objNow.running else 0
        if intWaiting:
            self.wgtBanner.show_for(
                f"{text.count(intWaiting, 'setting')} will change at the next restart.",
                ("Restart now", lambda: self.objBridge.attempt(self.objEngine.restart_server)),
            )
        else:
            self.wgtBanner.hide()
        # The files are read again when the server starts, stops or takes its waiting changes.
        tupState = (objNow.running, intWaiting, objNow.enmState)
        if tupState != self._tupShown:
            self._tupShown = tupState
            self._look()
        lstRows = self.objEngine.objSpeeds.rows()
        tupSeen = tuple((objSpeed.intTickRate, objSpeed.intReadings) for objSpeed in lstRows)
        if tupSeen != self._tupSpeeds or not tupSeen:
            self._tupSpeeds = tupSeen
            self.tblList.fill(lstRows)
            self.btnOver.setVisible(bool(lstRows))


create = TuneUp
