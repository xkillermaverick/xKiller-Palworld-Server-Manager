"""The app's own event log: everything that happened, who asked for it, and a way to keep it as a file."""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QFileDialog

from ..core import text
from ..core.events import Event, Kind, Level, save_as
from ..core.language import shown
from .forms import Choice
from .widgets import Pane, Search, Table, button, label, row

if TYPE_CHECKING:
    from .window import Window

# What the filter offers, and the kinds of events each choice stands for.
GROUPS: tuple[tuple[str, frozenset[str] | None], ...] = (
    ("Everything", None),
    ("Problems", frozenset()),
    (
        "Server",
        frozenset(
            {Kind.STARTED, Kind.STOPPED, Kind.RESTARTING, Kind.CRASHED, Kind.CRASH_REASON, Kind.GAVE_UP, Kind.MEMORY_HIGH}
        ),
    ),
    ("Updates", frozenset({Kind.UPDATED, Kind.UPDATE_AVAILABLE, Kind.APP_UPDATE})),
    ("Backups and worlds", frozenset({Kind.BACKUP_DONE, Kind.BACKUP_FAILED, Kind.RESTORED, Kind.SAVE_STALLED})),
    ("Players", frozenset({Kind.PLAYER_JOINED, Kind.PLAYER_LEFT, Kind.PLAYER_MODERATED, Kind.PLAYER_RULE})),
    ("Protection", frozenset({Kind.WATCH, Kind.THREAT, Kind.PLAYER_RULE, Kind.PLAYER_MODERATED})),
    ("Commands", frozenset({Kind.COMMAND, Kind.CHAT})),
    ("Settings and people", frozenset({Kind.SETTING, Kind.PERSON, Kind.SIGN_IN})),
)
DAYS = ((1, "Last 24 hours"), (7, "Last 7 days"), (30, "Last 30 days"), (0, "Any time"))


class EventLog(Pane):
    """A list of events that can be searched, narrowed down and saved."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the filters and the list."""
        super().__init__()
        self.frmWindow, self.objEngine = frmWindow, frmWindow.objEngine
        self.txtFind = Search("Search events")
        self.txtFind.textChanged.connect(lambda _strText: self.show_events())
        self.cboKind, self.cboDays = Choice(), Choice()
        for intIndex, (strName, _) in enumerate(GROUPS):
            self.cboKind.addItem(shown(strName), intIndex)
        for intDays, strName in DAYS:
            self.cboDays.addItem(shown(strName), intDays)
        self.cboDays.setCurrentIndex(1)
        for cboFilter, strName in ((self.cboKind, "Kind of event"), (self.cboDays, "Time")):
            cboFilter.setAccessibleName(shown(strName))
            # It may get narrower than its longest choice, so that a small window has room for all of them.
            cboFilter.setMinimumWidth(110)
            cboFilter.currentIndexChanged.connect(lambda _intIndex: self.show_events())
        layTop = row(self.txtFind, self.cboKind, self.cboDays, button("Save as a file", self._save), intSpacing=8)
        layTop.setStretch(0, 1)
        self.layColumn.addLayout(layTop)
        self.tblEvents = Table(
            [
                ("What happened", self._words, lambda objEvent: objEvent.strTitle.casefold()),
                ("Asked for by", lambda objEvent: objEvent.strBy or "The app", None),
                ("When", lambda objEvent: text.when(objEvent.dblAt), lambda objEvent: objEvent.dblAt),
            ],
            "Nothing like that happened.",
            strIcon="clock",
            intHeight=560,
            strName="Events",
        )
        self.layColumn.addWidget(self.tblEvents)
        self.lblMore = label("", "soft")
        self.layColumn.addWidget(self.lblMore)
        self.tblEvents.sigPicked.connect(self._show_more)

    @staticmethod
    def _words(objEvent: Event) -> str:
        """An event in one line."""
        return f"{objEvent.strTitle}: {objEvent.strDetail}" if objEvent.strDetail else objEvent.strTitle

    def _chosen(self) -> list[Event]:
        """The events that fit the filters, newest first."""
        setKinds, intDays = GROUPS[self.cboKind.currentData()][1], self.cboDays.currentData()
        lstEvents = self.objEngine.objHistory.recent(dblSince=time.time() - intDays * 86400 if intDays else 0.0)
        strFind = self.txtFind.text().strip().casefold()
        return [
            objEvent
            for objEvent in reversed(lstEvents)
            if (
                setKinds is None
                or objEvent.strKind in setKinds
                or (not setKinds and objEvent.strLevel in (Level.WARNING, Level.ERROR))
            )
            and (not strFind or strFind in f"{objEvent.strTitle} {objEvent.strDetail} {objEvent.strBy}".casefold())
        ]

    def show_events(self) -> None:
        """Shows the events that fit."""
        self.tblEvents.fill(self._chosen())
        self._show_more()

    def _show_more(self) -> None:
        """Shows the whole text of the chosen event, because a row cuts long ones off."""
        objEvent = self.tblEvents.current
        self.lblMore.setVisible(objEvent is not None)
        if objEvent is not None:
            self.lblMore.setText(shown(f"{text.when(objEvent.dblAt)}. {self._words(objEvent)}"))

    def _save(self) -> None:
        """Keeps the events that are shown as a file for a spreadsheet."""
        strPath, _ = QFileDialog.getSaveFileName(
            self.frmWindow, shown("Save the events"), "Palworld events.csv", "Table (*.csv)"
        )
        if strPath:
            lstEvents = self._chosen()
            self.frmWindow.objBridge.run(lambda: save_as(lstEvents, Path(strPath)), strSaid="Events saved.")
