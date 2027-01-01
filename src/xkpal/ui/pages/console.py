"""What the server prints, commands typed to it, the app's own event log, the crashes, and the report of each month."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit

from ...core.engine import Link
from ...core.language import shown
from ...core.logs import LogTail
from ..crashes import Crashes
from ..eventlog import EventLog
from ..links import show_place
from ..onlinereport import OnlineReport
from ..widgets import Card, Page, Pane, Panes, button, label

if TYPE_CHECKING:
    from ..window import Window

TABS = ("Server", "Events", "Crashes", "Report")
COMMANDS = ("Info", "ShowPlayers", "Broadcast ", "Save", "KickPlayer ", "BanPlayer ", "UnBanPlayer ", "Shutdown ")


class Console(Page):
    """The page that shows what the server says and takes commands."""

    WIDTH = 1300

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Console")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.wgtTabs = self.add_tabs(TABS)
        # Takes all the room the window has.
        self.layBody.addWidget(Panes(self.wgtTabs, (self._server, self._events, self._crashes, self._report)), 1)
        self.wgtTabs.sigChosen.connect(lambda _intIndex: self.refresh())
        self._objTail = LogTail()
        self._tmrWait = QTimer(self, interval=1000)
        self._tmrWait.timeout.connect(self._read)
        # Another program may keep the server's words. It is asked less often, because asking takes a moment.
        self._tmrFetch = QTimer(self, interval=4000)
        self._tmrFetch.timeout.connect(self._fetch)
        self._blnFetching = False
        self.objBridge.sigLine.connect(self._line)

    def _server(self, wgtPane: Pane) -> None:
        """What the server prints, with a line to type commands."""
        self.txtLog = QPlainTextEdit()
        self.txtLog.setObjectName("log")
        self.txtLog.setReadOnly(True)
        self.txtLog.setMaximumBlockCount(3000)
        self.txtLog.setMinimumHeight(260)
        self.txtLog.setAccessibleName(shown("Server log"))
        self.txtLog.setPlaceholderText(shown("What the server prints appears here while it runs."))
        wgtPane.layColumn.addWidget(self.txtLog, 1000)

        wgtTyped = Card("Commands", wgtSide=button("Open log folder", self._open))
        self.txtLine = QLineEdit()
        self.txtLine.setPlaceholderText(shown("ShowPlayers"))
        self.txtLine.setAccessibleName(shown("Command"))
        self.txtLine.setMaxLength(1000)
        self.txtLine.returnPressed.connect(self._send)
        from PySide6.QtWidgets import QCompleter

        objHelper = QCompleter([strName.strip() for strName in COMMANDS], self.txtLine)
        objHelper.setCaseSensitivity(objHelper.caseSensitivity().CaseInsensitive)
        self.txtLine.setCompleter(objHelper)
        self.btnSend = button("Run", self._send)
        wgtTyped.add_row(self.txtLine, self.btnSend)
        self.lblHelp = label("", "soft")
        wgtTyped.add(self.lblHelp)
        wgtPane.layColumn.addWidget(wgtTyped)

    def _events(self, wgtPane: Pane) -> None:
        """Everything the app wrote down."""
        self.pnlEvents = EventLog(self.frmWindow)
        wgtPane.layColumn.addWidget(self.pnlEvents)

    def _crashes(self, wgtPane: Pane) -> None:
        """Why the server crashed."""
        self.pnlCrashes = Crashes(self.frmWindow)
        wgtPane.layColumn.addWidget(self.pnlCrashes)

    def _report(self, wgtPane: Pane) -> None:
        """The time online of each month."""
        self.pnlReport = OnlineReport(self.frmWindow)
        wgtPane.layColumn.addWidget(self.pnlReport)

    def show_detail(self, strName: str) -> None:
        """Opens the tab with this name."""
        self.wgtTabs.pick(TABS.index(strName) if strName in TABS else 0)

    def shown(self) -> None:
        """The page is seen: reads the log every second."""
        self.pnlEvents.look_after()
        self._tmrWait.start()
        self._tmrFetch.start()
        self._fetch()
        self._read()

    def hidden(self) -> None:
        """The page is hidden: stops reading."""
        self._tmrWait.stop()
        self._tmrFetch.stop()

    def _fetch(self) -> None:
        """Has the newest lines brought here when the server does not write them into a file itself."""
        objProcess = self.objEngine.objProcess
        if objProcess is None or self._blnFetching or not objProcess.blnKept:
            return

        def ended() -> None:
            """The next question may be asked."""
            self._blnFetching = False

        self._blnFetching = True
        self.objBridge.run(objProcess.freshen_log, fncEnded=ended)

    def _open(self) -> None:
        """Opens the folder with the logs."""
        show_place(self.objEngine.objPaths.logs)

    def _line(self, strText: str) -> None:
        """Shows one line."""
        self._show([strText])

    def _read(self) -> None:
        """Shows what is new in the log."""
        objProcess = self.objEngine.objProcess
        blnFresh, lstLines = self._objTail.read(objProcess.pthLogFile if objProcess else None)
        if blnFresh:
            self.txtLog.clear()
        if lstLines:
            self._show(lstLines)

    def _show(self, lstLines: list[str]) -> None:
        """Adds lines and follows the end, unless the user scrolled back."""
        barBar = self.txtLog.verticalScrollBar()
        blnFollow = barBar.value() >= barBar.maximum() - 4
        self.txtLog.appendPlainText("\n".join(lstLines))
        if blnFollow:
            self.txtLog.moveCursor(QTextCursor.MoveOperation.End)
            barBar.setValue(barBar.maximum())

    def refresh(self) -> None:
        """Lets commands be typed only when the server takes them, and shows new events."""
        if self.wgtTabs.current == 1:
            self.pnlEvents.show_events()
        elif self.wgtTabs.current == 2:
            self.pnlCrashes.show_cases()
        elif self.wgtTabs.current == 3:
            self.pnlReport.show_report()
        objWorld = self.objEngine.objWorld
        blnOn = objWorld is not None and objWorld.raw().get("RCONEnabled", "").strip().lower() == "true"
        blnReady = blnOn and self.frmWindow.objLatest.enmLink is Link.READY
        self.txtLine.setEnabled(blnReady)
        self.btnSend.setEnabled(blnReady)
        if not blnOn:
            self.lblHelp.setText(
                shown("Typed commands need RCON. Turn it on under World settings, Network, then restart the server.")
            )
        elif not blnReady:
            self.lblHelp.setText(shown("Commands work while the server is running."))
        else:
            self.lblHelp.setText("")

    def _send(self) -> None:
        """Sends the typed command."""
        strCommand = self.txtLine.text().strip()
        if not strCommand:
            return
        self.txtLine.clear()

        def answer(strWords: str) -> None:
            """Shows the command with its answer."""
            self._show([f"> {strCommand}", strWords.rstrip() or "Done."])

        self.objBridge.run(lambda: self.objEngine.run_command(strCommand), answer)


create = Console
