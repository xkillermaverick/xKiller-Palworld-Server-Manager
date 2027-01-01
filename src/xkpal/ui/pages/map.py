"""Where players and bases are, on a plain grid with the same numbers as the in-game map."""

from __future__ import annotations

import colorsys
import math
import time
import zlib
from collections import deque
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent, QPen, QPixmap, QResizeEvent
from PySide6.QtWidgets import QBoxLayout, QFileDialog, QVBoxLayout, QWidget

from ...core import lookfile
from ...core.engine import Link
from ...core.language import Name, shown
from ...core.rest import Actor, map_position
from .. import theme
from ..folds import FeatureForm
from ..look.controls import Glyph
from ..widgets import Ask, Card, Line, Page, Table, button, corner, label, row

if TYPE_CHECKING:
    from ..window import Window

# The part of the world a whole-map picture covers, in map numbers.
LEFT, BOTTOM = (round(intValue) for intValue in map_position(-1099400, -724400))
RIGHT, TOP = (round(intValue) for intValue in map_position(349400, 724400))
# How wide the list of bases is beside the map, and from which width of the page on it has a place there.
BESIDE, WIDE = 300, 860
TRAIL = 60  # Places of each player that stay as a line: five minutes.
MOST_LEFT = 50


def guild_color(strGuildId: str) -> QColor:
    """The same guild always gets the same color."""
    dblHue = zlib.crc32(strGuildId.encode()) % 360 / 360
    dblRed, dblGreen, dblBlue = colorsys.hls_to_rgb(dblHue, 0.66 if theme.objCurrent.dark else 0.36, 0.6)
    return QColor.fromRgbF(dblRed, dblGreen, dblBlue)


def spot(strAt: str) -> tuple[int, int]:
    """The place of a pin. One that cannot be read lies in the middle, where it can be seen and removed."""
    try:
        intX, intY = (int(strPart) for strPart in strAt.split(","))
    except ValueError:
        return 0, 0
    return intX, intY


