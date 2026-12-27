"""Closes the server when nobody is playing and starts it again when someone tries to join.

While asleep, the app listens on the game's own UDP port. A player's join attempt sends
several packets in a row, so a single stray packet from the internet does not wake it.
"""

from __future__ import annotations

import socket
import threading
import time

from .. import text
from ..engine import Busy, Engine, Link
from ..features import BaseRuntime

KNOCKS = 3
WINDOW = 12.0


class Sleep(BaseRuntime):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self.asleep = False
        self._empty_since: float | None = None
        self._going = False
        self._socket: socket.socket | None = None
        self._quiet = threading.Event()

    def tick(self, now: float) -> None:
        engine = self.engine
        snapshot = engine.snapshot
        if snapshot.started_at is None:
            self._empty_since = None
            if self._going and not engine.busy:
                self._going = False
                self._listen()
            return
        self.release()
        if self._going and not engine.busy:
            self._going = False
        if snapshot.link is not Link.READY or snapshot.metrics is None or snapshot.metrics.players or engine.busy:
            self._empty_since = None
            return
        if self._empty_since is None:
            self._empty_since = now
        minutes = engine.settings.sleep.minutes
        if now - self._empty_since >= minutes * 60:
            try:
                engine.stop_server(0, reason=f"Nobody played for {text.duration(minutes * 60)}")
                self._going = True
            except Busy:
                return

    def _listen(self) -> None:
        self.asleep = True
        if not self.engine.settings.sleep.wake_on_join:
            return
        port = self.engine.settings.server.launch.port
        listener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            listener.bind(("0.0.0.0", port))
        except OSError:
            listener.close()
            self.engine.report_problem("The server cannot wake by itself", f"Port {port} is in use by another program.")
            return
        listener.settimeout(1.0)
        self._socket = listener
        self._quiet.clear()
        threading.Thread(target=self._wait_for_players, args=(listener,), name="sleep-listener", daemon=True).start()

    def _wait_for_players(self, listener: socket.socket) -> None:
        knocks: dict[str, list[float]] = {}
        with listener:
            while not self._quiet.is_set():
                try:
                    _, address = listener.recvfrom(2048)
                except TimeoutError:
                    continue
                except OSError:
                    return
                now = time.monotonic()
                if len(knocks) > 256:
                    knocks.clear()
                recent = [at for at in knocks.get(address[0], []) if now - at < WINDOW]
                recent.append(now)
                knocks[address[0]] = recent
                if len(recent) >= KNOCKS and recent[-1] - recent[0] > 0.5:
                    break
            else:
                return
        self._socket = None
        self.asleep = False
        try:
            self.engine.start_server()
        except Busy:
            return

    def release(self) -> None:
        """Give the port back so the server can use it."""
        self.asleep = False
        self._quiet.set()
        listener, self._socket = self._socket, None
        if listener is not None:
            listener.close()

    def stop(self) -> None:
        self.release()


def create(engine: Engine) -> Sleep:
    return Sleep(engine)
