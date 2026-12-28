"""The top of the window: how the server is doing, and what can be done with it."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

from PySide6.QtCore import Property as QtProperty
from PySide6.QtCore import QEasingCurve, QEvent, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QMenu,
    QProgressBar,
    QPushButton,
    QWidget,
)

from .. import APP_NAME
from ..core import text
from ..core.engine import Link, Snapshot, State
from ..core.language import shown
from . import logo, sky, theme
from .news import Bell
from .widgets import Ask, button, label, paint_card, row

if TYPE_CHECKING:
    from .window import Window

WORDS = {
    State.NO_SERVER: ("No server yet", "faint"),
    State.STOPPED: ("Stopped", "faint"),
    State.STARTING: ("Starting", "warn"),
    State.RUNNING: ("Running", "good"),
    State.STOPPING: ("Stopping", "warn"),
    State.INSTALLING: ("Installing", "warn"),
    State.AWAY: ("Not answering", "bad"),
}
WARNINGS = (
    (0, "Now"),
    (60, "After a 1 minute warning"),
    (300, "After a 5 minute warning"),
    (900, "After a 15 minute warning"),
)


class Crest(QWidget):
    """The clan crest and the app's name."""

    def __init__(self) -> None:
        """Leaves room for the clan's mark."""
        super().__init__()
        self.setFixedHeight(62)
        self.setAccessibleName(APP_NAME)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the mark and the name of the app."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pntCanvas.drawPixmap(6, 10, logo.picture(40, self.devicePixelRatioF()))
        pntCanvas.setPen(theme.color("text"))
        pntCanvas.setFont(theme.display_font(17))
        pntCanvas.drawText(QRectF(56, 11, self.width() - 58, 21), Qt.AlignmentFlag.AlignVCenter, "xKiller Clan")
        pntCanvas.setPen(theme.color("soft"))
        pntCanvas.setFont(theme.body_font(12))
        pntCanvas.drawText(QRectF(56, 31, self.width() - 58, 18), Qt.AlignmentFlag.AlignVCenter, shown("Palworld servers"))


