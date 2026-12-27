"""A short list of what one part of the app noticed lately, taken from the event log."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from ..core import text
from ..core.events import Event
from .widgets import Empty, Group, Line, button

if TYPE_CHECKING:
    from .window import Window

DAYS = 7
MOST = 12


class Noticed(Group):
    """The newest events of one kind, with a way to all of them."""

    def __init__(self, frmWindow: Window, strFeature: str, fncFits: Callable[[Event], bool], strEmpty: str) -> None:
        """Remembers which events belong here, and which feature notices them."""
        self._btnAll = button("All events", lambda: frmWindow.open("console:Events"))
        super().__init__("Noticed lately", f"In the last {DAYS} days.", self._btnAll)
        self.objEngine, self._strFeature = frmWindow.objEngine, strFeature
        self._fncFits, self._strEmpty = fncFits, strEmpty
        self._varShown: object = None

    def show_news(self) -> None:
        """Fills the list again when something was added."""
        lstEvents = [
            objEvent
            for objEvent in self.objEngine.objHistory.recent(dblSince=time.time() - DAYS * 86400)
            if self._fncFits(objEvent)
        ]
        # While nobody looks, an empty list would sound as if all were well.
        self.setVisible(bool(lstEvents) or self.objEngine.objFeatures.is_on(self._strFeature))
        # The words for the time change too, but once a minute is enough for that.
        varNow = (len(lstEvents), lstEvents[-1].dblAt if lstEvents else 0, int(time.time() // 60))
        if varNow == self._varShown:
            return
        self._varShown = varNow
        self.empty()
        if not lstEvents:
            self.add(Empty("shield-check", self._strEmpty))
        for objEvent in reversed(lstEvents[-MOST:]):
            self.add(Line(objEvent.strTitle, f"{objEvent.strDetail} {text.when(objEvent.dblAt)}.".strip()))
        if len(lstEvents) > MOST:
            self.add(Line(f"{len(lstEvents) - MOST} more", "They are in the event log."))
