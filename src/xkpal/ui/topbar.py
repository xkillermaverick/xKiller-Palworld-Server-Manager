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
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QMenu,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QWidget,
)

from ..core import text
from ..core.engine import Link, Snapshot, State
from ..core.language import shown
from . import theme
from .news import Bell
from .scenery import mood
from .widgets import Ask, button, corner, label, row

if TYPE_CHECKING:
    from .widgets import Page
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


class TopBar(QWidget):
    """The server's name, how it is doing and the only power buttons.

    On the dashboard it is a picture with the landscape. On the other pages it is one line: the title of the page and its
    tabs, then the server and its buttons. So there is never a second row of titles or a second set of buttons.
    """

    SMALL, TALL, NAME, LEAST = 44, 224, 190, 110

    def __init__(self, frmWindow: Window) -> None:
        """Prepares the picture at the top, with the name, the state and the buttons."""
        super().__init__()
        self.frmWindow = frmWindow
        objEngine = frmWindow.objEngine
        self._strName, self._strWords, self._strRole = "", "", "faint"
        self._strFacts, self._strShort = "", ""
        self._blnLight: bool | None = None
        self._dblOpen, self._blnTall = 1.0, True
        self.objStage = frmWindow.objStage
        self.objStage.sigFrame.connect(self._new_frame)
        self._objMove = QPropertyAnimation(self, b"dblOpenness", self)
        self._objMove.setDuration(260)
        self._objMove.setEasingCurve(QEasingCurve.Type.InOutCubic)

        # The titles of the pages. Only the one of the open page can be seen.
        self.wgtHeads = QStackedWidget(self)
        self._frmPage: Page | None = None
        self._wgtNone = QWidget()
        self.wgtHeads.addWidget(self._wgtNone)
        self.btnStart = button("Start server", frmWindow.start_server, "sun")
        self.btnRestart = self._menu("Restart", objEngine.restart_server)
        self.btnStop = self._menu("Stop", objEngine.stop_server)
        self.btnStop.menu().addSeparator()
        self.btnStop.menu().addAction(shown("Force stop"), self._end)
        self.btnSave = button("Save world", self._save, "sky")
        self.btnSave.hide()
        self.wgtPower = QWidget(self)
        self.wgtPower.setLayout(row(self.btnStart, self.btnRestart, self.btnStop, self.btnSave, intSpacing=8))
        self.wgtPower.layout().setContentsMargins(0, 0, 0, 0)

        self.btnBell = Bell(self, frmWindow)
        self._lstDressed = [
            (self.btnStart, "sun", "primary"),
            (self.btnRestart, "sky", ""),
            (self.btnStop, "sky", ""),
            (self.btnSave, "sky", ""),
        ]

        self.wgtJob = QWidget(self)
        self.lblJobText = label("", blnWrap=False)
        self.barBar = QProgressBar()
        self.barBar.setTextVisible(False)
        self.barBar.setFixedWidth(200)
        self.btnCancel = button("Cancel", objEngine.cancel)
        self._lstDressed.append((self.btnCancel, "sky", ""))
        layAcross = row(self.lblJobText, self.barBar, self.btnCancel, intSpacing=14)
        layAcross.setStretch(0, 1)
        layAcross.setContentsMargins(0, 0, 0, 0)
        self.wgtJob.setLayout(layAcross)
        self.wgtJob.hide()
        self._dress()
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

    def _save(self) -> None:
        """Saves the world."""
        self.frmWindow.objBridge.run(self.frmWindow.objEngine.save_world, strSaid="World saved.")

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

    # The title of the open page

    def hold(self, frmPage: Page) -> None:
        """Shows the title of this page, with its tabs and its buttons."""
        wgtHead = frmPage.wgtHead
        self._frmPage = frmPage
        if self.wgtHeads.indexOf(wgtHead) < 0:
            if frmPage.lend_head() is None:
                self.wgtHeads.setCurrentWidget(self._wgtNone)
                return
            self.wgtHeads.addWidget(wgtHead)
        self.wgtHeads.setCurrentWidget(wgtHead)
        self._fit()

    def drop(self, frmPage: Page) -> None:
        """Gives the title back to its page, because one of the two goes away."""
        if self.wgtHeads.indexOf(frmPage.wgtHead) >= 0:
            self.wgtHeads.removeWidget(frmPage.wgtHead)
            frmPage.take_head()
        if self._frmPage is frmPage:
            self._frmPage = None

    # Size

    def spread(self, blnTall: bool) -> None:
        """Makes the picture tall on the first page and small on the others."""
        dblEnd = 1.0 if blnTall else 0.0
        self._blnTall = blnTall
        self._offer_save()
        self.wgtHeads.setHidden(blnTall)
        self._objMove.stop()
        if not self.isVisible() or theme.calm():
            self.dblOpenness = dblEnd
        elif self._dblOpen != dblEnd:
            self._objMove.setEndValue(dblEnd)
            self._objMove.start()

    def _offer_save(self) -> None:
        """Saving is only offered on the dashboard, and only to a server that answers."""
        self.btnSave.setVisible(self._blnTall and self.frmWindow.objLatest.enmLink is Link.READY)

    def _get_open(self) -> float:
        """How far the picture is open, from 0 to 1."""
        return self._dblOpen

    def _set_open(self, dblValue: float) -> None:
        """Opens the picture further. The animation calls this."""
        self._dblOpen = dblValue
        self.objStage.dblCalm = 1 - dblValue
        self.objStage.sigFrame.emit()
        self._dress()
        self._fit()
        self.update()

    dblOpenness = QtProperty(float, _get_open, _set_open)

    @property
    def on_picture(self) -> bool:
        """Says if the words lie on the landscape here, and not on the window or on what is behind the whole window."""
        return self._dblOpen > 0.5 and not theme.objSkin.whole

    def _dress(self) -> None:
        """Gives the buttons and the words the colors for what they lie on."""
        blnPicture = self.on_picture
        self.btnBell.set_on_picture(blnPicture)
        if self._blnLight == blnPicture and self.btnStart.property("kind"):
            return
        self._blnLight = blnPicture
        self.barBar.setObjectName("sky" if blnPicture else "")
        self.lblJobText.setProperty("role", "sky" if blnPicture else "name")
        for btnItem, strPicture, strPlain in self._lstDressed:
            btnItem.setProperty("kind", strPicture if blnPicture else strPlain)
        for wgtItem in (self.barBar, self.lblJobText, *(btnItem for btnItem, _, _ in self._lstDressed)):
            wgtItem.style().unpolish(wgtItem)
            wgtItem.style().polish(wgtItem)

    @property
    def tall(self) -> int:
        """The height of the picture. A low window keeps more room for what is under it."""
        return 188 if self.frmWindow.height() < 720 else self.TALL

    def _fit(self) -> None:
        """Works out the height and puts the buttons in their place."""
        dblOpen, intTall = self._dblOpen, self.tall
        # The button in this line is taller when the app is used with fingers.
        intLine = max(34, self.wgtJob.sizeHint().height())
        intMore = intLine + 8 if not self.wgtJob.isHidden() else 0
        intHigh = round(self.SMALL + (intTall - self.SMALL) * dblOpen) + intMore
        self.setFixedHeight(intHigh)
        sizWhole = self.wgtPower.sizeHint()
        # The bell stays in the corner. In the strip the buttons are beside it, on the picture under the name.
        intEdge = round(16 * dblOpen)
        self.btnBell.move(self.width() - Bell.SIZE - intEdge, round((self.SMALL - Bell.SIZE) / 2 + 10 * dblOpen))
        dblStrip = (self.SMALL - sizWhole.height()) / 2
        dblDown = dblStrip + (intTall - 22 - sizWhole.height() - dblStrip) * dblOpen
        intRight = self.width() - sizWhole.width() - Bell.SIZE - 10
        self.wgtPower.setGeometry(
            round(intRight + (24 - intRight) * dblOpen), round(dblDown), sizWhole.width(), sizWhole.height()
        )
        intName = self._name_width()
        self.wgtHeads.setGeometry(0, 0, max(0, intRight - 14 - (intName + 14 if intName else 0)), self.SMALL)
        intInset = round(2 + 22 * dblOpen)
        self.wgtJob.setGeometry(
            intInset, intHigh - intMore + round(-6 * dblOpen), max(0, self.width() - intInset * 2), intLine
        )

    def _name_width(self) -> int:
        """The room for the server's name in the line. A narrow window has none to spare, as the dashboard has it too."""
        intFree = self.width() - self.wgtPower.sizeHint().width() - Bell.SIZE
        objName = QFontMetrics(theme.body_font(13, theme.QFont.Weight.DemiBold))
        objState = QFontMetrics(theme.body_font(12))
        intWords = max(objName.horizontalAdvance(self._strName), objState.horizontalAdvance(shown(self._strWords)) + 14)
        # The title of the page comes first, as the server's name is on the dashboard too.
        intLeft = intFree - 38 - (self._frmPage.head_width() if self._frmPage is not None else 0)
        intWide = min(intWords + 4, self.NAME, intLeft)
        return intWide if intWide >= self.LEAST or intWide == intWords + 4 else 0

    def resizeEvent(self, evtQt: QResizeEvent) -> None:
        """Fits again after a change of size."""
        super().resizeEvent(evtQt)
        self._fit()

    def changeEvent(self, evtQt: QEvent) -> None:
        """Fits again after a change of look."""
        super().changeEvent(evtQt)
        if evtQt.type() == QEvent.Type.StyleChange:
            # The buttons may have a new size, which they only know once every one of them has the new style.
            QTimer.singleShot(0, self, self.fit_again)

    def fit_again(self) -> None:
        """Works everything out anew, after the look or the window changed."""
        self._dress()
        self._fit()
        self.update()

    def _new_frame(self) -> None:
        """The landscape moved on."""
        if self.isVisible() and self._dblOpen > 0 and not theme.objSkin.whole:
            self.update()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the landscape and the words on it."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self._dblOpen > 0 and not theme.objSkin.whole:
            pntCanvas.save()
            shpOutline = QPainterPath()
            shpOutline.addRoundedRect(QRectF(self.rect()), corner(self.height()), corner(self.height()))
            pntCanvas.setClipPath(shpOutline)
            pntCanvas.setOpacity(self._dblOpen)
            # The picture keeps its height while the bar changes, so nothing has to be drawn again for each step.
            intHigh = self.tall + max(0, self.height() - self.tall)
            self.objStage.paint_top(pntCanvas, QRectF(0, self.height() - intHigh, self.width(), intHigh))
            pntCanvas.restore()
        self._write(pntCanvas)

    def _write(self, pntCanvas: QPainter) -> None:
        """Paints the name, the state and the facts: large on the picture, small in the line. One fades into the other."""
        if self._dblOpen > 0:
            pntCanvas.setOpacity(self._dblOpen**2)
            self._write_large(pntCanvas)
        if self._dblOpen < 1 and not self._blnTall:
            pntCanvas.setOpacity((1 - self._dblOpen) ** 2)
            self._write_small(pntCanvas)
        pntCanvas.setOpacity(1)

    def _write_small(self, pntCanvas: QPainter) -> None:
        """The name with the state under it, right before the buttons."""
        intWide = self._name_width()
        if not intWide:
            return
        dblLeft = self.width() - self.wgtPower.sizeHint().width() - Bell.SIZE - 10 - 14 - intWide
        for strWords, fntText, strShade, dblTop, intInset in (
            (self._strName, theme.body_font(13, theme.QFont.Weight.DemiBold), "title", 5, 0),
            (shown(self._strWords), theme.body_font(12), "soft", 22, 14),
        ):
            pntCanvas.setFont(fntText)
            pntCanvas.setPen(theme.color(strShade))
            objLetters = QFontMetrics(fntText)
            # One plain word says more than half a sentence.
            if intInset and objLetters.horizontalAdvance(strWords) > intWide - intInset:
                strWords = shown(self._strShort)
            strFits = objLetters.elidedText(strWords, Qt.TextElideMode.ElideRight, intWide - intInset)
            recWords = QRectF(dblLeft + intInset, dblTop, intWide - intInset, 17)
            pntCanvas.drawText(recWords, Qt.AlignmentFlag.AlignVCenter, strFits)
        self._dot(pntCanvas, QRectF(dblLeft, 26.5, 8, 8), False)

    def _write_large(self, pntCanvas: QPainter) -> None:
        """The name, the state and the facts on the picture."""
        blnPicture = self.on_picture
        clrWords = QColor("#FFFFFF") if blnPicture else theme.color("title")
        clrMore = QColor(255, 255, 255, 235) if blnPicture else theme.color("soft")
        dblLeft, dblRoom = 24, self.width() - 50 - Bell.SIZE
        fntName = theme.display_font(34)
        # The words stand right above the buttons, so that the sky stays free.
        dblTop = self.tall - 22 - self.wgtPower.height() - 92
        recName = QRectF(dblLeft, dblTop, dblRoom, 44)
        pntCanvas.setFont(fntName)
        pntCanvas.setPen(clrWords)
        strName = QFontMetrics(fntName).elidedText(self._strName, Qt.TextElideMode.ElideRight, int(dblRoom))
        pntCanvas.drawText(recName, Qt.AlignmentFlag.AlignVCenter, strName)

        fntText = theme.body_font(14, theme.QFont.Weight.Medium)
        pntCanvas.setFont(fntText)
        recLine = QRectF(dblLeft, recName.bottom() + 3, dblRoom, 19)
        self._dot(pntCanvas, QRectF(dblLeft + 1, recLine.center().y() - 4, 8, 8), blnPicture)
        pntCanvas.setPen(clrMore)
        strWords = shown(self._strWords)
        if self._strFacts:
            strWords = f"{strWords}   {self._strFacts}"
        strWords = QFontMetrics(fntText).elidedText(strWords, Qt.TextElideMode.ElideRight, int(dblRoom - 16))
        pntCanvas.drawText(recLine.adjusted(16, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, strWords)

    def _dot(self, pntCanvas: QPainter, recDot: QRectF, blnPicture: bool) -> None:
        """Paints the small light beside the state. The words say the same."""
        dicLights = {"good": "#30D158", "warn": "#FFB340", "bad": "#FF6961"}
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        if blnPicture:
            pntCanvas.setBrush(QColor(dicLights.get(self._strRole, "#C7C7CC")))
        else:
            pntCanvas.setBrush(theme.color(self._strRole if self._strRole in dicLights else "faint"))
        pntCanvas.drawEllipse(recDot)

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
        self._strShort = WORDS[State.AWAY if strWords.startswith("Running, but") else objNow.enmState][0]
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
            shown(", ".join(lstFacts)),
        )
        self.objStage.set_state(mood(objNow.enmState, objNow.blnAsleep), objLive.intPlayers if objLive else 0)
        if tupView != (self._strName, self._strWords, self._strRole, self._strFacts):
            self._strName, self._strWords, self._strRole, self._strFacts = tupView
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
        self._offer_save()
        self.wgtJob.setVisible(objNow.objTask is not None)
        if objNow.objTask is not None:
            self.lblJobText.setText(shown(objNow.objTask.strDetail or objNow.objTask.strName))
            self.barBar.setRange(0, 0 if objNow.objTask.dblPercent is None else 100)
            if objNow.objTask.dblPercent is not None:
                self.barBar.setValue(round(objNow.objTask.dblPercent))
            self.btnCancel.setVisible(objNow.objTask.blnCanCancel)
        self._fit()