class Chart(QWidget):
    """The map itself, which can be moved and enlarged."""

    sigPicked = Signal(str)
    sigPin = Signal(int, int)

    def __init__(self) -> None:
        """Starts with the whole world in view."""
        super().__init__()
        self.setMinimumHeight(420)
        self.setMouseTracking(True)
        self.setAccessibleName(shown("Map"))
        self.lstActors: list[Actor] = []
        # Where each player went lately, and where those who left were seen last.
        self.dicTrails: dict[str, deque[tuple[float, float]]] = {}
        self.dicLeft: dict[str, tuple[Actor, float]] = {}
        self.dicPins: dict[str, str] = {}
        self.pixPicture: QPixmap | None = None
        self._dblZoom = 1.0
        self._posMiddle = QPointF((LEFT + RIGHT) / 2, (BOTTOM + TOP) / 2)
        self._posDrag: QPointF | None = None
        self._posMouse: QPointF | None = None
        self.wgtZoom = Card()
        self.wgtZoom.setParent(self)
        self.wgtZoom.layOuter.setContentsMargins(4, 4, 4, 4)
        self.wgtZoom.layOuter.setSpacing(2)
        self.wgtZoom.add(Glyph("plus", "Zoom in", lambda: self._grow(1.6)))
        self.wgtZoom.add(Glyph("minus", "Zoom out", lambda: self._grow(1 / 1.6)))
        self.wgtZoom.add(Glyph("maximize", "Show whole map", self.whole))

    def resizeEvent(self, evtQt: QResizeEvent) -> None:
        """Keeps the buttons in the lower right corner."""
        super().resizeEvent(evtQt)
        self.wgtZoom.adjustSize()
        self.wgtZoom.move(self.width() - self.wgtZoom.width() - 12, self.height() - self.wgtZoom.height() - 12)

    def _grow(self, dblTimes: float) -> None:
        """Shows it larger or smaller around its middle."""
        self._dblZoom = min(30.0, max(1.0, self._dblZoom * dblTimes))
        self.update()

    @property
    def _scale(self) -> float:
        """How many points on the screen one step on the map takes."""
        return min(self.width() / (RIGHT - LEFT), self.height() / (TOP - BOTTOM)) * self._dblZoom

    def _place(self, dblX: float, dblY: float) -> QPointF:
        """From a place on the map to a place on the screen."""
        return QPointF(
            self.width() / 2 + (dblX - self._posMiddle.x()) * self._scale,
            self.height() / 2 - (dblY - self._posMiddle.y()) * self._scale,
        )

    def _read(self, posSpot: QPointF) -> QPointF:
        """From a place on the screen to a place on the map."""
        return QPointF(
            self._posMiddle.x() + (posSpot.x() - self.width() / 2) / self._scale,
            self._posMiddle.y() - (posSpot.y() - self.height() / 2) / self._scale,
        )

    def center_on(self, objActor: Actor) -> None:
        """Moves the map to one player or base."""
        self._posMiddle = QPointF(*map_position(objActor.dblX, objActor.dblY))
        self._dblZoom = max(self._dblZoom, 3.0)
        self.update()

    def whole(self) -> None:
        """Shows the whole world."""
        self._dblZoom, self._posMiddle = 1.0, QPointF((LEFT + RIGHT) / 2, (BOTTOM + TOP) / 2)
        self.update()

    def wheelEvent(self, evtQt) -> None:
        """Makes the map larger or smaller around the mouse."""
        posBefore = self._read(evtQt.position())
        self._dblZoom = min(30.0, max(1.0, self._dblZoom * math.pow(1.0015, evtQt.angleDelta().y())))
        self._posMiddle += posBefore - self._read(evtQt.position())
        self.update()
        evtQt.accept()

    def mousePressEvent(self, evtQt) -> None:
        """Starts moving the map."""
        self._posDrag = evtQt.position()
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseReleaseEvent(self, _evtQt) -> None:
        """Stops moving the map."""
        self._posDrag = None
        self.unsetCursor()

    def mouseMoveEvent(self, evtQt) -> None:
        """Moves the map along with the mouse, or shows what is under it."""
        self._posMouse = evtQt.position()
        if self._posDrag is not None:
            self._posMiddle += self._read(self._posDrag) - self._read(evtQt.position())
            self._posDrag = evtQt.position()
        self.update()

    def mouseDoubleClickEvent(self, evtQt) -> None:
        """Places a pin, or opens the one that is there."""
        self._posDrag = None
        for strAt in self.dicPins:
            posPin = self._place(*spot(strAt))
            if math.dist((posPin.x(), posPin.y()), (evtQt.position().x(), evtQt.position().y())) < 12:
                self.sigPin.emit(*spot(strAt))
                return
        posAt = self._read(evtQt.position())
        self.sigPin.emit(round(posAt.x()), round(posAt.y()))

    def take(self, lstActors: list[Actor], dblNow: float) -> None:
        """Shows who is where now, and remembers the way there."""
        dicNow = {objActor.strName: objActor for objActor in lstActors if objActor.strKind == "Player"}
        for objActor in self.lstActors:
            if objActor.strKind == "Player" and objActor.strName not in dicNow:
                self.dicLeft[objActor.strName] = objActor, dblNow
                self.dicTrails.pop(objActor.strName, None)
        for strName, objActor in dicNow.items():
            self.dicLeft.pop(strName, None)
            lstTrail = self.dicTrails.setdefault(strName, deque(maxlen=TRAIL))
            lstTrail.append(map_position(objActor.dblX, objActor.dblY))
        while len(self.dicLeft) > MOST_LEFT:
            self.dicLeft.pop(next(iter(self.dicLeft)))
        self.lstActors = lstActors
        self.update()

    def leaveEvent(self, _evtQt) -> None:
        """The mouse left the map."""
        self._posMouse = None
        self.update()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the picture, the grid and everything on it."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        # The same round corners as every card.
        shpOutline = QPainterPath()
        shpOutline.addRoundedRect(QRectF(self.rect()), corner(self.height()), corner(self.height()))
        pntCanvas.setClipPath(shpOutline)
        pntCanvas.fillRect(self.rect(), theme.color("side"))
        if self.pixPicture is not None:
            pntCanvas.drawPixmap(
                QRectF(self._place(LEFT, TOP), self._place(RIGHT, BOTTOM)), self.pixPicture, QRectF(self.pixPicture.rect())
            )
        self._grid(pntCanvas)
        self._pins(pntCanvas)
        self._ways(pntCanvas)
        self._people(pntCanvas)
        pntCanvas.setClipping(False)
        pntCanvas.setPen(QPen(theme.color("hair"), 1))
        pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
        pntCanvas.drawPath(shpOutline)

    def _pins(self, pntCanvas: QPainter) -> None:
        """Paints the user's own pins with their names."""
        pntCanvas.setFont(theme.body_font(13))
        for strAt, strName in self.dicPins.items():
            posSpot = self._place(*spot(strAt))
            pntCanvas.setPen(QPen(theme.color("side"), 1.5))
            pntCanvas.setBrush(theme.color("warn"))
            pntCanvas.drawPolygon([posSpot, posSpot + QPointF(-5, -11), posSpot + QPointF(5, -11)])
            self._words(pntCanvas, posSpot + QPointF(0, -6), strName, blnOwn=True)

    def _ways(self, pntCanvas: QPainter) -> None:
        """Paints where the players came from, and where those who left were last."""
        pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
        pntCanvas.setPen(QPen(theme.color("accent", 120), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for lstTrail in self.dicTrails.values():
            if len(lstTrail) > 1:
                pntCanvas.drawPolyline([self._place(*tupSpot) for tupSpot in lstTrail])
        pntCanvas.setFont(theme.body_font(13))
        for strName, (objActor, dblAt) in self.dicLeft.items():
            posSpot = self._place(*map_position(objActor.dblX, objActor.dblY))
            pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
            pntCanvas.setPen(QPen(theme.color("soft"), 2))
            pntCanvas.drawEllipse(posSpot, 5, 5)
            self._words(pntCanvas, posSpot, f"{strName}, {time.strftime('%H:%M', time.localtime(dblAt))}", blnOwn=True)

    def _people(self, pntCanvas: QPainter) -> None:
        """Paints the players and the bases, and the words of what is under the mouse."""
        tupNear: tuple[float, Actor] | None = None
        pntCanvas.setFont(theme.body_font(14, theme.QFont.Weight.Medium))
        for objActor in sorted(self.lstActors, key=lambda objItem: objItem.strKind == "Player"):
            posSpot = self._place(*map_position(objActor.dblX, objActor.dblY))
            if objActor.strKind == "Player":
                pntCanvas.setPen(QPen(theme.color("side"), 2))
                pntCanvas.setBrush(theme.color("accent"))
                pntCanvas.drawEllipse(posSpot, 6, 6)
                self._words(pntCanvas, posSpot, objActor.strName)
            else:
                pntCanvas.setPen(QPen(theme.color("side"), 1.5))
                pntCanvas.setBrush(guild_color(objActor.strGuildId))
                pntCanvas.drawRect(QRectF(posSpot.x() - 5, posSpot.y() - 5, 10, 10))
            if self._posMouse is not None:
                dblAway = math.dist((posSpot.x(), posSpot.y()), (self._posMouse.x(), self._posMouse.y()))
                if dblAway < 14 and (tupNear is None or dblAway <= tupNear[0]):
                    tupNear = dblAway, objActor
        if tupNear is not None and tupNear[1].strKind != "Player":
            self._words(
                pntCanvas,
                self._place(*map_position(tupNear[1].dblX, tupNear[1].dblY)),
                f"Base of {tupNear[1].strGuild or 'no guild'}",
            )
        if self._posMouse is not None:
            posAt = self._read(self._posMouse)
            self._words(pntCanvas, QPointF(-2, self.height() - 14), f"{posAt.x():.0f}, {posAt.y():.0f}")

    def _words(self, pntCanvas: QPainter, posSpot: QPointF, strWords: str, *, blnOwn: bool = False) -> None:
        """Paints words beside a place, on the side where there is room. ``blnOwn`` is for names, which stay as they are."""
        strWords = strWords if blnOwn else shown(strWords)
        intRoom = pntCanvas.fontMetrics().horizontalAdvance(strWords) + 12
        dblLeft = posSpot.x() + 10 if posSpot.x() + 10 + intRoom < self.width() else posSpot.x() - 10 - intRoom
        recBox = QRectF(dblLeft, posSpot.y() - 11, intRoom, 22)
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        pntCanvas.setBrush(theme.color("side", 215))
        pntCanvas.drawRoundedRect(recBox, 3, 3)
        pntCanvas.setPen(theme.color("text"))
        pntCanvas.drawText(recBox, Qt.AlignmentFlag.AlignCenter, strWords)

    def _grid(self, pntCanvas: QPainter) -> None:
        """Paints lines and numbers, as many as can be read."""
        intStep = next(intSize for intSize in (50, 100, 200, 500, 1000) if intSize * self._scale >= 56 or intSize == 1000)
        posFirst, posLast = self._read(QPointF(0, self.height())), self._read(QPointF(self.width(), 0))
        pntCanvas.setFont(theme.body_font(12))
        for intNumber in range(math.ceil(posFirst.x() / intStep) * intStep, int(posLast.x()) + 1, intStep):
            dblSpot = self._place(intNumber, 0).x()
            pntCanvas.setPen(QPen(theme.color("line" if intNumber == 0 else "raised", 150), 1))
            pntCanvas.drawLine(QPointF(dblSpot, 0), QPointF(dblSpot, self.height()))
            pntCanvas.setPen(theme.color("soft"))
            pntCanvas.drawText(QPointF(dblSpot + 4, 14), str(intNumber))
        for intNumber in range(math.ceil(posFirst.y() / intStep) * intStep, int(posLast.y()) + 1, intStep):
            dblSpot = self._place(0, intNumber).y()
            pntCanvas.setPen(QPen(theme.color("line" if intNumber == 0 else "raised", 150), 1))
            pntCanvas.drawLine(QPointF(0, dblSpot), QPointF(self.width(), dblSpot))
            if dblSpot > 34:
                pntCanvas.setPen(theme.color("soft"))
                pntCanvas.drawText(QPointF(4, dblSpot - 4), str(intNumber))


class Map(Page):
    """The page with the map."""

    WIDTH = 1500

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Map")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.lblWords = label("", "soft")
        self.lblWords.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.wgtChart = Chart()
        self.wgtChart.dicPins = self.objEngine.settings.objInterface.dicMapPins
        self.wgtChart.sigPin.connect(self._pin)
        self.wgtChart.setToolTip(shown("Double-click to place a pin"))
        self._laySides = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._laySides.setSpacing(12)
        layChart = QVBoxLayout()
        layChart.addWidget(self.lblWords)
        layChart.addWidget(self.wgtChart, 1)
        self._laySides.addLayout(layChart, 1)
        self.wgtMap = QWidget()
        self.wgtMap.setLayout(self._laySides)
        self._laySides.setContentsMargins(0, 0, 0, 0)
        self.layBody.addWidget(self.wgtMap, 1)
        self.pnlForm = pnlForm = FeatureForm(
            frmWindow.objBridge,
            "world_map",
            lambda _blnOn: self.refresh(),
            lstPoints=(("users", "Everyone who is playing"), ("house", "Every base"), ("image", "Your own map picture")),
        )
        self.btnRemove = button("Remove picture", lambda: self._use(""))
        wgtEnd = QWidget()
        wgtEnd.setLayout(row(self.btnRemove, button("Choose", self._choose)))
        wgtEnd.layout().setContentsMargins(0, 0, 0, 0)
        pnlForm.pnlInside.add(Line("Your own map picture", "Lies behind the players and bases.", wgtEnd))
        self.tblBases = Table(
            [
                (
                    "Guild",
                    lambda objActor: Name(objActor.strGuild) or "No guild",
                    lambda objActor: objActor.strGuild.lower(),
                ),
                ("Map position", lambda objActor: "{}, {}".format(*map_position(objActor.dblX, objActor.dblY)), None),
            ],
            "No bases to show.",
            strIcon="map",
            intHeight=720,
            strName="Bases",
        )
        self.tblBases.sigPicked.connect(lambda: self.tblBases.current and self.wgtChart.center_on(self.tblBases.current))
        self.tblBases.setMinimumWidth(BESIDE)
        self._laySides.addWidget(self.tblBases, 0, Qt.AlignmentFlag.AlignTop)
        self.add(pnlForm)
        self._tmrWait = QTimer(self, interval=5000)
        self._tmrWait.timeout.connect(self._ask)
        self._blnAsking = False
        self._use(self.objEngine.settings.objInterface.strMapPicture)

    def resizeEvent(self, evtQt: QResizeEvent) -> None:
        """A narrow window has the bases below the map."""
        super().resizeEvent(evtQt)
        blnBeside = self.viewport().width() >= WIDE
        self._laySides.setDirection(QBoxLayout.Direction.LeftToRight if blnBeside else QBoxLayout.Direction.TopToBottom)
        self.tblBases.setMaximumWidth(BESIDE if blnBeside else 16_777_215)

    def shown(self) -> None:
        """The page is seen: asks the server every few seconds."""
        self._tmrWait.start()
        self._ask()

    def hidden(self) -> None:
        """The page is hidden: stops asking."""
        self._tmrWait.stop()

    def _choose(self) -> None:
        """Chooses a picture for behind the map."""
        strPath, _ = QFileDialog.getOpenFileName(
            self.frmWindow, shown("Choose a picture of the whole map"), "", "Pictures (*.png *.jpg *.jpeg *.webp)"
        )
        if strPath:
            pthOwn = self.objEngine.objPaths.map_picture
            self.objBridge.run(lambda: str(lookfile.take_background(Path(strPath), pthOwn)), self._use)

    def _use(self, strPath: str) -> None:
        """Uses a picture, or none."""
        pixPicture = QPixmap(strPath) if strPath and Path(strPath).is_file() else QPixmap()
        if strPath and pixPicture.isNull():
            self.frmWindow.say("That picture could not be opened.", "bad")
            strPath = ""
        self.wgtChart.pixPicture = None if pixPicture.isNull() else pixPicture
        self.btnRemove.setVisible(self.wgtChart.pixPicture is not None)
        if self.objEngine.settings.objInterface.strMapPicture != strPath:
            self.objEngine.settings.objInterface.strMapPicture = strPath
            self.objBridge.save_soon()
        self.wgtChart.update()

    def _pin(self, intX: int, intY: int) -> None:
        """Names a pin. One without a name goes away."""
        dicPins, strAt = self.objEngine.settings.objInterface.dicMapPins, f"{intX}, {intY}"
        strOld = dicPins.get(strAt, "")
        strHelp = f"At {strAt}. Without a name it is removed." if strOld else f"At {strAt}."
        strName = Ask.words(self.frmWindow, "Your pin", strHelp, "Save", strOld, "Name")
        if strName is None:
            return
        dicPins.pop(strAt, None)
        if strName:
            dicPins[strAt] = strName[:40]
        self.objBridge.save_soon()
        self.wgtChart.update()

    def _ask(self) -> None:
        """Asks the server where everyone is."""
        if (
            self._blnAsking
            or not self.objEngine.objFeatures.is_on("world_map")
            or self.frmWindow.objLatest.enmLink is not Link.READY
        ):
            return
        self._blnAsking = True

        def read() -> list[Actor] | None:
            """The players and bases, or None when the server does not share them."""
            try:
                return [
                    objActor
                    for objActor in self.objEngine.client().world_actors()
                    if objActor.strKind in ("Player", "PalBox")
                ]
            except Exception:
                return None

        self.objBridge.run(read, self._show)

    def _show(self, lstActors: list[Actor] | None) -> None:
        """Shows what the server answered."""
        self._blnAsking = False
        if lstActors is None:
            self.lblWords.setText(
                shown("The running server is not sharing its map. It starts doing that at its next restart.")
            )
            self.lblWords.show()
            return
        self.lblWords.hide()
        self.wgtChart.take(lstActors, time.time())
        self.tblBases.fill([objActor for objActor in lstActors if objActor.strKind == "PalBox"])

    def refresh(self) -> None:
        """Empties the map when the server is not running, and hides it while the feature is off."""
        self.wgtMap.setVisible(self.pnlForm.usable)
        if self.frmWindow.objLatest.enmLink is not Link.READY:
            self.lblWords.setText(shown("The map fills in while the server is running."))
            self.lblWords.show()
            self.wgtChart.lstActors = []
            self.wgtChart.update()


create = Map
