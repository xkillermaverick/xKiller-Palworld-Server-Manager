"""Who is playing, who may join, who may not, and who has been here."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from ...core import text
from ...core.engine import Link
from ..forms import Choice, FeatureForm
from ..widgets import Ask, Page, Table, Tabs, button, label, row

if TYPE_CHECKING:
    from ..window import Window

LENGTHS = ((0, "Until I remove it"), (1, "1 hour"), (24, "1 day"), (72, "3 days"), (168, "1 week"), (720, "30 days"))


class Pane(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(12)


class Players(Page):
    def __init__(self, window: Window) -> None:
        super().__init__("Players")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        self.tabs = Tabs(["Playing now", "Invited", "Banned", "History"])
        self.add(self.tabs)
        self.panes = QStackedWidget()
        self.add(self.panes)
        self.tabs.chosen.connect(self._switch)
        for build in (self._now, self._invited, self._banned, self._history):
            pane = Pane()
            build(pane)
            pane.column.addStretch(1)
            self.panes.addWidget(pane)
        self.finish()

    def _now(self, pane: Pane) -> None:
        self.online = Table(
            [
                ("Name", lambda p: p.name, lambda p: p.name.lower()),
                ("Level", lambda p: p.level or "Joining", lambda p: p.level),
                ("Ping", lambda p: f"{p.ping:.0f} ms", lambda p: p.ping),
                ("Buildings", lambda p: f"{p.buildings:,}", lambda p: p.buildings),
                ("Player ID", lambda p: p.user_id, None),
            ],
            "",
            height=360,
            name="Players online",
        )
        pane.column.addWidget(self.online)
        self.actions = [
            button("Kick", self._kick),
            button("Ban", self._ban, "danger"),
            button("Invite", self._invite_online),
            button("Copy ID", lambda: self._copy(self.online.current.user_id)),
        ]
        pane.column.addLayout(row(*self.actions, 1))
        self.online.picked.connect(self._picked)

    def _invited(self, pane: Pane) -> None:
        form = FeatureForm(self.bridge, "guests", lambda _on: self.refresh())
        guests = self.engine.settings.guests
        self.guests = Table(
            [("Name", lambda g: g[1] or "No name", None), ("Player ID", lambda g: g[0], None)],
            "Nobody is invited yet, so everyone would be removed. Invite people from Playing now, or add an ID.",
            height=280,
            name="Invited players",
        )
        form.inside.add(self.guests)
        self.uninvite = button("Remove", self._uninvite)
        self.guests.picked.connect(lambda: self.uninvite.setEnabled(self.guests.current is not None))
        form.inside.add_row(button("Add by ID", self._invite_id), self.uninvite, 1)
        form.inside.text("Message", "Shown to anyone who is removed.", guests, "message", wide=True, limit=200)
        pane.column.addWidget(form)

    def _banned(self, pane: Pane) -> None:
        self.bans = Table(
            [
                ("Player ID", lambda b: b[0], None),
                ("Ends", lambda b: text.when(b[1]) if b[1] else "When you remove it", None),
            ],
            "Nobody is banned.",
            name="Banned players",
        )
        pane.column.addWidget(self.bans)
        self.unban = button("Remove ban", self._unban)
        self.bans.picked.connect(lambda: self.unban.setEnabled(self.bans.current is not None))
        self.ban_id = button("Ban by ID", lambda: self._ask_ban("", ""), "danger")
        pane.column.addLayout(row(self.ban_id, self.unban, 1))
        pane.column.addWidget(label("Bans with an end are lifted while the app is open and the server is running.", "soft"))

    def _history(self, pane: Pane) -> None:
        form = FeatureForm(self.bridge, "player_log", lambda _on: self.refresh())
        self.past = Table(
            [
                ("Name", lambda v: v.name, lambda v: v.name.lower()),
                ("Last seen", lambda v: text.when(v.last_seen), lambda v: v.last_seen),
                ("Played", lambda v: text.duration(v.seconds, short=True), lambda v: v.seconds),
                ("Visits", lambda v: v.visits, lambda v: v.visits),
                ("Level", lambda v: v.level, lambda v: v.level),
                ("Player ID", lambda v: v.user_id, None),
            ],
            "Nobody has played since this was turned on.",
            height=420,
            name="Player history",
        )
        form.inside.add(self.past)
        self.past_actions = [
            button("Invite", lambda: self._invite(self.past.current.user_id, self.past.current.name)),
            button("Ban", lambda: self._ask_ban(self.past.current.user_id, self.past.current.name), "danger"),
            button("Copy ID", lambda: self._copy(self.past.current.user_id)),
        ]
        form.inside.add_row(*self.past_actions, 1)
        self.past.picked.connect(lambda: [item.setEnabled(self.past.current is not None) for item in self.past_actions])
        pane.column.addWidget(form)

    # Showing

    def shown(self) -> None:
        self.engine.watch_players("page", True)

    def hidden(self) -> None:
        self.engine.watch_players("page", False)

    def _switch(self, index: int) -> None:
        self.panes.setCurrentIndex(index)
        self.refresh()

    def refresh(self) -> None:
        now = self.window_.latest
        players = list(now.players or ())
        self.tabs.rename(0, f"Playing now ({len(players)})" if players else "Playing now")
        match self.tabs.current:
            case 0:
                self.online.fill(players)
                if now.link is Link.READY:
                    self.online.empty.setText("Nobody is playing.")
                elif now.running:
                    self.online.empty.setText("The server is not answering yet.")
                else:
                    self.online.empty.setText("The server is not running.")
                self._picked()
            case 1:
                self.guests.fill(sorted(self.engine.settings.guests.allowed.items(), key=lambda item: item[1].lower()))
                self.uninvite.setEnabled(self.guests.current is not None)
            case 2:
                ends = self.engine.settings.timed_bans
                known = [line.split(",")[0].strip() for line in self.engine.banned()]
                self.bans.fill([(user_id, ends.get(user_id, 0.0)) for user_id in dict.fromkeys([*known, *ends])])
                ready = now.link is Link.READY
                self.ban_id.setEnabled(ready)
                self.unban.setEnabled(ready and self.bans.current is not None)
            case 3:
                runtime = self.engine.features.get("player_log")
                self.past.fill(sorted(runtime.visitors.values(), key=lambda v: -v.last_seen) if runtime else [])
                for item in self.past_actions:
                    item.setEnabled(self.past.current is not None)

    def _picked(self) -> None:
        for item in self.actions:
            item.setEnabled(self.online.current is not None)

    # Doing

    def _copy(self, words: str) -> None:
        QGuiApplication.clipboard().setText(words)
        self.window_.say(f"Copied {words}.")

    def _kick(self) -> None:
        player = self.online.current
        reason = Ask.words(
            self.window_, f"Kick {player.name}?", "They can join again right away.", "Kick", hint="Reason, shown to them"
        )
        if reason is not None:
            self.bridge.run(lambda: self.engine.kick(player, reason), said=f"{player.name} was kicked.")

    def _ban(self) -> None:
        self._ask_ban(self.online.current.user_id, self.online.current.name)

    def _ask_ban(self, user_id: str, name: str) -> None:
        from PySide6.QtWidgets import QLineEdit

        title = f"Ban {name}?" if name else "Ban a player"
        dialog = Ask(self.window_, title, "They are removed and cannot join while the ban lasts.", "Ban", danger=True)
        who = QLineEdit(user_id)
        who.setPlaceholderText("steam_76561198000000000")
        who.setAccessibleName("Player ID")
        if not user_id:
            dialog.fields.addWidget(label("Player ID", "name"))
            dialog.fields.addWidget(who)
        length = Choice()
        length.setAccessibleName("How long")
        for hours, words in LENGTHS:
            length.addItem(words, hours)
        reason = QLineEdit()
        reason.setMaxLength(200)
        reason.setAccessibleName("Reason")
        for words, field in (("How long", length), ("Reason, shown to them", reason)):
            dialog.fields.addWidget(label(words, "name"))
            dialog.fields.addWidget(field)
        if dialog.exec() and (target := who.text().strip()):
            hours, why = length.currentData(), reason.text().strip()
            self.bridge.run(lambda: self.engine.ban_id(target, why, hours, name=name), lambda _: self.refresh())

    def _unban(self) -> None:
        user_id = self.bans.current[0]
        self.bridge.run(lambda: self.engine.unban(user_id), lambda _: self.refresh(), said=f"{user_id} can join again.")

    def _invite(self, user_id: str, name: str) -> None:
        self.engine.settings.guests.allowed[user_id] = name
        self.bridge.save_soon()
        self.window_.say(f"{name or user_id} is invited.", "good")
        self.refresh()

    def _invite_online(self) -> None:
        self._invite(self.online.current.user_id, self.online.current.name)

    def _invite_id(self) -> None:
        user_id = Ask.words(
            self.window_,
            "Invite a player",
            "Players can find their ID in the game's menu.",
            "Invite",
            hint="steam_76561198000000000",
        )
        if user_id:
            self._invite(user_id, "")

    def _uninvite(self) -> None:
        self.engine.settings.guests.allowed.pop(self.guests.current[0], None)
        self.bridge.save_soon()
        self.refresh()


create = Players
