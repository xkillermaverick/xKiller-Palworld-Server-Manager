"""What is turned on and off, or picked from a few."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Property as QtProperty
from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    QSize,
    Qt,
)
from PySide6.QtGui import (
    QColor,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)

from ...core.language import shown
from .. import theme
from ..focus import framed
from .basics import EDGE, label, set_role


class Switch(QAbstractButton):
    """An on and off switch that works with the mouse, keyboard and screen readers."""

    def __init__(self, strName: str, blnOn: bool = False) -> None:
        """Makes a switch that can also be used from the keyboard."""
        super().__init__()
        self.setCheckable(True)
        self.setChecked(blnOn)
        self.setAccessibleName(shown(strName))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._dblPlace = 1.0 if blnOn else 0.0
        self._objMove = QPropertyAnimation(self, b"dblPlace", self)
        self._objMove.setDuration(120)
        self._objMove.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.toggled.connect(self._slide)

    def sizeHint(self) -> QSize:
        """Room for the switch."""
        return QSize(44, 28)

    def _slide(self, blnOn: bool) -> None:
        """Lets the knob slide to its new place."""
        self._objMove.stop()
        if not self.isVisible():
            self.dblPlace = 1.0 if blnOn else 0.0
            return
        self._objMove.setEndValue(1.0 if blnOn else 0.0)
        self._objMove.start()

    def _get_place(self) -> float:
        """Where the knob is, from 0 to 1."""
        return self._dblPlace

    def _set_place(self, dblValue: float) -> None:
        """Moves the knob. The animation calls this."""
        self._dblPlace = dblValue
        self.update()

    dblPlace = QtProperty(float, _get_place, _set_place)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the switch."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        recBox = QRectF(2, 3, 40, 22)
        blnOn = self.isChecked()
        pntCanvas.setOpacity(1.0 if self.isEnabled() else 0.4)
        # The outline keeps an off switch visible to people who cannot tell the grays apart.
        pntCanvas.setPen(Qt.PenStyle.NoPen if blnOn else QPen(theme.color("faint"), 1))
        pntCanvas.setBrush(theme.color("accent" if blnOn else "raised"))
        pntCanvas.drawRoundedRect(recBox if blnOn else recBox.adjusted(0.5, 0.5, -0.5, -0.5), 11, 11)
        pntCanvas.setPen(Qt.PenStyle.NoPen)
        posSpot = QPointF(13 + 18 * self._dblPlace, 14)
        pntCanvas.setBrush(QColor(0, 0, 0, 50))
        pntCanvas.drawEllipse(posSpot + QPointF(0, 0.8), 9.4, 9.4)
        pntCanvas.setBrush(theme.color("on_accent") if blnOn else QColor("#FFFFFF"))
        pntCanvas.drawEllipse(posSpot, 9, 9)
        if framed(self):
            pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
            pntCanvas.setPen(QPen(theme.color("ink"), 2))
            pntCanvas.drawRoundedRect(QRectF(1, 1, 42, 26), 13, 13)


class Radio(QAbstractButton):
    """The round mark in front of one of several choices."""

    def __init__(self, strName: str) -> None:
        """Makes a mark that can also be used from the keyboard."""
        super().__init__()
        self.setCheckable(True)
        self.setAccessibleName(shown(strName))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def sizeHint(self) -> QSize:
        """Room for the mark and the ring that shows the keyboard is here."""
        return QSize(26, 26)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints an empty ring, or a full one with a dot when it is chosen."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setOpacity(1.0 if self.isEnabled() else 0.4)
        posMiddle, blnOn = QPointF(13, 13), self.isChecked()
        pntCanvas.setPen(Qt.PenStyle.NoPen if blnOn else QPen(theme.color("faint"), 1.5))
        pntCanvas.setBrush(theme.color("accent" if blnOn else "raised"))
        pntCanvas.drawEllipse(posMiddle, 9.5, 9.5)
        if blnOn:
            pntCanvas.setBrush(theme.color("on_accent"))
            pntCanvas.drawEllipse(posMiddle, 3.8, 3.8)
        if framed(self):
            pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
            pntCanvas.setPen(QPen(theme.color("ink"), 2))
            pntCanvas.drawEllipse(posMiddle, 12, 12)


class Option(QWidget):
    """One of several choices: its mark, its name and explanation, and a word about it. The whole line can be pressed."""

    def __init__(self, strTitle: str, strText: str, fncPicked: Callable[[], object]) -> None:
        """Puts the parts on one line."""
        super().__init__()
        self.chkMark = Radio(strTitle)
        self.chkMark.setAccessibleDescription(shown(strText))
        self.chkMark.clicked.connect(lambda: fncPicked())
        layWords = QVBoxLayout()
        layWords.setSpacing(1)
        self.lblName = label(strTitle, "name")
        self.lblHelp = label(strText, "soft")
        layWords.addWidget(self.lblName)
        layWords.addWidget(self.lblHelp)
        self.lblWord = label("", "soft")
        self.lblWord.setWordWrap(False)
        layOuter = QHBoxLayout(self)
        layOuter.setSpacing(12)
        layOuter.setContentsMargins(EDGE[0] - 4, *EDGE[1:])
        layOuter.addWidget(self.chkMark, 0, Qt.AlignmentFlag.AlignVCenter)
        layOuter.addLayout(layWords, 1)
        layOuter.addSpacing(12)
        layOuter.addWidget(self.lblWord, 0, Qt.AlignmentFlag.AlignVCenter)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def tell(self, strWord: str, strRole: str = "soft") -> None:
        """Shows a word about the choice, for example that it is in use."""
        self.lblWord.setText(shown(strWord))
        set_role(self.lblWord, strRole)

    def mouseReleaseEvent(self, evtQt: QMouseEvent) -> None:
        """Pressing anywhere on the line picks it."""
        if evtQt.button() == Qt.MouseButton.LeftButton and self.rect().contains(evtQt.position().toPoint()):
            self.chkMark.click()
