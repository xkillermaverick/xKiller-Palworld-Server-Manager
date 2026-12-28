"""The cards that can stand on the dashboard. Each one shows one thing and brings itself up to date."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication, QResizeEvent
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ..core import addresses, text
from ..core.engine import Link
from ..core.events import Event, Kind, Level
from ..core.language import Name, shown
from .faces import Face
from .timeline import HALF, Timeline
from .widgets import GAP, Card, Chart, Icon, button, clear, label, row, set_role

if TYPE_CHECKING:
    from .window import Window

# What is worth a mark on the timeline. Joins and leaves would hide the rest.
MARKED = {
    Kind.STARTED,
    Kind.STOPPED,
    Kind.CRASHED,
    Kind.CRASH_REASON,
    Kind.WATCH,
    Kind.PLAYER_RULE,
    Kind.GAVE_UP,
    Kind.UPDATED,
    Kind.BACKUP_DONE,
    Kind.BACKUP_FAILED,
    Kind.RESTORED,
    Kind.SAVE_STALLED,
    Kind.TASK_FAILED,
}
SHADE = {Level.WARNING: "warn", Level.ERROR: "bad"}
# How many players and events there is room for.
MOST = 6


class Numbers(QWidget):
    """How many play, how fast the server is and what it needs, each with its curve."""

    def __init__(self, frmWindow: Window) -> None:
        """Makes the four curves, or two for a server on another computer, whose memory cannot be seen from here."""
        super().__init__()
        self._frmWindow = frmWindow
        self.lstCharts = [Chart("Players", "blue", "users"), Chart("Server speed", "green", "zap")]
        if not frmWindow.objEngine.distant:
            self.lstCharts += [Chart("Memory", "purple", "memory-stick"), Chart("Processor", "orange", "cpu")]
        self._layGrid = QGridLayout(self)
        self._layGrid.setContentsMargins(0, 0, 0, 0)
        self._layGrid.setSpacing(GAP)
        self._intAcross = 0
        self._arrange(4)

    def resizeEvent(self, evtQt: QResizeEvent) -> None:
        """Four beside each other, or two on a narrow window."""
        super().resizeEvent(evtQt)
        self._arrange(4 if evtQt.size().width() >= 700 else 2)

    def _arrange(self, intAcross: int) -> None:
        """Puts the curves in their places."""
        if intAcross == self._intAcross:
            return
        self._intAcross = intAcross
        for intIndex, wgtChart in enumerate(self.lstCharts):
            self._layGrid.addWidget(wgtChart, intIndex // intAcross, intIndex % intAcross)
        for intColumn in range(4):
            self._layGrid.setColumnStretch(intColumn, 1 if intColumn < min(intAcross, len(self.lstCharts)) else 0)

    def refresh(self) -> None:
        """Gives every curve the newest readings."""
        objNow, objEngine = self._frmWindow.objLatest, self._frmWindow.objEngine
        objLive, lstSamples = objNow.objMetrics, objEngine.objMetrics.samples()
        self.lstCharts[0].show_values(
            [(objSample.dblAt, objSample.intPlayers) for objSample in lstSamples],
            f"{objLive.intPlayers} of {objLive.intMaxPlayers}" if objLive else "None",
            objLive.intMaxPlayers if objLive else 32,
            lambda dblReading: text.count(round(dblReading), "player"),
        )
        self.lstCharts[1].show_values(
            [(objSample.dblAt, objSample.intFps) for objSample in lstSamples],
            f"{objLive.intFps} fps" if objLive else "None",
            60,
            lambda dblReading: f"{dblReading:.0f} fps",
        )
        if objEngine.distant:
            return
        self.lstCharts[2].show_values(
            [(objSample.dblAt, objSample.intMemory) for objSample in lstSamples],
            text.size(objNow.intMemory) if objNow.intMemory else "None",
            max((objSample.intMemory for objSample in lstSamples), default=1024**3) * 1.2,
            text.size,
        )
        self.lstCharts[3].show_values(
            [(objSample.dblAt, objSample.dblCpu) for objSample in lstSamples],
            f"{objNow.dblCpu:.0f}%" if objNow.running else "None",
            max([100.0, *(objSample.dblCpu for objSample in lstSamples)]),
            lambda dblReading: f"{dblReading:.0f}%",
        )


class Fact(QWidget):
    """A small picture, what it is about, and when."""

    def __init__(self, strIcon: str, strName: str) -> None:
        """Starts without a time."""
        super().__init__()
        layRow = QHBoxLayout(self)
        layRow.setContentsMargins(0, 0, 0, 0)
        layRow.setSpacing(10)
        layRow.addWidget(Icon(strIcon, "ink", 20))
        layWords = QVBoxLayout()
        layWords.setSpacing(0)
        layWords.addWidget(label(strName, "soft"))
        self.lblWhen = label("", "name")
        layWords.addWidget(self.lblWhen)
        layRow.addLayout(layWords, 1)

    def tell(self, strWords: str) -> None:
        """Shows something else than a time."""
        self.lblWhen.setText(shown(strWords))

    def show_time(self, dblAt: float | None, blnOn: bool, blnRuns: bool = False) -> None:
        """Shows when it happens, or why it does not."""
        strWaits = "When somebody plays" if blnRuns else "When the server runs"
        self.tell(text.when(dblAt) if dblAt else strWaits if blnOn else "Off")


class Plans(Card):
    """The next restart and the next backup, and the day on one line."""

    def __init__(self, frmWindow: Window, *, blnChange: bool = True) -> None:
        """Builds the card. On the page where all of it is set there is nothing to change elsewhere."""
        btnChange = button("Change", lambda: frmWindow.open("automation"), "link") if blnChange else None
        super().__init__("Upcoming", wgtSide=btnChange)
        self._frmWindow = frmWindow
        self.wgtRestart, self.wgtBackup = Fact("refresh-cw", "Next restart"), Fact("archive", "Next backup")
        layFacts = row(self.wgtRestart, self.wgtBackup, intSpacing=GAP)
        layFacts.setContentsMargins(0, 2, 0, 2)
        layFacts.setStretch(0, 1)
        layFacts.setStretch(1, 1)
        self.layOuter.addLayout(layFacts)
        self.wgtTimeline = Timeline()
        self.add(self.wgtTimeline)

    def refresh(self) -> None:
        """Shows the newest plans."""
        objNow, objEngine = self._frmWindow.objLatest, self._frmWindow.objEngine
        dicFeatures = objEngine.settings.dicFeatures
        self.wgtRestart.show_time(objNow.dblRestartAt, bool(dicFeatures.get("scheduled_restart")))
        lstTimed = [(dblAt, strWords) for dblAt, _strDo, strWords in objNow.tupPlans if dblAt != objNow.dblRestartAt]
        self.wgtBackup.show_time(objNow.dblBackupAt, bool(dicFeatures.get("backups")), objNow.running)
        lstPast = [
            objEvent for objEvent in objEngine.objHistory.recent(dblSince=time.time() - HALF) if objEvent.strKind in MARKED
        ]
        lstPlans = [
            (dblAt, strWords)
            for dblAt, strWords in ((objNow.dblRestartAt, "Restart"), (objNow.dblBackupAt, "Backup"))
            if dblAt
        ] + lstTimed
        self.wgtTimeline.show_plan(lstPast, sorted(lstPlans))


class Here(Card):
    """Who is playing. The Players page has the rest."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the card."""
        super().__init__("Playing now", wgtSide=button("Players", lambda: frmWindow.open("players"), "link"))
        self._frmWindow = frmWindow
        self._varDrawn: Any = None
        self.layLines = QVBoxLayout()
        self.layLines.setSpacing(8)
        self.layLines.setContentsMargins(0, 4, 0, 0)
        self.layOuter.addLayout(self.layLines)
        self.layOuter.addStretch(1)

    def refresh(self) -> None:
        """Draws the names again, but only when somebody came, left or grew."""
        objNow = self._frmWindow.objLatest
        tupPlayers = objNow.tupPlayers or ()
        varHere = objNow.running, [(objItem.strUserId, objItem.strName, objItem.intLevel) for objItem in tupPlayers]
        if varHere == self._varDrawn:
            return
        self._varDrawn = varHere
        clear(self.layLines)
        if not tupPlayers:
            strWords = "Nobody is playing right now." if objNow.running else "Players show up here while the server runs."
            self.layLines.addWidget(label(strWords, "soft"))
        for objPlayer in tupPlayers[:MOST]:
            layLine = row(
                Face(objPlayer.strName, objPlayer.strUserId),
                label(Name(objPlayer.strName), "name"),
                label(f"Level {objPlayer.intLevel}", "soft", blnWrap=False),
                intSpacing=10,
            )
            layLine.setStretch(1, 1)
            self.layLines.addLayout(layLine)
        if len(tupPlayers) > MOST:
            self.layLines.addWidget(label(f"And {len(tupPlayers) - MOST} more.", "soft"))


