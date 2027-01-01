"""The event log of every server this app knows, in one window."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer

from ..core import text
from ..core.events import Event
from ..core.language import shown
from .widgets import Ask, Group, Line, Search, Switch, Table, label

if TYPE_CHECKING:
    from ..core.parts.servers import Servers
    from .window import Window


class AllEvents(Ask):
    """What happened on all servers, and a switch that sends the alerts of all of them from here."""

    def __init__(self, frmWindow: Window, objPart: Servers) -> None:
        """Asks every server that is there."""
        super().__init__(frmWindow, "Events of all servers", "", "Done")
        self.frmWindow, self.objPart, self._intAsked = frmWindow, objPart, 0
        self.btnBack.hide()
        self.setMinimumSize(820, 620)
        self.txtFind = Search("Search events")
        self.layFields.addWidget(self.txtFind)
        self.tblEvents = Table(
            [
                ("Event", lambda tupOne: self._words(tupOne[1]), lambda tupOne: tupOne[1].strTitle.casefold()),
                ("Server", lambda tupOne: tupOne[0], lambda tupOne: tupOne[0].casefold()),
                ("When", lambda tupOne: text.when(tupOne[1].dblAt), lambda tupOne: tupOne[1].dblAt),
            ],
            "Nothing like that happened.",
            strIcon="clock",
            intHeight=430,
            strName="Events",
        )
        self.layFields.addWidget(self.tblEvents)
        self.lblMore = label("", "soft")
        self.layFields.addWidget(self.lblMore)
        self.tblEvents.sigPicked.connect(self._show_more)
        self.layFields.addStretch(1)
        pnlAlerts = Group("")
        self.chkAlerts = Switch("Alerts of all servers", objPart.objBook.alerts())
        self.chkAlerts.toggled.connect(self._alerts)
        pnlAlerts.add(Line("Alerts of all servers", "Sent from here, to the places under Alerts.", self.chkAlerts))
        self.layFields.addWidget(pnlAlerts)
        self._tmrType = QTimer(self, interval=400, singleShot=True)
        self._tmrType.timeout.connect(self.look)
        self.txtFind.textChanged.connect(lambda _strText: self._tmrType.start())
        self.look()

    @staticmethod
    def _words(objEvent: Event) -> str:
        """An event in one line."""
        return f"{objEvent.strTitle}: {objEvent.strDetail}" if objEvent.strDetail else objEvent.strTitle

    def _show_more(self) -> None:
        """The whole text of the chosen one, because a row cuts long ones off."""
        tupOne = self.tblEvents.current
        self.lblMore.setText(shown(self._words(tupOne[1])) if tupOne is not None else "")

    def _alerts(self, blnOn: bool) -> None:
        """Keeps the switch."""
        self.objPart.objBook.set_alerts(blnOn)

    def look(self) -> None:
        """Asks again. An answer to an older question is not shown."""
        self._intAsked += 1
        intAsked, strFind = self._intAsked, self.txtFind.text()

        def show(lstAll: list[tuple[str, Event]]) -> None:
            """Draws what came."""
            if intAsked == self._intAsked:
                self.tblEvents.fill(lstAll)
                self._show_more()

        self.frmWindow.objBridge.run(lambda: self.objPart.events(strFind), show)
