"""Shows the background: at the top of the dashboard, or behind the whole window.

There is one stage in a window. It decides when something moves: only while the window is in front, only when the user and
the computer want movement, and never faster than a background needs.
"""

from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QGuiApplication, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import QWidget

from ...core import colors
from ...core.colors import Palette, washed
from ...core.skin import Skin, veil
from .. import theme
from . import media
from .layers import SPARE
from .moods import MOODS
from .scenes import Scene, scene, shade

# Milliseconds between two frames: for the top of the dashboard, and for the whole window, which is more work.
STEP_TOP, STEP_WHOLE = 50, 90
# The veil is worked out for so many strips of the window, one below the other, as the sky is darker than the horizon.
STRIPS = 8
# A picture this small is enough to know its lightest and its darkest place.
SAMPLE = QSize(24, 16)

# How much of the landscape is taken away behind a page to work on.
CALM = 0.4


def extremes(pixImage: QPixmap) -> list[str]:
    """The darkest and the lightest color of a picture, once small details are gone."""
    imgSmall = pixImage.toImage().scaled(
        SAMPLE, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
    )
    lstColors = [imgSmall.pixelColor(intX, intY) for intX in range(imgSmall.width()) for intY in range(imgSmall.height())]
    lstColors.sort(key=lambda clrOne: clrOne.red() * 0.299 + clrOne.green() * 0.587 + clrOne.blue() * 0.114)
    return [lstColors[0].name(), lstColors[-1].name()] if lstColors else []


def middle(pixImage: QPixmap) -> str:
    """The color of a picture seen from very far away."""
    enmSmooth = Qt.TransformationMode.SmoothTransformation
    return pixImage.toImage().scaled(1, 1, Qt.AspectRatioMode.IgnoreAspectRatio, enmSmooth).pixelColor(0, 0).name()


def breath(objLook: Palette, strBehind: str) -> str:
    """The window's color with the hue of what it lies over: blue over the sky, green over the grass."""
    dblMore = 0.62 if objLook.dark else 0.95
    return washed(objLook.window, strBehind, min(dblMore, colors.strength(strBehind) * 1.4))


