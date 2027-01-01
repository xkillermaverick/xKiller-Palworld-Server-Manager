"""The app's own event log: everything that happened, who asked for it, and a way to keep it as a file."""

from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import QFileDialog, QLineEdit

from ..core import text
from ..core.eventfile import changed, witnessed, written
from ..core.eventlook import bring, origin, own
from ..core.events import Event, Kind, Level, save_as
from ..core.files import write_atomic
from ..core.language import shown
from .forms import Choice, Form, Line
from .links import show_place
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
            {
                *(Kind.STARTED, Kind.STOPPED, Kind.RESTARTING, Kind.PAUSED, Kind.CRASHED, Kind.CRASH_REASON),
                *(Kind.GAVE_UP, Kind.MEMORY_HIGH),
            }
        ),
    ),
    ("Updates", frozenset({Kind.UPDATED, Kind.UPDATE_AVAILABLE, Kind.APP_UPDATE})),
    ("Backups", frozenset({Kind.BACKUP_DONE, Kind.BACKUP_FAILED, Kind.RESTORED, Kind.SAVE_STALLED})),
    (
        "Players",
        frozenset({Kind.PLAYER_JOINED, Kind.PLAYER_LEFT, Kind.PLAYER_MILESTONE, Kind.PLAYER_MODERATED, Kind.PLAYER_RULE}),
    ),
    ("Protection", frozenset({Kind.WATCH, Kind.THREAT, Kind.PLAYER_RULE, Kind.PLAYER_MODERATED})),
    ("Commands", frozenset({Kind.COMMAND, Kind.CHAT})),
    ("Settings and people", frozenset({Kind.SETTING, Kind.PERSON, Kind.SIGN_IN, Kind.QUESTION})),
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
        for cboFilter, strName in ((self.cboKind, "Event type"), (self.cboDays, "Time")):
            cboFilter.setAccessibleName(shown(strName))
            # It may get narrower than its longest choice, so that a small window has room for all of them.
            cboFilter.setMinimumWidth(110)
            cboFilter.currentIndexChanged.connect(lambda _intIndex: self.show_events())
        layTop = row(
            self.txtFind,
            self.cboKind,
            self.cboDays,
            button("Open as text", self._open),
            button("Export", self._save),
            intSpacing=8,
        )
        layTop.setStretch(0, 1)
        self.layColumn.addLayout(layTop)
        self.tblEvents = Table(
            [
                ("Event", self._words, lambda objEvent: objEvent.strTitle.casefold()),
                ("Requested by", lambda objEvent: objEvent.strBy or "The app", None),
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
        self.lblChanged = label("", "bad")
        self.lblChanged.setVisible(False)
        self.layColumn.addWidget(self.lblChanged)
        pnlText = Form(frmWindow.objBridge)
        objOptions = self.objEngine.settings.objInterface
        pnlText.switch(
            "Keep as files",
            "One for each month. A seal under every day shows if somebody changed it.",
            objOptions,
            "blnEventFile",
        )
        self.cboDesign = pnlText.choice(
            "Design",
            "",
            objOptions,
            "strEventDesign",
            [(strId, self._called(dicOne)) for strId, dicOne in self.objEngine.event_designs.items()],
            lambda _varValue: frmWindow.objBridge.run(self.objEngine.objEventFile.draw_all),
        )
        pnlText.add(Line("Another design", "", button("From a file", self._bring)))
        self.txtSeal = QLineEdit()
        self.txtSeal.setAccessibleName(shown("Seal from an alert"))
        self.txtSeal.editingFinished.connect(self._compare)
        strHelp = "Discord and email alerts carry one. It shows if the log was written anew since then."
        pnlText.add(Line("Seal from an alert", strHelp, self.txtSeal))
        self.lblSeal = label("", "soft")
        self.lblSeal.setVisible(False)
        pnlText.add(self.lblSeal, blnJoined=True)
        self.layColumn.addWidget(pnlText)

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

    def look_after(self) -> None:
        """Says when a text file is no longer as the app wrote it."""

        def show(lstWrong: list[str]) -> None:
            """The days that do not fit their seal."""
            self.lblChanged.setVisible(bool(lstWrong))
            self.lblChanged.setText(shown(f"Changed afterwards: {', '.join(lstWrong[:5])}"))

        self.frmWindow.objBridge.run(lambda: changed(self.objEngine.objPaths.event_files), show)

    def _compare(self) -> None:
        """Looks for a seal that was kept in another place."""
        # People may copy the word before it too.
        strSeal = (self.txtSeal.text().split() or [""])[-1]
        self.lblSeal.setVisible(bool(strSeal))

        def show(dblUntil: float | None) -> None:
            """Says how far the log is as it was."""
            strWords = "This seal is not in the log. It was written anew, or it is from another computer."
            if dblUntil is not None:
                strWords = f"Unchanged up to {text.when(dblUntil, blnInside=True)}."
            self.lblSeal.setText(shown(strWords))

        if strSeal:
            self.frmWindow.objBridge.run(lambda: witnessed(self.objEngine.objPaths.event_files, strSeal), show)

    def _called(self, dicDesign: dict[str, Any]) -> str:
        """The name of a design, and where it is from."""
        return f"{shown(dicDesign['name'])} · {shown(origin(dicDesign, own(self.objEngine.objPaths.event_designs)))}"

    def _bring(self) -> None:
        """Adds a design from a file, and uses it."""
        strPath, _ = QFileDialog.getOpenFileName(self.frmWindow, shown("From a file"), "", "JSON (*.json)")
        if strPath:
            pthOwn = self.objEngine.objPaths.event_designs
            self.frmWindow.objBridge.run(lambda: bring(Path(strPath), pthOwn), self._brought)

    def _brought(self, lstNew: list[dict[str, Any]]) -> None:
        """Puts the new designs into the list and chooses the first of them."""
        for dicOne in lstNew:
            if self.cboDesign.findData(dicOne["id"]) < 0:
                self.cboDesign.addItem(self._called(dicOne), dicOne["id"])
        intAt = self.cboDesign.findData(lstNew[0]["id"])
        if intAt == self.cboDesign.currentIndex():
            self.frmWindow.objBridge.run(self.objEngine.objEventFile.draw_all)
        self.cboDesign.setCurrentIndex(intAt)

    def _open(self) -> None:
        """Opens the newest text file, or their folder while there is none."""
        pthFolder = self.objEngine.objPaths.event_files
        lstFiles = sorted(pthFolder.glob("????-??.log"))
        show_place(lstFiles[-1] if lstFiles else self.objEngine.objPaths.logs)

    def _save(self) -> None:
        """Keeps the events that are shown as a table for a spreadsheet or as a text."""
        strPath, _ = QFileDialog.getSaveFileName(
            self.frmWindow, shown("Export events"), "Palworld events.csv", "Table (*.csv);;Text (*.txt)"
        )
        if strPath:
            lstEvents, pthTarget = self._chosen(), Path(strPath)

            def keep() -> None:
                """Writes the kind of file that its name asks for."""
                if pthTarget.suffix.lower() == ".txt":
                    write_atomic(
                        pthTarget,
                        written(lstEvents[::-1], self.objEngine.server_name, self.objEngine.event_design).encode("utf-8"),
                    )
                else:
                    save_as(lstEvents, pthTarget)

            self.frmWindow.objBridge.run(keep, strSaid="Events saved.")
