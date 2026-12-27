"""Remote control from the website, which is off until a product key is entered and allowed."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ..forms import FeatureForm
from ..widgets import EDGE, Ask, Card, Group, Icon, Page, Panel, Section, button, label, row, set_role

if TYPE_CHECKING:
    from ..window import Window


CAN = (
    "See the server's name, version, and whether it is running",
    "See how many people are playing",
    "Start, stop, restart, save, update and back up the server",
    "Send players a message",
)
NEVER = ("Your admin password", "Players' addresses", "Folder names on this computer", "The settings file")


def listed(title: str, icon: str, shade: str, items: tuple[str, ...]) -> QVBoxLayout:
    column = QVBoxLayout()
    column.setSpacing(9)
    column.addWidget(label(title, "name"))
    for words in items:
        line = row(Icon(icon, shade, 17), label(words), spacing=10)
        line.setStretch(1, 1)
        column.addLayout(line)
    column.addStretch(1)
    return column


class Remote(Page):
    def __init__(self, window: Window) -> None:
        super().__init__(
            "Remote control",
            "Everything in this app is free and works without a key. A product key only lets your xKiller Clan account "
            "look after this server from the website.",
        )
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        self.options = self.engine.settings.remote

        self.enter = Group(
            "Connect with a product key", "Get a key from your account on the website. One key is for one computer."
        )
        self.ended = label("", "warn")
        self.enter.add(self.ended)
        self.key = QLineEdit()
        self.key.setPlaceholderText("Product key")
        self.key.setAccessibleName("Product key")
        self.key.setMaxLength(64)
        self.key.textChanged.connect(lambda words: self.go.setEnabled(bool(words.strip())))
        self.key.returnPressed.connect(self._activate)
        self.go = button("Connect", self._activate, "primary")
        self.go.setEnabled(False)
        self.enter.add_row(self.key, self.go, joined=False)
        self.add(self.enter)

        self.form = FeatureForm(self.bridge, "remote", lambda _on: self.refresh())
        self.state = label("")
        self.form.inside.add(self.state)
        self.form.inside.number(
            "Warn players",
            "Used when the website stops, restarts or updates the server.",
            self.options,
            "warn_minutes",
            "minutes before",
            zero="No warning",
        )
        self.add(self.form)

        self.about = Section("What the website can see and do")
        lists = Panel()
        holder = QWidget()
        across = QHBoxLayout(holder)
        across.setSpacing(36)
        across.addLayout(listed("It can", "check", "good", CAN), 3)
        across.addLayout(listed("It never gets", "lock", "soft", NEVER), 2)
        across.setContentsMargins(EDGE[0], EDGE[1] + 2, EDGE[2], EDGE[3] + 4)
        lists.add(holder)
        self.about.outer.addSpacing(6)
        self.about.add(lists)
        self.add(self.about)
        self.leave = Card("Disconnect", "Takes the key off this computer, so it can be used on another one.")
        self.leave.add_row(button("Disconnect", self._leave, "danger"), 1)
        self.add(self.leave)
        self.finish()

    def refresh(self) -> None:
        linked = bool(self.options.account)
        self.enter.setVisible(not linked)
        self.form.setVisible(linked)
        self.leave.setVisible(linked)
        self.ended.setText(self.options.ended)
        self.ended.setVisible(bool(self.options.ended) and not linked)
        on = bool(self.engine.settings.features.get("remote"))
        if self.form.power.isChecked() != on:
            self.form.power.blockSignals(True)
            self.form.power.setChecked(on)
            self.form.power.place = float(on)
            self.form.power.blockSignals(False)
            self.form.inside.setVisible(on)
        runtime = self.engine.features.get("remote")
        if runtime is not None and runtime.problem:
            words, role = runtime.problem, "warn"
        elif runtime is not None and runtime.connected:
            words, role = f"Connected to the account {self.options.account}.", "good"
        else:
            words, role = f"Connecting to the account {self.options.account}.", "soft"
        self.state.setText(words)
        set_role(self.state, role)

    def _activate(self) -> None:
        from ...core.parts import remote

        key = self.key.text().strip()
        if not key:
            return
        self.key.clear()
        self.go.setEnabled(False)
        self.bridge.run(lambda: remote.activate(self.engine, key), self._ask)

    def _ask(self, made) -> None:
        from ...core.parts import remote

        if Ask.sure(
            self.window_,
            "Allow remote control?",
            f"This key belongs to {made.account}. That person will be able to see this server and start, stop, restart, save, "
            "update and back it up from the website, and send messages to its players. You can turn this off at any time.",
            "Allow",
        ):
            self.bridge.run(lambda: remote.allow(self.engine, made), lambda _: self.refresh(), said="Remote control is on.")
        else:
            self.bridge.run(lambda: remote.refuse(made), said="Nothing was sent, and remote control stays off.")

    def _leave(self) -> None:
        from ...core.parts import remote

        if not Ask.sure(
            self.window_, "Disconnect from the website?", "You need a key to connect again.", "Disconnect", danger=True
        ):
            return

        def done(told: bool) -> None:
            self.refresh()
            if told:
                self.window_.say("Disconnected.", "good")
            else:
                self.window_.say(
                    "Disconnected here, but the website did not answer. Remove this computer on the website too.", "warn"
                )

        self.bridge.run(lambda: remote.disconnect(self.engine), done)


create = Remote