class Recent(Card):
    """The last things that happened."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the card."""
        btnMore = button("Console", lambda: frmWindow.open("console"), "link")
        super().__init__("Recent events", wgtSide=None if frmWindow.objEngine.distant else btnMore)
        self._objHistory = frmWindow.objEngine.objHistory
        self._lstDrawn: list[Event] | None = None
        self.layLines = QVBoxLayout()
        self.layLines.setSpacing(9)
        self.layLines.setContentsMargins(0, 4, 0, 0)
        self.layOuter.addLayout(self.layLines)
        self.layOuter.addStretch(1)

    def refresh(self) -> None:
        """Draws the events again, but only when there is a new one."""
        lstRecent = list(reversed(self._objHistory.recent(MOST)))
        if lstRecent == self._lstDrawn:
            return
        self._lstDrawn = lstRecent
        clear(self.layLines)
        if not lstRecent:
            self.layLines.addWidget(label("Nothing has happened yet.", "soft"))
        for objEvent in lstRecent:
            lblWords = label(f"{objEvent.strTitle}. {objEvent.strDetail}" if objEvent.strDetail else objEvent.strTitle)
            set_role(lblWords, SHADE.get(objEvent.strLevel, ""))
            lblAt = label(text.when(objEvent.dblAt), "soft", blnWrap=False)
            layLine = row(lblWords, lblAt, intSpacing=12)
            layLine.setStretch(0, 1)
            layLine.setAlignment(lblAt, Qt.AlignmentFlag.AlignTop)
            self.layLines.addLayout(layLine)


