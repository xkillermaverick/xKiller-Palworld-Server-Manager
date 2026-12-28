"""The controls for the look: sliders with their number, round buttons with an icon, and rows that follow the look."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QRectF, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPaintEvent, QPen, QShowEvent
from PySide6.QtWidgets import QAbstractButton, QHBoxLayout, QSlider, QWidget

from ...core.language import shown
from ...core.skin import BY_KEY, CAPSULE
from .. import theme
from ..focus import framed
from ..forms import Choice, Form, NoWheel
from ..widgets import Line, Switch, Tabs, label

if TYPE_CHECKING:
    from .desk import Desk

# A corner this round looks the same as one that is as round as it gets.
_ROUND = 24


class Glyph(QAbstractButton):
    """A round button with only an icon. Its name is read out, and shown under the mouse."""

    def __init__(self, strIcon: str, strName: str, fncAction: Callable[[], object], intSize: int = 32) -> None:
        """Remembers the icon and what to do."""
        super().__init__()
        self._strIcon, self._intSize = strIcon, intSize
        self.setFixedSize(intSize, intSize)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAccessibleName(shown(strName))
        self.setToolTip(shown(strName))
        self.clicked.connect(lambda: fncAction())

    def sizeHint(self) -> QSize:
        """Room for the round ground."""
        return QSize(self._intSize, self._intSize)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the icon, on a ground under the mouse and with a ring for the keyboard."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        blnOver = self.isEnabled() and (self.underMouse() or self.isDown())
        pntCanvas.setPen(QPen(theme.color("ink"), 2) if framed(self) else Qt.PenStyle.NoPen)
        pntCanvas.setBrush(theme.color("hover" if self.isDown() else "raised") if blnOver else Qt.BrushStyle.NoBrush)
        pntCanvas.drawEllipse(QRectF(self.rect()).adjusted(1, 1, -1, -1))
        intEdge = (self._intSize - 18) // 2
        pntCanvas.setOpacity(1.0 if self.isEnabled() else 0.35)
        pntCanvas.drawPixmap(intEdge, intEdge, theme.icon(self._strIcon, "text", 18, self.devicePixelRatioF()))


class Track(NoWheel, QSlider):
    """The slider itself. The wheel moves the page and not the slider, unless it was clicked before."""


class Slide(QWidget):
    """A slider with its number beside it."""

    sigMoved = Signal(int)

    def __init__(self, strName: str, intLeast: int, intMost: int, strUnit: str = "") -> None:
        """Prepares the way from the least to the most."""
        super().__init__()
        self._strUnit = strUnit
        self.wgtWay = Track(Qt.Orientation.Horizontal)
        self.wgtWay.setRange(intLeast, intMost)
        self.wgtWay.setPageStep(max(1, (intMost - intLeast) // 8))
        self.wgtWay.setAccessibleName(shown(strName))
        self.wgtWay.setMinimumWidth(120)
        self.lblNumber = label("", "soft", blnWrap=False)
        self.lblNumber.setMinimumWidth(52)
        self.lblNumber.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layRow = QHBoxLayout(self)
        layRow.setContentsMargins(0, 0, 0, 0)
        layRow.setSpacing(12)
        layRow.addWidget(self.wgtWay, 1)
        layRow.addWidget(self.lblNumber)
        self.setFocusProxy(self.wgtWay)
        self.setMinimumWidth(200)
        self.setMaximumWidth(320)
        self.wgtWay.valueChanged.connect(self._moved)

    def sizeHint(self) -> QSize:
        """A way long enough to hit every number."""
        return QSize(320, super().sizeHint().height())

    def _moved(self, intValue: int) -> None:
        """Shows the new number and passes it on."""
        self._write(intValue)
        self.sigMoved.emit(intValue)

    def _write(self, intValue: int) -> None:
        """Writes the number, in words when it stands for something."""
        self.lblNumber.setText(f"{intValue}{self._strUnit}")

    def show_value(self, intValue: int) -> None:
        """Moves to a number without passing it on."""
        with QSignalBlocker(self.wgtWay):
            self.wgtWay.setValue(intValue)
        self._write(self.wgtWay.value())


class RoundSlide(Slide):
    """A slider for corners that ends at completely round."""

    def __init__(self, strName: str) -> None:
        """One step more than the last number stands for round."""
        super().__init__(strName, 0, _ROUND + 1)

    def _moved(self, intValue: int) -> None:
        """Passes on the number the look uses for round."""
        self._write(intValue)
        self.sigMoved.emit(CAPSULE if intValue > _ROUND else intValue)

    def _write(self, intValue: int) -> None:
        """The last step has a word instead of a number."""
        self.lblNumber.setText(shown("Round") if intValue > _ROUND else str(intValue))


class LookForm(Form):
    """Rows for the choices in ``core/skin.py``. They follow when the look changes in another way."""

    def __init__(self, objDesk: Desk, strTitle: str = "", strText: str = "") -> None:
        """Starts without rows."""
        super().__init__(objDesk.objBridge, strTitle, strText)
        self.objDesk = objDesk
        self._lstFollow: list[Callable[[], None]] = []
        self._blnBehind = False
        objDesk.sigChanged.connect(self.follow)

    def follow(self) -> None:
        """Shows the choices of now. In a tab that is not open that waits until somebody looks."""
        self._blnBehind = not self.isVisible()
        if not self._blnBehind:
            for fncOne in self._lstFollow:
                fncOne()

    def showEvent(self, evtQt: QShowEvent) -> None:
        """Catches up with what changed in another tab."""
        super().showEvent(evtQt)
        if self._blnBehind:
            self.follow()

    def follows(self, fncShow: Callable[[], None]) -> None:
        """Runs something now and after every change."""
        self._lstFollow.append(fncShow)
        fncShow()

    def slide(self, strKey: str, strUnit: str = "") -> Slide:
        """Adds a slider for a number."""
        objPart = BY_KEY[strKey]
        blnRound = objPart.intMost == CAPSULE
        wgtSlide = RoundSlide(objPart.strName) if blnRound else Slide(objPart.strName, 0, objPart.intMost, strUnit)
        wgtSlide.sigMoved.connect(lambda intValue: self.objDesk.choose(strKey, intValue, blnSoon=True))
        self.add(Line(objPart.strName, "", wgtSlide))
        self.follows(lambda: wgtSlide.show_value(self.objDesk.value(strKey)))
        return wgtSlide

    def toggle(self, strKey: str, strText: str = "") -> Switch:
        """Adds a switch for a yes or no."""
        chkItem = Switch(BY_KEY[strKey].strName)
        chkItem.toggled.connect(lambda blnOn: self.objDesk.choose(strKey, blnOn))
        self.add(Line(BY_KEY[strKey].strName, strText, chkItem))

        def show() -> None:
            """Shows how it stands."""
            if chkItem.isChecked() != self.objDesk.value(strKey):
                with QSignalBlocker(chkItem):
                    chkItem.setChecked(self.objDesk.value(strKey))
                chkItem.dblPlace = 1.0 if chkItem.isChecked() else 0.0

        self.follows(show)
        return chkItem

    def segments(self, strKey: str) -> Tabs:
        """Adds two or three choices beside each other."""
        lstValues = [strValue for strValue, _strWords in BY_KEY[strKey].tupChoices]
        wgtTabs = Tabs([strWords for _strValue, strWords in BY_KEY[strKey].tupChoices])
        wgtTabs.setAccessibleName(shown(BY_KEY[strKey].strName))
        wgtTabs.sigChosen.connect(lambda intIndex: self.objDesk.choose(strKey, lstValues[intIndex]))
        self.add(Line(BY_KEY[strKey].strName, "", wgtTabs))

        def show() -> None:
            """Marks the one in use."""
            with QSignalBlocker(wgtTabs):
                wgtTabs.pick(lstValues.index(self.objDesk.value(strKey)))

        self.follows(show)
        return wgtTabs

    def pick(self, strKey: str) -> Choice:
        """Adds a drop-down list for more choices than fit beside each other."""
        cboItem = self._list(BY_KEY[strKey].tupChoices)
        cboItem.currentIndexChanged.connect(lambda _intIndex: self.objDesk.choose(strKey, cboItem.currentData()))
        self.add(Line(BY_KEY[strKey].strName, "", cboItem))

        def show() -> None:
            """Shows the one in use."""
            with QSignalBlocker(cboItem):
                cboItem.setCurrentIndex(max(0, cboItem.findData(self.objDesk.value(strKey))))

        self.follows(show)
        return cboItem

    @staticmethod
    def _list(tupChoices: Sequence[tuple[Any, str]]) -> Choice:
        """A drop-down list with these choices."""
        cboItem = Choice()
        cboItem.setMinimumWidth(180)
        for varValue, strWords in tupChoices:
            cboItem.addItem(shown(strWords), varValue)
        return cboItem
