"""Keeps a small record of who has played, and announces joins and leaves."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass

from .. import text
from ..engine import Engine, Link
from ..events import Kind
from ..features import BaseRuntime
from ..files import read_json, write_json
from ..rest import Player

LIMIT = 5000
SAVE_EVERY = 300


@dataclass(slots=True)
class Visitor:
    user_id: str
    name: str
    first_seen: float
    last_seen: float
    seconds: float = 0.0
    level: int = 0
    visits: int = 1


class PlayerLog(BaseRuntime):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self.visitors: dict[str, Visitor] = {}
        self.online: dict[str, float] = {}
        self._first_look = True
        self._saved_at = time.time()
        self._changed = False

    def start(self) -> None:
        stored = read_json(self.engine.paths.players)
        for row in stored if isinstance(stored, list) else []:
            try:
                visitor = Visitor(**row)
                self.visitors[visitor.user_id] = visitor
            except TypeError:
                continue
        self.engine.watch_players("history", True)

    def stop(self) -> None:
        self.engine.watch_players("history", False)
        self._save()

    def tick(self, now: float) -> None:
        snapshot = self.engine.snapshot
        if snapshot.started_at is None:
            for user_id in list(self.online):
                self._left(user_id, now, announce=False)
            self._first_look = True
            return
        if snapshot.link is not Link.READY or snapshot.players is None:
            return
        present = {player.user_id: player for player in snapshot.players if player.user_id and player.level}
        for user_id, player in present.items():
            if user_id in self.online:
                visitor = self.visitors[user_id]
                visitor.seconds += max(0.0, min(now - visitor.last_seen, 60.0))
                visitor.last_seen, visitor.level, visitor.name = now, player.level, player.name
                self._changed = True
            else:
                self._joined(player, now)
        for user_id in [known for known in self.online if known not in present]:
            self._left(user_id, now)
        self._first_look = False
        if self._changed and now - self._saved_at > SAVE_EVERY:
            self._save()

    def _joined(self, player: Player, now: float) -> None:
        self.online[player.user_id] = now
        visitor = self.visitors.get(player.user_id)
        if visitor is None:
            self.visitors[player.user_id] = Visitor(player.user_id, player.name, now, now, level=player.level)
        else:
            visitor.last_seen, visitor.level, visitor.name = now, player.level, player.name
            visitor.visits += 1
        self._changed = True
        # Players already on when the app opens did not just join.
        if not self._first_look:
            new = " for the first time" if visitor is None else ""
            self.engine.announce_event(Kind.PLAYER_JOINED, f"{player.name} joined{new}", f"Level {player.level}")

    def _left(self, user_id: str, now: float, *, announce: bool = True) -> None:
        since = self.online.pop(user_id)
        if announce:
            name = self.visitors[user_id].name
            self.engine.announce_event(Kind.PLAYER_LEFT, f"{name} left", f"Played for {text.duration(now - since)}")
        self._save()

    def _save(self) -> None:
        if not self._changed:
            return
        newest = sorted(self.visitors.values(), key=lambda item: item.last_seen, reverse=True)[:LIMIT]
        self.visitors = {item.user_id: item for item in newest} | {
            key: self.visitors[key] for key in self.online if key in self.visitors
        }
        write_json(self.engine.paths.players, [asdict(item) for item in newest])
        self._changed = False
        self._saved_at = time.time()


def create(engine: Engine) -> PlayerLog:
    return PlayerLog(engine)
