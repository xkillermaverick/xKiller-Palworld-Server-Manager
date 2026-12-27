"""How the server is doing, what happened and what is planned."""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPaintEvent, QPen, QResizeEvent
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ...core import addresses, text
from ...core.engine import Link, State
from ...core.events import Event, Kind, Level
from ...core.language import shown
from ...core.rest import Player
from .. import theme
from ..widgets import Banner, Card, Chart, Page, button, clear, label, row, set_role

if TYPE_CHECKING:
    from ..window import Window

HALF = 12 * 3600
SHOWN = {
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
DOT = {Level.GOOD: "green", Level.WARNING: "orange", Level.ERROR: "red"}
FACES = ("blue", "purple", "pink", "orange", "teal", "indigo", "green", "red")


class Timeline(QWidget):
    """The last twelve hours and the next twelve, with now in the middle."""

    def __init__(self) -> None:
        """Prepares an empty timeline."""
        super().__init__()
        self.setFixedHeight(84)
        self.setMouseTracking(True)
        self.setAccessibleName(shown("Timeline of the last and next twelve hours"))
        self._lstPast: list[Event] = []
        self._lstPlans: list[tuple[float, str]] = []
        self._dblMouse: float | None = None

    def show_plan(self, lstPast: list[Event], lstPlans: list[tuple[float, str]]) -> None:
        """Shows what happened and what is planned."""
        self._lstPast, self._lstPlans = lstPast, lstPlans
        self.setAccessibleDescription(
            shown(" ".join(self.words(dblAt, strWords) for dblAt, strWords in lstPlans) or "Nothing is planned")
        )
        self.update()

    @staticmethod
    def words(dblAt: float, strWords: str) -> str:
        """A plan as a sentence. The whole sentence stands here, because other languages put it together in another way."""
        strWhen = text.when(dblAt, blnInside=True)
        return f"Restart {strWhen}." if strWords == "Restart" else f"Backup {strWhen}."

    def mouseMoveEvent(self, evtQt) -> None:
        """Shows the words for the mark under the mouse."""
        self._dblMouse = evtQt.position().x()
        self.update()

    def leaveEvent(self, _evtQt) -> None:
        """The mouse left the timeline."""
        self._dblMouse = None
        self.update()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the last and next twelve hours with a mark for everything."""
        dblNow = time.time()
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        intWidth, dblMiddle = self.width(), 48.0
        recTrack = QRectF(0, dblMiddle - 12, intWidth, 24)

        def place(dblAt: float) -> float:
            """Where a moment is on the line."""
            return (dblAt - dblNow + HALF) / (2 * HALF) * intWidth

        shpOutline = QPainterPath()
        shpOutline.addRoundedRect(recTrack, 12, 12)
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        pntCanvas.fillPath(shpOutline, theme.color("field"))
        pntCanvas.save()
        pntCanvas.setClipPath(shpOutline)
        brsPast = QLinearGradient(0, 0, intWidth / 2, 0)
        brsPast.setColorAt(0, theme.color("blue", 50))
        brsPast.setColorAt(1, theme.color("blue", 130))
        pntCanvas.fillRect(QRectF(0, recTrack.top(), intWidth / 2, 24), brsPast)
        pntCanvas.restore()
        pntCanvas.setFont(theme.body_font(12, theme.QFont.Weight.Medium))
        dtmHour = datetime.fromtimestamp(dblNow - HALF).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
        while (dblAt := dtmHour.timestamp()) < dblNow + HALF:
            if dtmHour.hour % 3 == 0:
                dblSpot = place(dblAt)
                pntCanvas.setPen(QPen(theme.color("text", 36), 1))
                pntCanvas.drawLine(QPointF(dblSpot, recTrack.top() + 6), QPointF(dblSpot, recTrack.bottom() - 6))
                if 24 < dblSpot < intWidth - 24:
                    pntCanvas.setPen(theme.color("soft"))
                    strWords = dtmHour.strftime("%I %p").lstrip("0")
                    pntCanvas.drawText(
                        QRectF(dblSpot - 30, dblMiddle + 17, 60, 18), Qt.AlignmentFlag.AlignHCenter, shown(strWords)
                    )
            dtmHour += timedelta(hours=1)

        lstMarks: list[tuple[float, str]] = []
        clrCard = theme.color("panel")
        for objEvent in self._lstPast:
            dblSpot = place(objEvent.dblAt)
            lstMarks.append((dblSpot, f"{objEvent.strTitle}, {text.clock(datetime.fromtimestamp(objEvent.dblAt))}"))
            pntCanvas.setPen(QPen(clrCard, 2))
            pntCanvas.setBrush(theme.color(DOT.get(objEvent.strLevel, "blue")))
            pntCanvas.drawEllipse(QPointF(dblSpot, dblMiddle), 6, 6)
        for dblAt, strWords in self._lstPlans:
            dblSpot = place(dblAt)
            if dblSpot > intWidth:
                continue
            lstMarks.append((dblSpot, self.words(dblAt, strWords)))
            # A ring is something that has not happened yet.
            pntCanvas.setPen(QPen(theme.color("ink"), 2.5))
            pntCanvas.setBrush(clrCard)
            pntCanvas.drawEllipse(QPointF(dblSpot, dblMiddle), 6, 6)

        pntCanvas.setPen(QPen(theme.color("text"), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        pntCanvas.drawLine(QPointF(intWidth / 2, dblMiddle - 17), QPointF(intWidth / 2, dblMiddle + 17))
        strWords, dblSpot = "Now", intWidth / 2
        if self._dblMouse is not None and lstMarks:
            dblMouse = self._dblMouse
            dblSpot, strWords = min(lstMarks, key=lambda tupMark: abs(tupMark[0] - dblMouse))
        strWords = shown(strWords)
        pntCanvas.setFont(theme.body_font(13, theme.QFont.Weight.DemiBold))
        intRoom = pntCanvas.fontMetrics().horizontalAdvance(strWords) + 6
        dblLeft = min(max(0.0, dblSpot - intRoom / 2), intWidth - intRoom)
        pntCanvas.drawText(QRectF(dblLeft, 4, intRoom, 22), Qt.AlignmentFlag.AlignCenter, strWords)


class Face(QWidget):
    """A round badge with the first letters of a player's name, always in the same color for the same player."""

    def __init__(self, objPlayer: Player) -> None:
        """Takes the first letters and a color that is always the same for this player."""
        super().__init__()
        lstParts = objPlayer.strName.split()
        self._strLetters = (lstParts[0][:1] + lstParts[1][:1] if len(lstParts) > 1 else objPlayer.strName[:2]).upper()
        self._strShade = FACES[sum(objPlayer.strUserId.encode()) % len(FACES)]
        self.setFixedSize(32, 32)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the letters in a round shape."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        # The darker of the two system colors, so the white letters are easy to read.
        clrBase = theme.QColor(theme.SYSTEM[self._strShade][0]).darker(135)
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        pntCanvas.setBrush(clrBase)
        pntCanvas.drawEllipse(QRectF(0, 0, 32, 32))
        pntCanvas.setPen(theme.QColor("#FFFFFF"))
        pntCanvas.setFont(theme.body_font(12, theme.QFont.Weight.Bold))
        pntCanvas.drawText(QRectF(0, 0, 32, 32), Qt.AlignmentFlag.AlignCenter, self._strLetters)


class Dashboard(Page):
    """The first page: how the server is doing and what happens next."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("")
        self.frmWindow = frmWindow
        self.objEngine = frmWindow.objEngine
        self.layBody.setSpacing(12)
        self.wgtBanner = Banner()
        self.add(self.wgtBanner)

        # Another computer's memory and processor cannot be seen from here.
        self.lstCharts = [Chart("Players", "blue", "users", blnWhole=True), Chart("Server speed", "green", "zap")]
        if not self.objEngine.distant:
            self.lstCharts += [Chart("Memory", "purple", "memory-stick"), Chart("Processor", "orange", "cpu")]
        self.layGrid = QGridLayout()
        self.layGrid.setSpacing(12)
        self._intAcross = 0
        self.layBody.addLayout(self.layGrid)

        self.lblNext = label("", "soft")
        pnlPlan = Card("Today")
        self.wgtTimeline = Timeline()
        pnlPlan.add(self.wgtTimeline)
        pnlPlan.add(self.lblNext)
        self.add(pnlPlan)
        pnlPlan.setVisible(not self.objEngine.distant)

        self.layPair = QHBoxLayout()
        self.layPair.setSpacing(12)
        pnlHere = Card(
            "Playing now", wgtSide=button("Copy address", self._copy, "link") if not self.objEngine.distant else None
        )
        self.layPlayers = QVBoxLayout()
        self.layPlayers.setSpacing(8)
        self.layPlayers.setContentsMargins(0, 4, 0, 8)
        pnlHere.layOuter.addLayout(self.layPlayers)
        pnlHere.layOuter.addStretch(1)
        self.txtWords = QLineEdit()
        self.txtWords.setPlaceholderText(shown("Message everyone in the game"))
        self.txtWords.setMaxLength(200)
        self.txtWords.setAccessibleName(shown("Message to players"))
        self.txtWords.returnPressed.connect(self._say)
        self.btnSend = button("Send", self._say)
        self.btnSave = button("Save world", self._save)
        pnlHere.add_row(self.txtWords, self.btnSend, self.btnSave)
        pnlRecent = Card(
            "Recent events",
            wgtSide=None if frmWindow.objEngine.distant else button("Console", lambda: frmWindow.open("console"), "link"),
        )
        self.layEvents = QVBoxLayout()
        self.layEvents.setSpacing(9)
        self.layEvents.setContentsMargins(0, 4, 0, 0)
        pnlRecent.layOuter.addLayout(self.layEvents)
        pnlRecent.layOuter.addStretch(1)
        self.layPair.addWidget(pnlHere, 1)
        self.layPair.addWidget(pnlRecent, 1)
        self.layBody.addLayout(self.layPair)
        self.finish()
        self._lstDrawn: list[Event] | None = None
        self._lstHere: list[tuple[str, str, int]] | None = None
        self._arrange(4)

    def resizeEvent(self, evtQt: QResizeEvent) -> None:
        """Uses four columns, or two in a narrow window."""
        super().resizeEvent(evtQt)
        self._arrange(4 if evtQt.size().width() >= 740 else 2)

    def _arrange(self, intAcross: int) -> None:
        """Four small cards beside each other, or two on a narrow window."""
        if intAcross == self._intAcross:
            return
        self._intAcross = intAcross
        for intIndex, wgtChart in enumerate(self.lstCharts):
            self.layGrid.addWidget(wgtChart, intIndex // intAcross, intIndex % intAcross)
        for intColumn in range(4):
            self.layGrid.setColumnStretch(intColumn, 1 if intColumn < min(intAcross, len(self.lstCharts)) else 0)
        objWay = QHBoxLayout.Direction.LeftToRight if intAcross == 4 else QHBoxLayout.Direction.TopToBottom
        self.layPair.setDirection(objWay)

    def _copy(self) -> None:
        """Copies the address for people in the same home."""
        strAddress = addresses.home() or "127.0.0.1"
        strWords = f"{strAddress}:{self.objEngine.settings.objServer.objLaunch.intPort}"
        QGuiApplication.clipboard().setText(strWords)
        self.frmWindow.say(
            f"Copied {strWords}. It works for people in your home. Friends elsewhere need the internet address under Server setup."
        )

    def _say(self) -> None:
        """Sends the typed message to everyone in the game."""
        strWords = " ".join(self.txtWords.text().split())
        if strWords:
            self.frmWindow.objBridge.run(
                lambda: self.objEngine.say(strWords), lambda _: self.txtWords.clear(), strSaid="Message sent."
            )

    def _save(self) -> None:
        """Saves the world."""
        self.frmWindow.objBridge.run(self.objEngine.save_world, strSaid="World saved.")

    def refresh(self) -> None:
        """Shows the newest numbers, players and plans."""
        if self.frmWindow.needs_setup:
            self.frmWindow.open("dashboard")
            return
        objEngine, objNow = self.objEngine, self.frmWindow.objLatest
        self._show_banner()
        objLive = objNow.objMetrics
        strGap = "None"
        blnReady = objNow.enmLink is Link.READY
        for wgtItem in (self.txtWords, self.btnSend, self.btnSave):
            wgtItem.setEnabled(blnReady)

        dblMoment = time.time()
        lstPlans = [
            (dblAt, strWords)
            for dblAt, strWords in ((objNow.dblRestartAt, "Restart"), (objNow.dblBackupAt, "Backup"))
            if dblAt
        ]
        self.wgtTimeline.show_plan(
            [objItem for objItem in objEngine.objHistory.recent(dblSince=dblMoment - HALF) if objItem.strKind in SHOWN],
            lstPlans,
        )
        self.lblNext.setText(
            shown(
                " ".join(self.wgtTimeline.words(dblAt, strWords) for dblAt, strWords in sorted(lstPlans)) or self._no_plans()
            )
        )

        lstSamples = objEngine.objMetrics.samples()
        intMost = objLive.intMaxPlayers if objLive else 32
        self.lstCharts[0].show_values(
            [(objSample.dblAt, objSample.intPlayers) for objSample in lstSamples],
            f"{objLive.intPlayers} of {objLive.intMaxPlayers}" if objLive else strGap,
            intMost,
            lambda dblReading: text.count(round(dblReading), "player"),
        )
        self.lstCharts[1].show_values(
            [(objSample.dblAt, objSample.intFps) for objSample in lstSamples],
            f"{objLive.intFps} fps" if objLive else strGap,
            60,
            lambda dblReading: f"{dblReading:.0f} fps",
        )
        if not objEngine.distant:
            dblTop = max((objItem.intMemory for objItem in lstSamples), default=1024**3) * 1.2
            dblBusiest = max([100.0, *(objItem.dblCpu for objItem in lstSamples)])
            self.lstCharts[2].show_values(
                [(objSample.dblAt, objSample.intMemory) for objSample in lstSamples],
                text.size(objNow.intMemory) if objNow.intMemory else strGap,
                dblTop,
                text.size,
            )
            self.lstCharts[3].show_values(
                [(objSample.dblAt, objSample.dblCpu) for objSample in lstSamples],
                f"{objNow.dblCpu:.0f}%" if objNow.running else strGap,
                dblBusiest,
                lambda dblReading: f"{dblReading:.0f}%",
            )
        self._show_players()
        self._show_events()

    def _no_plans(self) -> str:
        """The words for an empty timeline."""
        dicFeatures = self.objEngine.settings.dicFeatures
        if dicFeatures.get("backups") or dicFeatures.get("scheduled_restart"):
            return "Backups and restarts are planned once the server is running."
        return "No backups or restarts are planned. Turn them on under Automation."

    def _show_players(self) -> None:
        """Up to six names. The Players page has the rest."""
        tupPlayers = self.frmWindow.objLatest.tupPlayers or ()
        lstHere = [(objPlayer.strUserId, objPlayer.strName, objPlayer.intLevel) for objPlayer in tupPlayers]
        if lstHere == self._lstHere:
            return
        self._lstHere = lstHere
        clear(self.layPlayers)
        if not tupPlayers:
            blnRunning = self.frmWindow.objLatest.running
            strWords = "Nobody is playing right now." if blnRunning else "Players show up here while the server runs."
            self.layPlayers.addWidget(label(strWords, "soft"))
        for objPlayer in tupPlayers[:6]:
            layLine = row(
                Face(objPlayer),
                label(objPlayer.strName, "name"),
                label(f"Level {objPlayer.intLevel}", "soft", blnWrap=False),
                intSpacing=10,
            )
            layLine.setStretch(1, 1)
            self.layPlayers.addLayout(layLine)
        if len(tupPlayers) > 6:
            btnMore = button(f"Show all {len(tupPlayers)}", lambda: self.frmWindow.open("players"), "link")
            self.layPlayers.addLayout(row(btnMore, 1))

    def _show_events(self) -> None:
        """Shows the last events, and draws them only when there is a new one."""
        lstRecent = list(reversed(self.objEngine.objHistory.recent(7)))
        if lstRecent == self._lstDrawn:
            return
        self._lstDrawn = lstRecent
        clear(self.layEvents)
        if not lstRecent:
            self.layEvents.addWidget(label("Nothing has happened yet.", "soft"))
        for objEvent in lstRecent:
            lblWords = label(f"{objEvent.strTitle}. {objEvent.strDetail}" if objEvent.strDetail else objEvent.strTitle)
            set_role(lblWords, SHADE.get(objEvent.strLevel, ""))
            lblAt = label(text.when(objEvent.dblAt), "soft", blnWrap=False)
            layLine = row(lblWords, lblAt, intSpacing=12)
            layLine.setStretch(0, 1)
            layLine.setAlignment(lblAt, Qt.AlignmentFlag.AlignTop)
            self.layEvents.addLayout(layLine)

    def _show_banner(self) -> None:
        """Shows the one message that matters most now."""
        objEngine, frmWindow, objNow = self.objEngine, self.frmWindow, self.frmWindow.objLatest
        objUpdates, varNews = objEngine.objFeatures.get("app_updates"), objEngine.objFeatures.get("server_updates")
        if objNow.enmLink is Link.OFF and objEngine.objWorld is not None:
            self.wgtBanner.show_for(
                "The app cannot see players or save the world, because the server's connection (REST API) is off.",
                ("Turn it on", self._connect),
            )
        elif objEngine.distant and objNow.enmState is State.AWAY:
            blnRefused = objNow.enmLink is Link.REFUSED
            self.wgtBanner.show_for(
                "The server refused the admin password." if blnRefused else "The other computer is not answering.",
                ("Check the connection", lambda: frmWindow.open("server")),
            )
        elif objNow.enmLink is Link.REFUSED:
            self.wgtBanner.show_for(
                "The running server uses a different admin password from its settings file. A restart fixes this.",
                ("Restart now", lambda: frmWindow.objBridge.attempt(objEngine.restart_server)),
            )
        elif objNow.intSettingsWaiting and objNow.running:
            self.wgtBanner.show_for(
                f"{text.count(objNow.intSettingsWaiting, 'setting')} will change at the next restart.",
                ("Restart now", lambda: frmWindow.objBridge.attempt(objEngine.restart_server)),
                ("Review", lambda: frmWindow.open("world" if objEngine.objWorld.dicWaiting else "tuneup")),
            )
        elif varNews is not None and varNews.available and objNow.enmState is not State.INSTALLING:
            self.wgtBanner.show_for(
                "A newer Palworld server is out. Players with the new version cannot join until you update.",
                (
                    "Update server",
                    lambda: frmWindow.objBridge.attempt(
                        lambda: objEngine.install_server(intSeconds=60 if objNow.running else 0)
                    ),
                ),
            )
        elif objUpdates is not None and objUpdates.objRelease is not None:
            self.wgtBanner.show_for(
                f"Version {objUpdates.objRelease.strVersion} of this app is out.",
                ("See what is new", lambda: frmWindow.open("about")),
            )
        else:
            self.wgtBanner.hide()

    def _connect(self) -> None:
        """Turns on the connection the app needs to see and control the server."""
        objEngine = self.objEngine
        self.frmWindow.objBridge.run(
            lambda: objEngine.objWorld and objEngine.change_world_settings(objEngine.objWorld.connection_changes()),
            lambda objNow: self.frmWindow.say(
                "Turned on." if objNow else "It turns on at the next restart.", "good" if objNow else ""
            ),
        )


create = Dashboard
