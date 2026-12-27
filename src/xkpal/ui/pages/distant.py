"""A server that runs on another computer, reached through Palworld's own control connection."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QLineEdit

from ..forms import Form, Number
from ..widgets import Ask, Card, Line, Page, Section, button, label

if TYPE_CHECKING:
    from ..window import Window

CONNECT_HELP = (
    "On the server, set an admin password and turn on REST API under World settings, Network. "
    "Use this at home or over a VPN. The connection is not encrypted, so never open it to the internet."
)


class Connect(Form):
    """The address and password of the other computer."""

    def __init__(self, window: Window) -> None:
        super().__init__(window.bridge)
        self.window_, self.engine = window, window.engine
        server = self.engine.settings.server
        self.address = QLineEdit(server.address)
        self.address.setPlaceholderText("192.168.1.20")
        self.address.setMaxLength(253)
        self.address.setMinimumWidth(280)
        self.add(Line("Address", "", self.address))
        self.port = Number()
        self.port.setRange(1, 65535)
        self.port.setValue(server.control_port)
        self.add(Line("REST API port", "", self.port))
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.password.setMinimumWidth(280)
        self.password.returnPressed.connect(self._connect)
        self.add(Line("Admin password", "", self.password))
        self.go = button("Connect", self._connect)
        self.add_row(self.go, 1)

    def _connect(self) -> None:
        address, port, password = self.address.text(), self.port.value(), self.password.text()
        if not address.strip() or not password:
            self.window_.say("Type the address and the admin password first.", "bad")
            return
        self.password.clear()

        def done(info) -> None:
            self.window_.reload()
            self.window_.say(f"Connected to {info.name or 'the server'}.", "good")

        self.window_.bridge.run(lambda: self.engine.use_distant(address, port, password), done)


class Distant(Page):
    def __init__(self, window: Window) -> None:
        super().__init__("Server setup")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        there = Section("Server on another computer", CONNECT_HELP)
        there.add(Connect(window))
        self.add(there)
        limits = Card("What works from here")
        limits.outer.setSpacing(8)
        limits.add(label("You can see players and the map, send messages, save, stop, kick and ban."))
        limits.add(
            label("Starting, updating, backups, mods and world settings have to be done on the computer that runs it.")
        )
        self.add(limits)
        leave = Card("Stop using this server", "The server itself is not changed.")
        leave.add_row(button("Disconnect", self._leave, "danger"), 1)
        self.add(leave)
        self.finish()

    def _leave(self) -> None:
        if Ask.sure(
            self.window_, "Disconnect from this server?", "The saved password is removed.", "Disconnect", danger=True
        ) and self.bridge.attempt(self.engine.leave_distant):
            self.window_.current = "dashboard"
            self.window_.reload()


create = Distant
