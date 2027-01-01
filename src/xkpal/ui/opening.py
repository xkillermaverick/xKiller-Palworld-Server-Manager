"""The start screen: two halves of the logo come closer with every step of the start, and meet when the window is there."""

from __future__ import annotations

import time

from PySide6.QtCore import QEventLoop, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QApplication, QWidget

from . import logo, theme

SIZE = 96
RING = 30
# How far each half stands from its place at first.
APART = 74
# Where the logo is cut: between the arrow and the K.
CUT = 0.436


class Opening(QWidget):
    """A small window without a frame. The app is busy with its start meanwhile, so it moves a little after each step."""

    def __init__(self, strName: str, strTheme: str) -> None:
        """Lays it out. ``strTheme`` is the one from the settings, because the colors of the app are not there yet."""
        super().__init__(
            None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle(strName)
        self.setFixedSize(380, 270)
        blnLight = QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Light
        self.blnDark = strTheme == "dark" or (strTheme != "light" and not blnLight)
        self.dblDone, self.blnSkipped = 0.0, False

    def start(self) -> None:
        """Shows itself in the middle of the screen."""
        recScreen = QGuiApplication.primaryScreen().availableGeometry()
        self.move(recScreen.center() - self.rect().center())
        self.show()
        self.step(0.3, 0.45)

    def step(self, dblTo: float, dblSeconds: float = 0.12) -> None:
        """Moves on to this part of the way, 0 to 1. Without movement, and after a click, it is there at once."""
        dblFrom, dblBegan = self.dblDone, time.monotonic()
        while not self.blnSkipped and not theme.calm() and (dblPart := (time.monotonic() - dblBegan) / dblSeconds) < 1:
            self.dblDone = dblFrom + (dblTo - dblFrom) * (1 - (1 - dblPart) ** 3)
            self._draw()
            time.sleep(0.008)
        self.dblDone = dblTo
        self._draw()

    def end(self) -> None:
        """The halves meet, and it goes."""
        self.step(1, 0.3)
        self.close()
        self.deleteLater()

    def _draw(self) -> None:
        """Paints now. Nothing else of the app is finished enough to be told of a click or a timer."""
        self.repaint()
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeSocketNotifiers, 4)

    def mousePressEvent(self, evtMouse: QMouseEvent) -> None:
        """A click: no more waiting for movement."""
        self.blnSkipped = True
        evtMouse.accept()

    def paintEvent(self, _evtPaint: QPaintEvent) -> None:
        """The two halves, the name, and the ring that turns."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        pntCanvas.setBrush(QColor("#1C1C1E" if self.blnDark else "#F5F5F7"))
        pntCanvas.drawRoundedRect(QRectF(self.rect()), 24, 24)
        pixLogo = logo.picture(SIZE, self.devicePixelRatioF())
        dblLeft, dblAway = (self.width() - SIZE) / 2, APART * (1 - self.dblDone)
        pntCanvas.setOpacity(min(1, 0.25 + self.dblDone * 1.5))
        for dblFrom, dblTo, dblAside in ((0.0, CUT, -dblAway), (CUT, 1.0, dblAway)):
            recPlace = QRectF(dblLeft + dblFrom * SIZE + dblAside, 46, (dblTo - dblFrom) * SIZE, SIZE)
            recPart = QRectF(dblFrom * pixLogo.width(), 0, (dblTo - dblFrom) * pixLogo.width(), pixLogo.height())
            pntCanvas.drawPixmap(recPlace, pixLogo, recPart)
        pntCanvas.setOpacity(1)
        fntName = QFont(self.font())
        fntName.setPixelSize(19)
        fntName.setWeight(QFont.Weight.DemiBold)
        pntCanvas.setFont(fntName)
        pntCanvas.setPen(QColor("#F5F5F7" if self.blnDark else "#1C1C1E"))
        pntCanvas.drawText(QRectF(16, 166, self.width() - 32, 34), Qt.AlignmentFlag.AlignCenter, self.windowTitle())
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        # The ring turns like the one of the preloader on Windows (packaging/preloader.h). Qt counts in sixteenths, backwards.
        pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
        recRing = QRectF((self.width() - RING) / 2, 211, RING, RING)
        for strShade, intStart, intWide in (("#30808080", 0, 360), ("#0A84FF", -int(time.monotonic() * 400) % 360, -90)):
            pntCanvas.setPen(QPen(QColor(strShade), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            pntCanvas.drawArc(recRing, intStart * 16, intWide * 16)
        pntCanvas.end()