class Speak(Card):
    """Says something to everyone in the game."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the card."""
        super().__init__("Message")
        self._frmWindow = frmWindow
        self.txtWords = QLineEdit()
        self.txtWords.setPlaceholderText(shown("Message all players"))
        self.txtWords.setMaxLength(200)
        self.txtWords.setAccessibleName(shown("Message to players"))
        self.txtWords.returnPressed.connect(self._say)
        self.btnSend = button("Send", self._say)
        self.add_row(self.txtWords, self.btnSend)
        self.layOuter.addStretch(1)

    def refresh(self) -> None:
        """Only a server that answers can pass a message on."""
        blnReady = self._frmWindow.objLatest.enmLink is Link.READY
        self.txtWords.setEnabled(blnReady)
        self.btnSend.setEnabled(blnReady)

    def _say(self) -> None:
        """Sends what was typed."""
        strWords, objEngine = " ".join(self.txtWords.text().split()), self._frmWindow.objEngine
        if strWords:
            self._frmWindow.objBridge.run(
                lambda: objEngine.say(strWords), lambda _: self.txtWords.clear(), strSaid="Message sent."
            )


class Address(Card):
    """What people in the same home type into the game to join."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the card."""
        super().__init__("Address", wgtSide=button("Let friends in", lambda: frmWindow.open("server"), "link"))
        self._frmWindow = frmWindow
        self.lblAddress = label("", "name")
        self.lblAddress.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layWords = QVBoxLayout()
        layWords.setSpacing(0)
        layWords.addWidget(self.lblAddress)
        layWords.addWidget(label("For your home network.", "soft"))
        layLine = QHBoxLayout()
        layLine.setContentsMargins(0, 2, 0, 2)
        layLine.addLayout(layWords, 1)
        layLine.addWidget(button("Copy", self._copy))
        self.layOuter.addLayout(layLine)
        self.layOuter.addStretch(1)

    def refresh(self) -> None:
        """The address can change when the computer joins another network."""
        intPort = self._frmWindow.objEngine.settings.objServer.objLaunch.intPort
        self.lblAddress.setText(f"{addresses.home_lately() or '127.0.0.1'}:{intPort}")

    def _copy(self) -> None:
        """Copies the address."""
        QGuiApplication.clipboard().setText(self.lblAddress.text())
        self._frmWindow.say(f"Copied {self.lblAddress.text()}.")