class Stage(QObject):
    """The background of one window."""

    # There is something new to paint.
    sigFrame = Signal()
    # What is behind the window changed, so the words may need more or less of a veil.
    sigTrouble = Signal(str)

    def __init__(self, wgtWindow: QWidget) -> None:
        """Starts with nothing drawn. The first painting draws what is needed."""
        super().__init__(wgtWindow)
        self._wgtWindow = wgtWindow
        self._objSkin = Skin()
        self._strAccent, self._strMood, self._intPlayers = "#0A84FF", "asleep", 0
        self._objScene: Scene | None = None
        self._tupScene: tuple[object, ...] = ()
        self._objMedia: media.Media | None = None
        self._pthMedia: Path | None = None
        self._posLook = QPointF()
        self._dblStart = time.monotonic()
        self._dblTime = 0.0
        self._lstVeil: list[tuple[str, float]] = []
        # How much quieter it is behind a page to work on, from 0 to 1.
        self.dblCalm = 0.0
        self.blnSeen = False
        self._tmrFrame = QTimer(self)
        self._tmrFrame.setTimerType(Qt.TimerType.CoarseTimer)
        self._tmrFrame.timeout.connect(self._tick)
        QGuiApplication.instance().applicationStateChanged.connect(self._weigh)

    # What to show

    def wear(self, objSkin: Skin, strAccent: str) -> None:
        """Takes over a look."""
        self._objSkin, self._strAccent, self._lstVeil = objSkin, strAccent, []
        pthWanted = objSkin.pthFile if objSkin.strKind == "file" else None
        if pthWanted != self._pthMedia:
            if self._objMedia is not None:
                self._objMedia.end()
                self._objMedia.deleteLater()
            self._pthMedia = pthWanted
            self._objMedia = media.load(pthWanted, self) if pthWanted is not None and pthWanted.is_file() else None
            if self._objMedia is not None:
                self._objMedia.sigFrame.connect(self._new_frame)
                self._objMedia.sigTrouble.connect(self._tell)
                self._tell()
        self._tmrFrame.setInterval(STEP_WHOLE if objSkin.whole else STEP_TOP)
        self._weigh()
        self.sigFrame.emit()

    def again(self) -> None:
        """Opens the user's file once more, now that there is a player for it."""
        if self._objMedia is not None:
            self._objMedia.end()
            self._objMedia.deleteLater()
        self._objMedia, self._pthMedia = None, None
        self.wear(self._objSkin, self._strAccent)

    def set_state(self, strMood: str, intPlayers: int) -> None:
        """Takes over what the server is doing."""
        if (strMood, intPlayers) != (self._strMood, self._intPlayers):
            if strMood != self._strMood:
                self._lstVeil = []
            self._strMood, self._intPlayers = strMood, intPlayers
            self.sigFrame.emit()

    @property
    def trouble(self) -> str:
        """Why the file can not be shown, or nothing."""
        return self._objMedia.strTrouble if self._objMedia is not None else ""

    def _tell(self) -> None:
        """Says that a file can not be shown."""
        if self.trouble:
            self.sigTrouble.emit(self.trouble)

    @property
    def _filled(self) -> bool:
        """Says if the user's own file is there to be shown."""
        return self._objMedia is not None and not self._objMedia.strTrouble and not self._objMedia.pixFrame.isNull()

    # Movement

    def see(self, blnSeen: bool) -> None:
        """The place where it is shown came on the screen or left it."""
        self.blnSeen = blnSeen
        self._weigh()

    def _weigh(self, *_varState: object) -> None:
        """Decides if something moves now."""
        blnFront = QGuiApplication.applicationState() is Qt.ApplicationState.ApplicationActive
        blnAwake = self.blnSeen and blnFront and not theme.calm()
        blnRun = blnAwake and (self._objSkin.blnMotion or self._objSkin.blnDepth)
        if blnRun and not self._tmrFrame.isActive():
            self._dblStart = time.monotonic() - self._dblTime
            self._tmrFrame.start()
        elif not blnRun:
            self._tmrFrame.stop()
        if self._objMedia is not None:
            self._objMedia.play(blnAwake and self._objSkin.blnMotion)

    def _tick(self) -> None:
        """Moves on by one frame."""
        if self._wgtWindow.isMinimized():
            return
        blnNew = False
        if self._objSkin.blnDepth:
            posInside = self._wgtWindow.mapFromGlobal(QCursor.pos())
            posWanted = QPointF(
                max(-1.0, min(1.0, posInside.x() / max(1, self._wgtWindow.width()) * 2 - 1)),
                max(-1.0, min(1.0, posInside.y() / max(1, self._wgtWindow.height()) * 2 - 1)),
            )
            posStep = (posWanted - self._posLook) * 0.12
            if posStep.manhattanLength() > 0.003:
                self._posLook += posStep
                blnNew = True
        if self._objSkin.blnMotion and not self._filled:
            self._dblTime = time.monotonic() - self._dblStart
            blnNew = True
        if blnNew:
            self.sigFrame.emit()

    def _new_frame(self) -> None:
        """The video or the moving picture went on."""
        if self.blnSeen:
            self.sigFrame.emit()

    # Painting

    def _drawn(self, intWide: int, intHigh: int, dblRatio: float) -> Scene:
        """The landscape in this size. Only one is kept, as there is only one place for it."""
        tupWanted = (self._strMood, intWide, intHigh, self._intPlayers, dblRatio, self._objSkin.strScene, self._strAccent)
        strWindow = "" if not self._objSkin.whole else "dark" if theme.objCurrent.dark else "light"
        if self._objScene is None or (*tupWanted, strWindow) != self._tupScene:
            self._objScene, self._tupScene = scene(*tupWanted, strWindow=strWindow), (*tupWanted, strWindow)
        return self._objScene

    def _picture(self, pntCanvas: QPainter, recArea: QRectF, dblRatio: float) -> None:
        """Paints the landscape or the file."""
        pntCanvas.save()
        pntCanvas.translate(recArea.topLeft())
        if self._filled:
            recMore = QRectF(-SPARE, -6, recArea.width() + 2 * SPARE, recArea.height() + 12)
            posMove = (
                QPointF(-self._posLook.x() * SPARE * 0.8, -self._posLook.y() * 5) if self._objSkin.blnDepth else QPointF()
            )
            self._objMedia.paint(pntCanvas, recMore, posMove)
        else:
            objScene = self._drawn(round(recArea.width()), round(recArea.height()), dblRatio)
            objScene.paint(pntCanvas, self._dblTime, self._posLook, self._objSkin.blnMotion)
        pntCanvas.restore()

    def _blurred(self, pntCanvas: QPainter, recArea: QRectF) -> None:
        """Paints it small and shows that large, which blurs it and costs less than painting it sharp."""
        dblLess = 1 + self._objSkin.intBlur / 2.5
        sizSmall = QSize(max(2, round(recArea.width() / dblLess)), max(2, round(recArea.height() / dblLess)))
        pixSmall = QPixmap(sizSmall)
        pixSmall.fill(Qt.GlobalColor.black)
        pntSmall = QPainter(pixSmall)
        pntSmall.scale(sizSmall.width() / recArea.width(), sizSmall.height() / recArea.height())
        self._picture(pntSmall, QRectF(0, 0, recArea.width(), recArea.height()), 1.0)
        pntSmall.end()
        pntCanvas.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pntCanvas.drawPixmap(recArea, pixSmall, QRectF(pixSmall.rect()))

    def paint(self, pntCanvas: QPainter, recArea: QRectF) -> None:
        """Paints the background into an area."""
        if recArea.width() < 2 or recArea.height() < 2:
            return
        if self._objSkin.intBlur:
            self._blurred(pntCanvas, recArea)
        else:
            self._picture(pntCanvas, recArea, pntCanvas.device().devicePixelRatioF())

    def paint_top(self, pntCanvas: QPainter, recArea: QRectF) -> None:
        """Paints it for white words at the left side."""
        self.paint(pntCanvas, recArea)
        if self._filled:
            # A picture of yours does not know what the server is doing, so it gets darker while that does not run.
            pntCanvas.fillRect(recArea, QColor(0, 0, 0, 40 if MOODS[self._strMood].blnLights else 120))
        if self._objSkin.intDim:
            pntCanvas.fillRect(recArea, QColor(0, 0, 0, round(2.55 * self._objSkin.intDim)))
        shade(pntCanvas, round(recArea.width()), round(recArea.height()), 130 if self._filled else 108)

    def paint_whole(self, pntCanvas: QPainter, recArea: QRectF, objLook: Palette) -> None:
        """Paints it behind the window, under as much of a quiet color as the words need."""
        self.paint(pntCanvas, recArea)
        lstVeil = self._cover(recArea, objLook)
        brsVeil = QLinearGradient(recArea.topLeft(), recArea.bottomLeft())
        for intEdge in range(STRIPS + 1):
            strUpper, dblUpper = lstVeil[max(0, intEdge - 1)]
            strLower, dblLower = lstVeil[min(STRIPS - 1, intEdge)]
            clrVeil = QColor(colors.mixed(strUpper, strLower, 0.5))
            # Between two strips the stronger one counts, so words can be read everywhere.
            clrVeil.setAlphaF(1 - (1 - max(dblUpper, dblLower)) * (1 - self.dblCalm * CALM))
            brsVeil.setColorAt(intEdge / STRIPS, clrVeil)
        pntCanvas.fillRect(recArea, brsVeil)

    def _cover(self, recArea: QRectF, objLook: Palette) -> list[tuple[str, float]]:
        """That color for each strip and how strong it has to be. Worked out again when the picture or the look is another one."""
        if not self._lstVeil:
            pixSample = QPixmap(240, 160)
            pixSample.fill(QColor(objLook.window))
            pntSample = QPainter(pixSample)
            pntSample.scale(240 / recArea.width(), 160 / recArea.height())
            self._picture(pntSample, QRectF(0, 0, recArea.width(), recArea.height()), 1.0)
            pntSample.end()
            intHigh = pixSample.height() // STRIPS
            # Another part of a video may be brighter.
            dblMore = 0.08 if self._filled and self._objSkin.film else 0.0
            for intStrip in range(STRIPS):
                pixStrip = pixSample.copy(0, intStrip * intHigh, pixSample.width(), intHigh)
                strBreath = breath(objLook, middle(pixStrip))
                objHere = replace(objLook, window=strBreath)
                dblVeil = veil(objHere, extremes(pixStrip), self._objSkin.intSeeCards, self._objSkin.intDim)
                self._lstVeil.append((strBreath, min(1.0, dblVeil + dblMore)))
        return self._lstVeil

    def end(self) -> None:
        """Stops everything, before the window closes."""
        self._tmrFrame.stop()
        if self._objMedia is not None:
            self._objMedia.end()
