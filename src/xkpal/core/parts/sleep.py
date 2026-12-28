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
    """Stops an empty server and starts it again when someone wants to join."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts awake."""
        super().__init__(objEngine)
        self.blnAsleep = False
        self._dblEmptySince: float | None = None
        self._blnGoing = False
        self._sckLink: socket.socket | None = None
        self._objQuiet = threading.Event()

    def tick(self, dblNow: float) -> None:
        """Counts how long the server has been empty and stops it when it is time."""
        objEngine = self.objEngine
        objSnapshot = objEngine.objSnapshot
        if objSnapshot.dblStartedAt is None:
            self._dblEmptySince = None
            if self._blnGoing and not objEngine.busy:
                self._blnGoing = False
                self._listen()
            return
        self.release()
        if self._blnGoing and not objEngine.busy:
            self._blnGoing = False
        if (
            objSnapshot.enmLink is not Link.READY
            or objSnapshot.objMetrics is None
            or objSnapshot.objMetrics.intPlayers
            or objEngine.busy
        ):
            self._dblEmptySince = None
            return
        if self._dblEmptySince is None:
            self._dblEmptySince = dblNow
        intMinutes = objEngine.settings.objSleep.intMinutes
        if dblNow - self._dblEmptySince >= intMinutes * 60:
            try:
                objEngine.stop_server(0, strReason=f"Nobody played for {text.duration(intMinutes * 60)}")
                self._blnGoing = True
            except Busy:
                return

    def _listen(self) -> None:
        """Listens on the game's port while the server is stopped."""
        self.blnAsleep = True
        if not self.objEngine.settings.objSleep.blnWakeOnJoin:
            return
        intPort = self.objEngine.settings.objServer.objLaunch.intPort
        sckListener = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sckListener.bind(("0.0.0.0", intPort))
        except OSError:
            sckListener.close()
            self.objEngine.report_problem(
                "The server cannot wake automatically", f"Port {intPort} is in use by another program."
            )
            return
        sckListener.settimeout(1.0)
        self._sckLink = sckListener
        self._objQuiet.clear()
        threading.Thread(target=self._wait_for_players, args=(sckListener,), name="sleep-listener", daemon=True).start()

    def _wait_for_players(self, sckListener: socket.socket) -> None:
        """Waits for several knocks from one address, so that a stray packet does not wake the server."""
        dicKnocks: dict[str, list[float]] = {}
        with sckListener:
            while not self._objQuiet.is_set():
                try:
                    _, objAddress = sckListener.recvfrom(2048)
                except TimeoutError:
                    continue
                except OSError:
                    return
                dblNow = time.monotonic()
                if len(dicKnocks) > 256:
                    dicKnocks.clear()
                lstRecent = [dblAt for dblAt in dicKnocks.get(objAddress[0], []) if dblNow - dblAt < WINDOW]
                lstRecent.append(dblNow)
                dicKnocks[objAddress[0]] = lstRecent
                if len(lstRecent) >= KNOCKS and lstRecent[-1] - lstRecent[0] > 0.5:
                    break
            else:
                return
        self._sckLink = None
        self.blnAsleep = False
        try:
            self.objEngine.start_server(blnLook=False)
        except Busy:
            return

    def release(self) -> None:
        """Give the port back so the server can use it."""
        self.blnAsleep = False
        self._objQuiet.set()
        sckListener, self._sckLink = self._sckLink, None
        if sckListener is not None:
            sckListener.close()

    def stop(self) -> None:
        """Stops listening and frees the port."""
        self.release()


def create(objEngine: Engine) -> Sleep:
    """Makes this feature for the engine."""
    return Sleep(objEngine)
