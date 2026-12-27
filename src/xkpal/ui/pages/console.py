"""What the server prints, and commands typed to it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QTextCursor
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit

from ...core.engine import Link
from ...core.logs import LogTail
from ..widgets import Page, Section, button, label

if TYPE_CHECKING:
    from ..window import Window

COMMANDS = ("Info", "ShowPlayers", "Broadcast ", "Save", "KickPlayer ", "BanPlayer ", "UnBanPlayer ", "Shutdown ")


class Console(Page):
    WIDTH = 1300

    def __init__(self, window: Window) -> None:
        super().__init__("Console")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        self.top.addWidget(button("Open log folder", self._open))
        self.log = QPlainTextEdit()
        self.log.setObjectName("log")
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(3000)
        self.log.setMinimumHeight(260)
        self.log.setAccessibleName("Server log")
        self.log.setPlaceholderText("What the server prints appears here while it runs.")
        # Takes all the room the window has.
        self.body.addWidget(self.log, 1)

        typed = Section("Commands")
        self.line = QLineEdit()
        self.line.setPlaceholderText("ShowPlayers")
        self.line.setAccessibleName("Command")
        self.line.setMaxLength(1000)
        self.line.returnPressed.connect(self._send)
        from PySide6.QtWidgets import QCompleter

        helper = QCompleter([name.strip() for name in COMMANDS], self.line)
        helper.setCaseSensitivity(helper.caseSensitivity().CaseInsensitive)
        self.line.setCompleter(helper)
        self.send = button("Run", self._send)
        typed.add_row(self.line, self.send)
        self.help = label("", "soft")
        typed.add(self.help)
        self.add(typed)
        self._tail = LogTail()
        self._timer = QTimer(self, interval=1000)
        self._timer.timeout.connect(self._read)
        self.bridge.line.connect(self._line)

    def shown(self) -> None:
        self._timer.start()
        self._read()

    def hidden(self) -> None:
        self._timer.stop()

    def _open(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.engine.paths.logs)))

    def _line(self, text: str) -> None:
        self._show([text])

    def _read(self) -> None:
        process = self.engine.process
        fresh, lines = self._tail.read(process.log_file if process else None)
        if fresh:
            self.log.clear()
        if lines:
            self._show(lines)

    def _show(self, lines: list[str]) -> None:
        bar = self.log.verticalScrollBar()
        follow = bar.value() >= bar.maximum() - 4
        self.log.appendPlainText("\n".join(lines))
        if follow:
            self.log.moveCursor(QTextCursor.MoveOperation.End)
            bar.setValue(bar.maximum())

    def refresh(self) -> None:
        world = self.engine.world
        on = world is not None and world.raw().get("RCONEnabled", "").strip().lower() == "true"
        ready = on and self.window_.latest.link is Link.READY
        self.line.setEnabled(ready)
        self.send.setEnabled(ready)
        if not on:
            self.help.setText("Typed commands need RCON. Turn it on under World settings, Network, then restart the server.")
        elif not ready:
            self.help.setText("Commands work while the server is running.")
        else:
            self.help.setText("PalDefender adds more commands. Its website lists them.")

    def _send(self) -> None:
        command = self.line.text().strip()
        if not command:
            return
        self.line.clear()

        def answer(words: str) -> None:
            self._show([f"> {command}", words.rstrip() or "Done."])

        self.bridge.run(lambda: self.engine.run_command(command), answer)


create = Console
