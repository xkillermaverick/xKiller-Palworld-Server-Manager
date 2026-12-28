"""The tab for what is where: the order of the pages and of the cards, what is hidden, and own names."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ...core import arrangement
from ...core.language import shown
from ..pages import HUBS
from ..widgets import Ask, Line, Switch, Tile
from .controls import Glyph, LookForm
from .desk import Desk

_CARD_ICONS = {
    "numbers": ("gauge", "blue"),
    "plans": ("calendar-clock", "purple"),
    "players": ("users", "green"),
    "events": ("history", "orange"),
    "message": ("megaphone", "pink"),
    "address": ("globe", "teal"),
}


class _Order(LookForm):
    """A list in which everything can be moved, and most of it hidden."""

    # The settings that hold the order and what is hidden.
    ORDER, AWAY = "", ""

    def __init__(self, objDesk: Desk, strTitle: str) -> None:
        """Shows the list."""
        super().__init__(objDesk, strTitle)
        self._lstSeen: list[tuple[str, str, bool]] = []
        self._dicMoves: dict[tuple[str, int], Glyph] = {}
        self.follows(self._show)

    def _all(self) -> list[str]:
        """Everything in the order of now, with what is hidden."""
        raise NotImplementedError

    def _badge(self, strId: str) -> tuple[str, str]:
        """The icon and its color."""
        raise NotImplementedError

    def _name(self, strId: str) -> str:
        """What it is called."""
        raise NotImplementedError

    def _more(self, _strId: str) -> list[QWidget]:
        """Further buttons for one line."""
        return []

    def _show(self) -> None:
        """Builds the list again when something in it changed."""
        lstAway = getattr(self.objDesk.options, self.AWAY)
        lstNow = [(strId, str(self._name(strId)), strId not in lstAway) for strId in self._all()]
        if lstNow == self._lstSeen:
            return
        self._lstSeen = lstNow
        self.empty()
        self._dicMoves = {}
        for intIndex, (strId, strName, blnShown) in enumerate(lstNow):
            wgtEnd = QWidget()
            layEnd = QHBoxLayout(wgtEnd)
            layEnd.setContentsMargins(0, 0, 0, 0)
            layEnd.setSpacing(2)
            for wgtMore in self._more(strId):
                layEnd.addWidget(wgtMore)
            for strIcon, strWords, intStep in (("arrow-up", "Move up", -1), ("arrow-down", "Move down", 1)):
                btnMove = Glyph(strIcon, strWords, self._mover(strId, intStep))
                btnMove.setAccessibleName(f"{shown(strWords)}: {shown(strName)}")
                btnMove.setEnabled(0 <= intIndex + intStep < len(lstNow))
                self._dicMoves[strId, intStep] = btnMove
                layEnd.addWidget(btnMove)
            layEnd.addSpacing(8)
            chkShown = Switch(strName, blnShown or strId in arrangement.FIXED)
            chkShown.setEnabled(strId not in arrangement.FIXED)
            chkShown.toggled.connect(lambda blnOn, strId=strId: self._put(strId, blnOn))
            layEnd.addWidget(chkShown)
            self.add(Line(self._name(strId), "", wgtEnd, wgtLead=Tile(*self._badge(strId))))

    def _mover(self, strId: str, intStep: int) -> Callable[[], None]:
        """What a press on an arrow does."""
        return lambda: self._move(strId, intStep)

    def _move(self, strId: str, intStep: int) -> None:
        """Moves one up or down. The same arrow stays in hand, so several steps need no search for it."""
        lstOrder = self._all()
        intFrom = lstOrder.index(strId)
        lstOrder.insert(intFrom + intStep, lstOrder.pop(intFrom))

        def carry() -> None:
            """Moves it, once the press on the arrow is over: the arrow is made again."""
            self.objDesk.arrange(f"{self.ORDER}.{strId}", **{self.ORDER: lstOrder})
            btnSame = self._dicMoves.get((strId, intStep))
            if btnSame is not None:
                (btnSame if btnSame.isEnabled() else self._dicMoves[strId, -intStep]).setFocus()

        QTimer.singleShot(0, self, carry)

    def _put(self, strId: str, blnOn: bool) -> None:
        """Shows or hides one."""
        lstAway = [strOne for strOne in getattr(self.objDesk.options, self.AWAY) if strOne != strId]
        lstNew = lstAway if blnOn else [*lstAway, strId]
        QTimer.singleShot(0, self, lambda: self.objDesk.arrange(f"{self.AWAY}.{strId}", **{self.AWAY: lstNew}))


class PageOrder(_Order):
    """The list at the side."""

    ORDER, AWAY = "lstPages", "lstPagesAway"

    def _all(self) -> list[str]:
        """Every page in the order of now."""
        return arrangement.pages(self.objDesk.options, blnAll=True)

    def _badge(self, strId: str) -> tuple[str, str]:
        """The icon of the page."""
        return HUBS[strId]

    def _name(self, strId: str) -> str:
        """The user's own name for it, or the usual one."""
        return arrangement.name(self.objDesk.options, strId)

    def _more(self, strId: str) -> list[QWidget]:
        """A page can have another name."""
        return [Glyph("pencil", "Rename", lambda: self._rename(strId))]

    def _rename(self, strId: str) -> None:
        """Asks for another name. An empty one brings the usual name back."""
        dicNames = self.objDesk.options.dicPageNames
        strNew = Ask.words(self.objDesk.frmWindow, "Rename", "", "Rename", dicNames.get(strId, ""), arrangement.PAGES[strId])
        if strNew is None:
            return
        dicKept = {strOne: strName for strOne, strName in dicNames.items() if strOne != strId}
        if strNew := arrangement.words(strNew):
            dicKept[strId] = strNew
        QTimer.singleShot(0, self, lambda: self.objDesk.arrange("names", dicPageNames=dicKept))


class CardOrder(_Order):
    """The cards on the dashboard."""

    ORDER, AWAY = "lstCards", "lstCardsAway"

    def _all(self) -> list[str]:
        """Every card in the order of now."""
        return arrangement.cards(self.objDesk.options, blnAll=True)

    def _badge(self, strId: str) -> tuple[str, str]:
        """The icon of the card."""
        return _CARD_ICONS[strId]

    def _name(self, strId: str) -> str:
        """What the card is called."""
        return arrangement.CARDS[strId]