class Side(QWidget):
    """The sidebar. It floats on the window, as on the Mac."""

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the card behind the list of pages."""
        paint_card(self, 16, "side")


class TopBar(QWidget):
    """The server's name, how it is doing and the only power buttons.

    It is tall on the dashboard and shrinks to a strip on the other pages, so there is never a second set.
    """

    SMALL, TALL = 68, 232

    def __init__(self, frmWindow: Window) -> None:
        """Prepares the picture at the top, with the name, the state and the buttons."""
        super().__init__()
        self.frmWindow = frmWindow
        objEngine = frmWindow.objEngine
        self._strName, self._strWords, self._strRole, self._strMood = "", "", "faint", "asleep"
        self._strFacts, self._intPlayers = "", 0
        self._dblOpen = 1.0
        self._objMove = QPropertyAnimation(self, b"dblOpenness", self)
        self._objMove.setDuration(260)
        self._objMove.setEasingCurve(QEasingCurve.Type.InOutCubic)

        self.btnStart = button("Start server", frmWindow.start_server, "sun")
        self.btnRestart = self._menu("Restart", objEngine.restart_server)
        self.btnStop = self._menu("Stop", objEngine.stop_server)
        self.btnStop.menu().addSeparator()
        self.btnStop.menu().addAction(shown("Force stop"), self._end)
        self.wgtPower = QWidget(self)
        self.wgtPower.setLayout(row(self.btnStart, self.btnRestart, self.btnStop, intSpacing=8))
        self.wgtPower.layout().setContentsMargins(0, 0, 0, 0)

        self.btnBell = Bell(self, frmWindow)

        self.wgtJob = QWidget(self)
        self.lblJobText = label("", blnWrap=False)
        self.lblJobText.setStyleSheet("color: #FFFFFF; font-weight: 500;")
        self.barBar = QProgressBar()
        self.barBar.setObjectName("sky")
        self.barBar.setTextVisible(False)
        self.barBar.setFixedWidth(200)
        self.btnCancel = button("Cancel", objEngine.cancel, "sky")
        layAcross = row(self.lblJobText, self.barBar, self.btnCancel, intSpacing=14)
        layAcross.setStretch(0, 1)
        layAcross.setContentsMargins(0, 0, 0, 0)
        self.wgtJob.setLayout(layAcross)
        self.wgtJob.hide()
        self._fit()

    def _menu(self, strName: str, fncAction) -> QPushButton:
        """Makes a button that asks how long to warn first."""
        btnItem = button(strName, strKind="sky")
        mnuChoices = QMenu(btnItem)
        for intSeconds, strWords in WARNINGS:
            mnuChoices.addAction(
                shown(strWords),
                lambda intSeconds=intSeconds: self.frmWindow.objBridge.attempt(lambda: fncAction(intSeconds)),
            )
        btnItem.setMenu(mnuChoices)
        return btnItem

    def _end(self) -> None:
        """Ends the server without saving, after a clear warning."""
        if Ask.sure(
            self.frmWindow,
            "End the server without saving?",
            "Everything since the last save is lost. Use this only when Stop does not work.",
            "Force stop",
            blnDanger=True,
        ):
            self.frmWindow.objBridge.attempt(self.frmWindow.objEngine.stop_without_saving)

    # Size

    def spread(self, blnTall: bool) -> None:
        """Makes the picture tall on the first page and small on the others."""
        dblEnd = 1.0 if blnTall else 0.0
        self._objMove.stop()
        if not self.isVisible() or theme.calm():
            self.dblOpenness = dblEnd
        elif self._dblOpen != dblEnd:
            self._objMove.setEndValue(dblEnd)
            self._objMove.start()

    def _get_open(self) -> float:
        """How far the picture is open, from 0 to 1."""
        return self._dblOpen

    def _set_open(self, dblValue: float) -> None:
        """Opens the picture further. The animation calls this."""
        self._dblOpen = dblValue
        self._fit()
        self.update()

    dblOpenness = QtProperty(float, _get_open, _set_open)

    def _fit(self) -> None:
        """Works out the height and puts the buttons in their place."""
        # The button in this line is taller when the app is used with fingers.
        intLine = max(34, self.wgtJob.sizeHint().height())
        intMore = intLine + 10 if not self.wgtJob.isHidden() else 0
        intHigh = round(self.SMALL + (self.TALL - self.SMALL) * self._dblOpen) + intMore
        self.setFixedHeight(intHigh)
        sizWhole = self.wgtPower.sizeHint()
        # The bell stays in the corner. In the strip the buttons are beside it, on the dashboard under the name.
        self.btnBell.move(self.width() - Bell.SIZE - 18, (self.SMALL - Bell.SIZE) // 2)
        dblDown = (self.SMALL - sizWhole.height()) / 2 + (
            self.TALL - 24 - sizWhole.height() - (self.SMALL - sizWhole.height()) / 2
        ) * self._dblOpen
        intRight = self.width() - sizWhole.width() - 18 - Bell.SIZE - 10
        self.wgtPower.setGeometry(
            round(intRight + (26 - intRight) * self._dblOpen), round(dblDown), sizWhole.width(), sizWhole.height()
        )
        intInset = round(20 + 6 * self._dblOpen)
        self.wgtJob.setGeometry(intInset, intHigh - intMore - 2, max(0, self.width() - intInset * 2), intLine)

    def resizeEvent(self, evtQt: QResizeEvent) -> None:
        """Fits again after a change of size."""
        super().resizeEvent(evtQt)
        self._fit()

    def changeEvent(self, evtQt: QEvent) -> None:
        """Fits again after a change of look."""
        super().changeEvent(evtQt)
        if evtQt.type() == QEvent.Type.StyleChange:
            # The buttons may have a new size, which they only know once every one of them has the new style.
            QTimer.singleShot(0, self, self._fit)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the landscape and the words on it."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        shpOutline = QPainterPath()
        shpOutline.addRoundedRect(QRectF(self.rect()), 16, 16)
        pntCanvas.setClipPath(shpOutline)
        dblRatio = self.devicePixelRatioF()
        objChosen = self.frmWindow.objEngine.settings.objInterface
        tupLook = objChosen.strLandscape, objChosen.strPicture
        # The two pictures are blended while the size changes, so nothing has to be drawn again for each step.
        intExtra = self.height() - round(self.SMALL + (self.TALL - self.SMALL) * self._dblOpen)
        for blnTall, dblShare in ((False, 1.0), (True, self._dblOpen)):
            if dblShare <= 0 or (not blnTall and self._dblOpen >= 1):
                continue
            intHigh = (self.TALL if blnTall else self.SMALL) + intExtra
            pixScene = sky.picture(
                self._strMood, max(1, self.width()), intHigh, self._intPlayers if blnTall else 0, dblRatio, *tupLook
            )
            pntCanvas.setOpacity(dblShare)
            pntCanvas.drawPixmap(0, self.height() - intHigh, pixScene)
        pntCanvas.setOpacity(1.0)
        self._write(pntCanvas)

    def _write(self, pntCanvas: QPainter) -> None:
        """Paints the name, the state and the facts."""
        dblShare = self._dblOpen
        dblLeft = 20 + 6 * dblShare
        dblRoom = self.width() - dblLeft - 30 - Bell.SIZE - (0 if dblShare > 0.5 else self.wgtPower.width() + 16)
        fntText = theme.display_font(18 + 18 * dblShare)
        pntCanvas.setFont(fntText)
        pntCanvas.setPen(QColor("#FFFFFF"))
        strName = QFontMetrics(fntText).elidedText(self._strName, Qt.TextElideMode.ElideRight, int(dblRoom))
        pntCanvas.drawText(
            QRectF(dblLeft, 11 + 45 * dblShare, dblRoom, 24 + 22 * dblShare), Qt.AlignmentFlag.AlignVCenter, strName
        )
        fntText = theme.body_font(13 + 2 * dblShare, theme.QFont.Weight.Medium)
        pntCanvas.setFont(fntText)
        recLine = QRectF(dblLeft, 35 - 9 * dblShare, dblRoom, 20 + 4 * dblShare)
        pntCanvas.setPen(QPen(QColor(255, 255, 255, 210), 1.5))
        pntCanvas.setBrush(QColor({"good": "#30D158", "warn": "#FFB340", "bad": "#FF6961"}.get(self._strRole, "#8E8E93")))
        pntCanvas.drawEllipse(QRectF(dblLeft + 1, recLine.center().y() - 4.5, 9, 9))
        pntCanvas.setPen(QColor("#FFFFFF"))
        strWords = QFontMetrics(fntText).elidedText(shown(self._strWords), Qt.TextElideMode.ElideRight, int(dblRoom - 18))
        pntCanvas.drawText(recLine.adjusted(18, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, strWords)
        if dblShare > 0.3 and self._strFacts:
            pntCanvas.setOpacity((dblShare - 0.3) / 0.7)
            strFacts = QFontMetrics(fntText).elidedText(self._strFacts, Qt.TextElideMode.ElideRight, int(dblRoom))
            pntCanvas.drawText(QRectF(dblLeft, 106, dblRoom, 26), Qt.AlignmentFlag.AlignVCenter, strFacts)

    # Readings

    def show_snapshot(self, objNow: Snapshot, strName: str) -> None:
        """Shows what the server is doing now."""
        strWords, strRole = WORDS[objNow.enmState]
        if objNow.blnAsleep:
            strWords = "Asleep until someone joins"
        elif objNow.enmState is State.STOPPED and self.frmWindow.objEngine.settings.objServer.strHeld:
            strWords, strRole = "Paused", "warn"
        elif objNow.enmState is State.AWAY and objNow.enmLink is Link.REFUSED:
            strWords = "It refused the admin password"
        elif objNow.enmState is State.RUNNING and objNow.dblStartedAt:
            strWords = f"Running for {text.duration(time.time() - objNow.dblStartedAt)}"
            if objNow.enmLink is Link.WAITING:
                strWords, strRole = "Running, but not answering", "warn"
            elif objNow.enmLink is Link.REFUSED:
                strWords, strRole = "Running, but it refused the admin password", "warn"
        objLive = objNow.objMetrics
        lstFacts = []
        if objLive is not None:
            lstFacts = [
                f"{objLive.intPlayers} of {text.count(objLive.intMaxPlayers, 'player')}",
                f"day {objLive.intDays:,}",
            ]
        if objNow.objInfo is not None and objNow.objInfo.strVersion:
            lstFacts.append(f"Palworld {objNow.objInfo.strVersion.removeprefix('v')}")
        tupView = (
            strName,
            strWords,
            strRole,
            sky.mood(objNow.enmState, objNow.blnAsleep),
            shown(", ".join(lstFacts)),
            objLive.intPlayers if objLive else 0,
        )
        if tupView != (self._strName, self._strWords, self._strRole, self._strMood, self._strFacts, self._intPlayers):
            self._strName, self._strWords, self._strRole, self._strMood, self._strFacts, self._intPlayers = tupView
            self.setAccessibleName(f"{strName}. {shown(strWords)}. {self._strFacts}")
            self.update()

        blnIdle, blnUp = objNow.objTask is None or objNow.objTask.strName.startswith("Backing up"), objNow.running
        self.btnStart.setVisible(not blnUp and objNow.enmState in (State.STOPPED, State.STARTING))
        self.btnStart.setEnabled(blnIdle)
        self.btnRestart.setVisible(blnUp and self.frmWindow.objEngine.can_start)
        self.btnStop.setVisible(blnUp)
        self.btnRestart.setEnabled(blnIdle)
        # Ending a stuck server has to stay possible while a job waits for it.
        self.btnStop.setEnabled(blnIdle)
        self.wgtJob.setVisible(objNow.objTask is not None)
        if objNow.objTask is not None:
            self.lblJobText.setText(shown(objNow.objTask.strDetail or objNow.objTask.strName))
            self.barBar.setRange(0, 0 if objNow.objTask.dblPercent is None else 100)
            if objNow.objTask.dblPercent is not None:
                self.barBar.setValue(round(objNow.objTask.dblPercent))
            self.btnCancel.setVisible(objNow.objTask.blnCanCancel)
        self._fit()
