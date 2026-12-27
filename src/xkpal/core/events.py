"""Things that happened, who gets told, and a short history on disk."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path

from .files import write_atomic

log = logging.getLogger(__name__)


class Level(StrEnum):
    INFO = "info"
    GOOD = "good"
    WARNING = "warning"
    ERROR = "error"


class Kind(StrEnum):
    STARTED = "server.started"
    STOPPED = "server.stopped"
    RESTARTING = "server.restarting"
    CRASHED = "server.crashed"
    GAVE_UP = "server.gave_up"
    UPDATED = "server.updated"
    UPDATE_AVAILABLE = "server.update_available"
    BACKUP_DONE = "backup.done"
    BACKUP_FAILED = "backup.failed"
    RESTORED = "backup.restored"
    SAVE_STALLED = "save.stalled"
    MEMORY_HIGH = "server.memory_high"
    PLAYER_JOINED = "player.joined"
    PLAYER_LEFT = "player.left"
    PLAYER_MODERATED = "player.moderated"
    APP_UPDATE = "app.update_available"
    TASK_FAILED = "task.failed"
    NOTE = "note"


@dataclass(frozen=True, slots=True)
class Event:
    kind: str
    title: str
    detail: str = ""
    level: str = Level.INFO
    at: float = field(default_factory=time.time)


Listener = Callable[[object], None]


class EventBus:
    """Calls every listener in the publishing thread. A bad listener is logged, not fatal."""

    def __init__(self) -> None:
        self._listeners: tuple[Listener, ...] = ()
        self._lock = threading.Lock()

    def subscribe(self, listener: Listener) -> Callable[[], None]:
        with self._lock:
            self._listeners = (*self._listeners, listener)

        def unsubscribe() -> None:
            with self._lock:
                self._listeners = tuple(item for item in self._listeners if item is not listener)

        return unsubscribe

    def publish(self, message: object) -> None:
        for listener in self._listeners:
            try:
                listener(message)
            except Exception:
                log.exception("A listener failed while handling %r", message)


class History:
    """Keeps the newest events in memory and on disk, and nothing more."""

    def __init__(self, path: Path, limit: int = 1500) -> None:
        self._path = path
        self._limit = limit
        self._lock = threading.Lock()
        self._events: deque[Event] = deque(self._read(), maxlen=limit)
        self._lines = len(self._events)

    def _read(self) -> list[Event]:
        try:
            with self._path.open(encoding="utf-8") as stream:
                lines = deque(stream, maxlen=self._limit)
        except OSError:
            return []
        events = []
        for line in lines:
            try:
                events.append(Event(**json.loads(line)))
            except (ValueError, TypeError):
                continue
        return events

    def add(self, event: Event) -> None:
        with self._lock:
            self._events.append(event)
            self._lines += 1
            try:
                if self._lines > self._limit * 2:
                    text = "".join(self._encode(item) for item in self._events)
                    write_atomic(self._path, text.encode("utf-8"))
                    self._lines = len(self._events)
                else:
                    with self._path.open("a", encoding="utf-8") as stream:
                        stream.write(self._encode(event))
            except OSError:
                log.warning("Could not write the event history", exc_info=True)

    @staticmethod
    def _encode(event: Event) -> str:
        return json.dumps(asdict(event), ensure_ascii=False) + "\n"

    def recent(self, limit: int | None = None, since: float = 0.0) -> list[Event]:
        """Newest last."""
        with self._lock:
            events = [event for event in self._events if event.at >= since]
        return events if limit is None else events[-limit:]
