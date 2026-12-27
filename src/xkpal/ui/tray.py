"""The icon next to the clock."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from .. import APP_NAME
from ..core import text
from ..core.engine import Snapshot, State
from ..core.events import Event, Level
from ..core.paths import asset

if TYPE_CHECKING:
    from .window import Window


class Tray(QSystemTrayIcon):
    def __init__(self, window: Window) -> None:
        super().__init__(QIcon(str(asset("images", "app.ico"))), window)
        self.window = window
        engine, attempt = window.engine, window.bridge.attempt
        self.menu = QMenu()
        self.menu.addAction("Open", window.bring_forward)
        self.menu.addSeparator()
        self.start = self.menu.addAction("Start server", lambda: attempt(engine.start_server))
        self.restart = self.menu.addAction(
            "Restart after a 1 minute warning", lambda: attempt(lambda: engine.restart_server(60))
        )
        self.stop = self.menu.addAction("Stop after a 1 minute warning", lambda: attempt(lambda: engine.stop_server(60)))
        self.back_up = self.menu.addAction("Back up now", lambda: attempt(engine.back_up))
        self.menu.addSeparator()
        self.menu.addAction("Close the app", window.quit)
        self.setContextMenu(self.menu)
        self.setToolTip(APP_NAME)
        self.activated.connect(self._clicked)
        self.messageClicked.connect(window.bring_forward)
        self.ready = QSystemTrayIcon.isSystemTrayAvailable()
        if self.ready:
            self.show()

    def _clicked(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.window.bring_forward()

    def show_snapshot(self, now: Snapshot) -> None:
        idle = now.task is None
        self.start.setVisible(now.state is State.STOPPED)
        self.start.setEnabled(idle)
        distant = self.window.engine.distant
        self.stop.setVisible(now.running)
        self.restart.setVisible(now.running and not distant)
        self.back_up.setVisible(not distant)
        for action in (self.restart, self.stop):
            action.setEnabled(idle)
        self.back_up.setEnabled(idle and now.state is not State.NO_SERVER)
        words = (
            "Asleep"
            if now.asleep
            else "Not answering"
            if now.state is State.AWAY
            else now.state.value.replace("_", " ").capitalize()
        )
        if now.running and now.metrics:
            words += f", {text.count(now.metrics.players, 'player')}"
        self.setToolTip(f"{self.window.server_name()[:60]}\n{words}")

    def tell(self, event: Event) -> None:
        """Only problems are worth an interruption, and only when the window is out of sight."""
        if event.level in (Level.ERROR, Level.WARNING) and self.ready and not self.window.isActiveWindow():
            self.showMessage(event.title, event.detail or APP_NAME, QSystemTrayIcon.MessageIcon.Warning)
