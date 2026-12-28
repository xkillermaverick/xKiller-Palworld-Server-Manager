"""The small card in the corner of the window that says what just happened."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import QFontMetrics, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QWidget

from ..core.language import shown
from . import theme
from .focus import framed
from .widgets import GAP, SaveBar, Tile, corner, label, set_role

if TYPE_CHECKING:
    from .window import Window

# The picture for each kind of message.
NOTICES = {
    "": ("info", "blue"),
    "good": ("check", "green"),
    "warn": ("circle-alert", "orange"),
    "bad": ("circle-alert", "red"),
}


class Cross(QAbstractButton):
    """The small cross that takes a card away."""

    def __init__(self, fncAction: Callable[[], object]) -> None:
        """A cross with enough room around it to be hit."""
        super().__init__()
        self.setFixedSize(26, 26)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAccessibleName(shown("Close"))
        self.setToolTip(shown("Close"))
        self.clicked.connect(lambda: fncAction())

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the cross, on a round ground under the mouse and with a ring for the keyboard."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setPen(QPen(theme.color("ink"), 2) if framed(self) else Qt.PenStyle.NoPen)
        pntCanvas.setBrush(theme.color("hover") if self.underMouse() else Qt.BrushStyle.NoBrush)
        pntCanvas.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        pntCanvas.drawPixmap(5, 5, theme.icon("x", "soft", 16, self.devicePixelRatioF()))


class Notice(QWidget):
    """What just happened, on a small card in the corner. Leaves by itself, except for problems."""

    WIDTH = 400

    def __init__(self, wgtParent: QWidget, frmWindow: Window) -> None:
        """Prepares the card. It lies over the page, so nothing moves when it comes."""
        super().__init__(wgtParent)
        self._frmWindow = frmWindow
        self.wgtIcon = Tile("info", "blue")
        self.lblWords = label()
        self.btnClose = Cross(self.leave)
        layMain = QHBoxLayout(self)
        layMain.setContentsMargins(14, 12, 10, 12)
        layMain.setSpacing(12)
        layMain.addWidget(self.wgtIcon, 0, Qt.AlignmentFlag.AlignTop)
        layMain.addWidget(self.lblWords, 1)
        layMain.addWidget(self.btnClose, 0, Qt.AlignmentFlag.AlignTop)
        self._tmrWait = QTimer(self, singleShot=True)
        self._tmrWait.timeout.connect(self.leave)
        self._objMove = QPropertyAnimation(self, b"pos", self)
        self._objMove.setDuration(240)
        self._objMove.setEasingCurve(QEasingCurve.Type.OutCubic)
        wgtParent.installEventFilter(self)
        self.hide()

    def say(self, strWords: str, strRole: str) -> None:
        """Shows a message, longer when something is wrong."""
        blnNew = self.isHidden()
        self.lblWords.setText(shown(strWords))
        set_role(self.lblWords, "bad" if strRole == "bad" else "")
        self.wgtIcon.show_as(*NOTICES.get(strRole, NOTICES[""]))
        self.show()
        self._fit(blnMove=blnNew)
        self._tmrWait.start(30000 if strRole == "bad" else 7000)

    def leave(self) -> None:
        """Takes the card away."""
        self._tmrWait.stop()
        self.hide()

    def _fit(self, *, blnMove: bool = False) -> None:
        """Puts the card in the corner, above the bar that asks to save."""
        wgtParent = self.parentWidget()
        intWide = min(self.WIDTH, wgtParent.width() - 2 * GAP)
        intWords = QFontMetrics(self.lblWords.font()).horizontalAdvance(self.lblWords.text()) + 110
        intWide = max(220, min(intWide, intWords))
        intHigh = max(self.minimumSizeHint().height(), self.layout().heightForWidth(intWide))
        self.resize(intWide, intHigh)
        frmPage = self._frmWindow.page
        intBar = SaveBar.HEIGHT + GAP if frmPage is not None and frmPage.blnUnsaved else 0
        posPlace = QPoint(wgtParent.width() - intWide - GAP - 6, wgtParent.height() - intHigh - GAP - 4 - intBar)
        self.raise_()
        self._objMove.stop()
        if blnMove and self.isVisible() and not theme.calm():
            self._objMove.setStartValue(posPlace + QPoint(0, 28))
            self._objMove.setEndValue(posPlace)
            self._objMove.start()
        else:
            self.move(posPlace)

    def eventFilter(self, objWatched: QObject, evtQt: QEvent) -> bool:
        """Stays in the corner when the window changes size."""
        if evtQt.type() == QEvent.Type.Resize and not self.isHidden():
            self._fit()
        return super().eventFilter(objWatched, evtQt)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the card. Nothing shines through, because it lies on top of other words."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setPen(QPen(theme.color("line"), 1))
        pntCanvas.setBrush(theme.color("raised" if theme.objCurrent.dark else "panel"))
        dblCorner = corner(self.height())
        pntCanvas.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), dblCorner, dblCorner)
