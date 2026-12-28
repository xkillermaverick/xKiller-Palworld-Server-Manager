"""The Players page up close: everything about the chosen player, and the hours in which people play."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QHelpEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolTip, QVBoxLayout, QWidget

from ..core import text
from ..core.busyhours import DAYS, HOURS, BusyHours, slot
from ..core.language import Name, shown
from . import theme
from .faces import Face
from .flow import Flow
from .homecards import Fact
from .widgets import Card, Table, button, label

if TYPE_CHECKING:
    from ..core.parts.playerlog import PlayerLog, Visitor
    from ..core.rest import Player
    from .window import Window

NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
# The height of one day in the view of the week, the gap between two hours, and the room under it for the times.
HIGH, GAP, FOOT = 19, 3, 20


class PlayerCard(Card):
    """The chosen player of a list: the badge, a few facts and what can be done. Without one, a hint what to do."""

    def __init__(self, tblList: Table, strHint: str, lstActions: Sequence[QWidget]) -> None:
        """Builds the card for one list."""
        super().__init__()
        self._tblList = tblList
        self.lblHint = label(strHint, "soft")
        self.add(self.lblHint)
        self.wgtAll = QWidget()
        layAll = QVBoxLayout(self.wgtAll)
        layAll.setContentsMargins(0, 2, 0, 2)
        layAll.setSpacing(14)
        self.wgtFace = Face(intSize=56)
        self.lblName, self.lblMore = label("", "reading"), label("", "soft")
        layWords = QVBoxLayout()
        layWords.setSpacing(1)
        layWords.addWidget(self.lblName)
        layWords.addWidget(self.lblMore)
        layTop = QHBoxLayout()
        layTop.setSpacing(16)
        layTop.addWidget(self.wgtFace)
        layTop.addLayout(layWords, 1)
        layAll.addLayout(layTop)
        self.dicFacts = {
            "since": Fact("timer", "Here for"),
            "played": Fact("history", "Played in all"),
            "visits": Fact("calendar", "Visits"),
            "first": Fact("star", "First seen"),
            "ping": Fact("wifi", "Ping"),
            "built": Fact("hammer", "Buildings"),
        }
        layFacts = Flow(None, 12)
        for wgtFact in self.dicFacts.values():
            # All of them the same size, so they stand in straight lines.
            for lblWords in wgtFact.findChildren(QLabel):
                lblWords.setWordWrap(False)
            wgtFact.setFixedSize(176, 40)
            layFacts.addWidget(wgtFact)
        layAll.addLayout(layFacts)
        layActions = Flow(None, 8)
        for wgtAction in lstActions:
            layActions.addWidget(wgtAction)
        layAll.addLayout(layActions)
        self.add(self.wgtAll)
        self.show_player(None, None, None)

    def show_player(self, objPlayer: Player | None, objVisitor: Visitor | None, dblSince: float | None) -> None:
        """Shows a player as they are now, what is remembered about them, or both."""
        objAny = objPlayer or objVisitor
        self.wgtAll.setVisible(objAny is not None)
        blnSome = bool(self._tblList.objModel.lstItems)
        self.lblHint.setVisible(objAny is None)
        self.setVisible(blnSome)
        if objAny is None:
            return
        self.wgtFace.show_player(objAny.strName, objAny.strUserId)
        self.lblName.setText(shown(Name(objAny.strName)))
        strLevel = f"Level {objAny.intLevel}" if objAny.intLevel else "Joining"
        if objPlayer is None and objVisitor is not None:
            strLevel = f"{strLevel}. Last seen: {text.when(objVisitor.dblLastSeen)}"
        self.lblMore.setText(shown(strLevel))
        dicSays: dict[str, str] = {}
        if dblSince is not None:
            dicSays["since"] = text.duration(time.time() - dblSince)
        if objVisitor is not None:
            dicSays |= {
                "played": text.duration(objVisitor.dblSeconds),
                "visits": f"{objVisitor.intVisits:,}",
                "first": text.when(objVisitor.dblFirstSeen),
            }
        if objPlayer is not None:
            dicSays |= {"ping": f"{objPlayer.dblPing:.0f} ms", "built": f"{objPlayer.intBuildings:,}"}
        for strFact, wgtFact in self.dicFacts.items():
            wgtFact.setVisible(strFact in dicSays)
            wgtFact.tell(dicSays.get(strFact, ""))


class Week(QWidget):
    """Every hour of the week as a small field. The more people usually play in it, the stronger its color."""

    def __init__(self) -> None:
        """Starts with a week nobody knows anything about."""
        super().__init__()
        self._lstUsual: list[float | None] = [None] * (DAYS * HOURS)
        self.setFixedHeight(DAYS * HIGH + FOOT)
        self.setAccessibleName(shown("When people play"))

    def fill(self, lstUsual: list[float | None]) -> None:
        """Shows other numbers."""
        if lstUsual != self._lstUsual:
            self._lstUsual = lstUsual
            self.update()

    def _left(self) -> int:
        """Where the hours begin: right of the longest day."""
        objWords = QFontMetrics(theme.body_font(12))
        return max(objWords.horizontalAdvance(shown(strDay)) for strDay in NAMES) + 12

    def _field(self, intDay: int, intHour: int) -> QRectF:
        """The place of one hour."""
        intLeft = self._left()
        dblWide = (self.width() - intLeft) / HOURS
        return QRectF(intLeft + intHour * dblWide, intDay * HIGH, dblWide - GAP, HIGH - GAP)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the days, the hours and the times under them."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        pntCanvas.setFont(theme.body_font(12))
        intLeft, intNow = self._left(), slot(time.time())
        dblMost = max((varOne for varOne in self._lstUsual if varOne), default=1.0)
        for intDay, strDay in enumerate(NAMES):
            pntCanvas.setPen(theme.color("soft"))
            recDay = QRectF(0, intDay * HIGH, intLeft, HIGH - GAP)
            pntCanvas.drawText(recDay, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, shown(strDay))
            for intHour in range(HOURS):
                varUsual = self._lstUsual[intDay * HOURS + intHour]
                blnNow = intDay * HOURS + intHour == intNow
                pntCanvas.setPen(QPen(theme.color("text"), 1.5) if blnNow else Qt.PenStyle.NoPen)
                shpColor = QColor(theme.color("accent"))
                # An hour with somebody in it can always be told from an empty one.
                shpColor.setAlphaF(0.22 + 0.78 * varUsual / dblMost if varUsual else 0.0)
                recField = self._field(intDay, intHour)
                if varUsual is not None:
                    pntCanvas.setBrush(theme.color("raised"))
                    pntCanvas.drawRoundedRect(recField, 3, 3)
                else:
                    shpColor = QColor(theme.color("raised"))
                    shpColor.setAlphaF(0.35)
                pntCanvas.setBrush(shpColor)
                pntCanvas.drawRoundedRect(recField, 3, 3)
        pntCanvas.setPen(theme.color("soft"))
        for intHour in range(0, HOURS, 3 if self.width() > 620 else 6):
            recField = self._field(DAYS, intHour)
            pntCanvas.drawText(QRectF(recField.x(), DAYS * HIGH, 60, FOOT), Qt.AlignmentFlag.AlignVCenter, at(intHour))

    def event(self, evtQt: QEvent) -> bool:
        """Says how many people there usually are in the hour under the mouse."""
        if isinstance(evtQt, QHelpEvent) and evtQt.type() == QEvent.Type.ToolTip:
            intDay, dblWide = evtQt.pos().y() // HIGH, (self.width() - self._left()) / HOURS
            intHour = int((evtQt.pos().x() - self._left()) // dblWide)
            if 0 <= intDay < DAYS and 0 <= intHour < HOURS:
                varUsual = self._lstUsual[intDay * HOURS + intHour]
                strMany = "Not known yet" if varUsual is None else f"Usually {varUsual:.1f} players"
                QToolTip.showText(evtQt.globalPos(), f"{shown(NAMES[intDay])}, {at(intHour)}\n{shown(strMany)}", self)
            else:
                QToolTip.hideText()
            return True
        return super().event(evtQt)


def at(intHour: int) -> str:
    """An hour as a time of day, such as 3 AM."""
    return text.clock(datetime(2024, 1, 1, intHour)).replace(":00", "")


class Habits(Card):
    """The week with its busy hours, and the quietest one to restart in."""

    def __init__(self, frmWindow: Window, fncRestart: Callable[[int], None]) -> None:
        """Builds the card. ``fncRestart`` is told the hour when the user wants the restart moved there."""
        self.btnQuiet = button("Restart then", self._press)
        super().__init__("When people play", wgtSide=self.btnQuiet)
        self._objEngine, self._fncRestart = frmWindow.objEngine, fncRestart
        self._intQuiet: int | None = None
        self.lblSays = label("", "soft")
        self.add(self.lblSays)
        self.layOuter.addSpacing(6)
        self.wgtWeek = Week()
        self.add(self.wgtWeek)

    def _press(self) -> None:
        """Moves the restart to the quiet hour."""
        if self._intQuiet is not None:
            self._fncRestart(self._intQuiet)

    def refresh(self, objLog: PlayerLog | None) -> None:
        """Shows what is known by now. Nothing at all is not worth a card."""
        objHours: BusyHours | None = getattr(objLog, "objHours", None)
        lstUsual = objHours.usual() if objHours is not None else []
        self.setVisible(any(varOne is not None for varOne in lstUsual))
        if objHours is None or self.isHidden():
            return
        self.wgtWeek.fill(lstUsual)
        self._intQuiet = objHours.quiet()
        if self._intQuiet is None:
            self.btnQuiet.hide()
            self.lblSays.setText(shown("It fills up while the server runs."))
            return
        self.lblSays.setText(shown(f"The quietest time is around {at(self._intQuiet)}."))
        objRestart, dicFeatures = self._objEngine.settings.objRestart, self._objEngine.settings.dicFeatures
        blnThere = objRestart.strMode == "daily" and objRestart.lstTimes == [f"{self._intQuiet:02}:00"]
        self.btnQuiet.setVisible(not (blnThere and dicFeatures.get("scheduled_restart")))
