"""Keeps the server to invited players by removing anyone else who joins."""

from __future__ import annotations

from ..engine import Engine, Link
from ..events import Kind
from ..features import BaseRuntime
from ..rest import RestError

AGAIN = 20


class Guests(BaseRuntime):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self._removed: dict[str, float] = {}
        self._announced: set[str] = set()

    def start(self) -> None:
        self.engine.watch_players("guests", True)

    def stop(self) -> None:
        self.engine.watch_players("guests", False)

    def tick(self, now: float) -> None:
        snapshot = self.engine.snapshot
        options = self.engine.settings.guests
        # An empty list would remove everyone, including the owner, so it does nothing.
        if snapshot.link is not Link.READY or not snapshot.players or not options.allowed:
            return
        for player in snapshot.players:
            if not player.user_id or player.user_id in options.allowed:
                continue
            if now - self._removed.get(player.user_id, 0) < AGAIN:
                continue
            try:
                self.engine.client().kick(player.user_id, options.message)
            except RestError:
                continue
            if len(self._removed) > 500:
                self._removed.clear()
            self._removed[player.user_id] = now
            if player.user_id not in self._announced and len(self._announced) < 500:
                self._announced.add(player.user_id)
                self.engine.announce_event(Kind.PLAYER_MODERATED, f"{player.name} is not on your list", player.user_id)


def create(engine: Engine) -> Guests:
    return Guests(engine)
