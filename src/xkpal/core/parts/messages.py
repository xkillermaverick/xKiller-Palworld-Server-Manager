"""Welcomes players and repeats the owner's announcements in the game."""

from __future__ import annotations

import contextlib

from ..engine import PROBLEMS, Engine, Link
from ..features import BaseRuntime
from ..rest import RestError


class Messages(BaseRuntime):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self._known: set[str] | None = None
        self._next_at: float | None = None
        self._index = 0
        self._commands_at: float | None = None

    def start(self) -> None:
        self.reload()

    def reload(self) -> None:
        self.engine.watch_players("messages", bool(self.engine.settings.messages.welcome.strip()))
        self._next_at = None
        self._commands_at = None

    def stop(self) -> None:
        self.engine.watch_players("messages", False)

    def tick(self, now: float) -> None:
        snapshot = self.engine.snapshot
        if snapshot.link is not Link.READY:
            self._known = None
            self._next_at = None
            return
        options = self.engine.settings.messages
        if snapshot.players is not None:
            self._welcome(options.welcome.strip())
        self._run_commands(now, [line.strip() for line in options.commands if line.strip()], options.command_minutes * 60)
        lines = [line.strip() for line in options.lines if line.strip()]
        if not lines or snapshot.metrics is None or not snapshot.metrics.players:
            self._next_at = None
            return
        if self._next_at is None:
            self._next_at = now + options.every_minutes * 60
        elif now >= self._next_at:
            self._next_at = now + options.every_minutes * 60
            self._say(lines[self._index % len(lines)])
            self._index += 1

    def _run_commands(self, now: float, commands: list[str], pause: float) -> None:
        if not commands:
            self._commands_at = None
        elif self._commands_at is None:
            self._commands_at = now + pause
        elif now >= self._commands_at:
            self._commands_at = now + pause
            self.engine.background(lambda: self._send(commands), "commands")

    def _send(self, commands: list[str]) -> None:
        for command in commands:
            try:
                self.engine.run_command(command)
            except PROBLEMS as error:
                self.engine.report_problem("A repeating command did not run", str(error))
                return

    def _welcome(self, message: str) -> None:
        # A level of zero means the player is still loading in and would not see it.
        present = {player.user_id: player.name for player in self.engine.snapshot.players or () if player.level}
        if self._known is not None and message:
            for user_id in present.keys() - self._known:
                self._say(message.replace("{name}", present[user_id]))
        self._known = set(present)

    def _say(self, message: str) -> None:
        with contextlib.suppress(RestError):
            self.engine.say(message)


def create(engine: Engine) -> Messages:
    return Messages(engine)
