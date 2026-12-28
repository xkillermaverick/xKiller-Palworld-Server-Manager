"""Things that happened, who gets told, and a short history on disk."""

from __future__ import annotations

import csv
import io
import json
import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from .files import from_row, to_row, write_atomic
from .whom import YOU

logApp = logging.getLogger(__name__)


class Level(StrEnum):
    """How serious an event is."""

    INFO = "info"
    GOOD = "good"
    WARNING = "warning"
    ERROR = "error"


class Kind(StrEnum):
    """What an event is about. Alerts are chosen by this."""

    STARTED = "server.started"
    STOPPED = "server.stopped"
    RESTARTING = "server.restarting"
    CRASHED = "server.crashed"
    CRASH_REASON = "server.crash_reason"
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
    PLAYER_RULE = "player.rule"
    THREAT = "protection.threat"
    WATCH = "protection.watch"
    UNREACHABLE = "servers.unreachable"
    APP_UPDATE = "app.update_available"
    TASK_FAILED = "task.failed"
    SETTING = "setting.changed"
    COMMAND = "command.run"
    CHAT = "chat.command"
    PERSON = "people.changed"
    SIGN_IN = "site.sign_in"
    NOTE = "note"
    GREETING = "greeting"


# Written down for later, but nothing anybody has to be told about.
QUIET = frozenset({Kind.SETTING, Kind.COMMAND, Kind.CHAT, Kind.PLAYER_JOINED, Kind.PLAYER_LEFT, Kind.PERSON, Kind.SIGN_IN})


@dataclass(frozen=True, slots=True)
class Event:
    """Something that happened, for the history and the alerts."""

    strKind: str
    strTitle: str
    strDetail: str = ""
    strLevel: str = Level.INFO
    dblAt: float = field(default_factory=time.time)
    # Who asked for it. Empty when the app or the server did it by itself.
    strBy: str = ""
    # For messages of the website: the fingerprint of their picture, or an icon and its color.
    strPicture: str = ""

    @property
    def worth_telling(self) -> bool:
        """Says if somebody should hear about it.

        What they asked for here themselves is no news to them, and a backup every half hour is only noise.
        """
        return self.strKind not in QUIET and self.strKind != Kind.BACKUP_DONE and self.strBy != YOU


Listener = Callable[[object], None]


class EventBus:
    """Calls every listener in the publishing thread. A bad listener is logged, not fatal."""

    def __init__(self) -> None:
        """Passes messages from the engine to the window and the features."""
        self._tupListeners: tuple[Listener, ...] = ()
        self._lckGuard = threading.Lock()

    def subscribe(self, fncListener: Listener) -> Callable[[], None]:
        """Starts sending messages to a function. Call the answer to stop that."""
        with self._lckGuard:
            self._tupListeners = (*self._tupListeners, fncListener)

        def unsubscribe() -> None:
            """Stops sending messages to this listener."""
            with self._lckGuard:
                self._tupListeners = tuple(fncItem for fncItem in self._tupListeners if fncItem is not fncListener)

        return unsubscribe

    def publish(self, varMessage: object) -> None:
        """Sends a message to every listener. One that fails does not stop the others."""
        for fncListener in self._tupListeners:
            try:
                fncListener(varMessage)
            except Exception:
                logApp.exception("A listener failed while handling %r", varMessage)


class History:
    """Keeps the newest events in memory and on disk, and nothing more."""

    def __init__(self, pthLocation: Path, intLimit: int = 4000) -> None:
        """Keeps the last events in a file, one on each line."""
        self._pthLocation = pthLocation
        self._intLimit = intLimit
        self._lckGuard = threading.Lock()
        self._lstEvents: deque[Event] = deque(self._read(), maxlen=intLimit)
        self._intLines = len(self._lstEvents)

    def _read(self) -> list[Event]:
        """Reads the events of earlier days and skips lines that are damaged."""
        try:
            with self._pthLocation.open(encoding="utf-8") as filStream:
                lstLines = deque(filStream, maxlen=self._intLimit)
        except OSError:
            return []
        lstEvents = []
        for strLine in lstLines:
            try:
                lstEvents.append(from_row(Event, json.loads(strLine)))
            except (ValueError, TypeError):
                continue
        return lstEvents

    def add(self, objEvent: Event) -> None:
        """Adds an event. The file is written again once it is twice as long as needed."""
        with self._lckGuard:
            self._lstEvents.append(objEvent)
            self._intLines += 1
            try:
                if self._intLines > self._intLimit * 2:
                    strText = "".join(self._encode(objItem) for objItem in self._lstEvents)
                    write_atomic(self._pthLocation, strText.encode("utf-8"))
                    self._intLines = len(self._lstEvents)
                else:
                    with self._pthLocation.open("a", encoding="utf-8") as filStream:
                        filStream.write(self._encode(objEvent))
            except OSError:
                logApp.warning("Could not write the event history", exc_info=True)

    @staticmethod
    def _encode(objEvent: Event) -> str:
        """One event as one line of the file."""
        return json.dumps(to_row(objEvent), ensure_ascii=False) + "\n"

    def recent(self, intLimit: int | None = None, dblSince: float = 0.0) -> list[Event]:
        """Newest last."""
        with self._lckGuard:
            lstEvents = [objEvent for objEvent in self._lstEvents if objEvent.dblAt >= dblSince]
        return lstEvents if intLimit is None else lstEvents[-intLimit:]


def save_as(lstEvents: list[Event], pthTarget: Path) -> None:
    """Writes events as a table that a spreadsheet can open."""

    def cell(strText: str) -> str:
        """A text no spreadsheet takes for a formula. Players choose their own names, so that has to be ruled out."""
        return f"'{strText}" if strText[:1] in "=+-@\t\r" and strText else strText

    filTable = io.StringIO()
    objTable = csv.writer(filTable)
    objTable.writerow(("Time", "Level", "Type", "Event", "Details", "Requested by"))
    for objEvent in lstEvents:
        strAt = datetime.fromtimestamp(objEvent.dblAt).isoformat(" ", "seconds")
        tupWords = objEvent.strTitle, objEvent.strDetail, objEvent.strBy
        objTable.writerow((strAt, objEvent.strLevel, objEvent.strKind, *map(cell, tupWords)))
    # The mark at the start tells Excel that the names are in UTF-8.
    write_atomic(pthTarget, filTable.getvalue().encode("utf-8-sig"))
