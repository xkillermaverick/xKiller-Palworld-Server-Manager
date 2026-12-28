"""Looks after the certificate of the web servers that do not do it themselves: gets it, and renews it in time."""

from __future__ import annotations

import contextlib
import logging
import socket
import threading
import time
from collections.abc import Callable
from pathlib import Path

from ..tasks import Cancelled, Task
from . import front, letsencrypt

logApp = logging.getLogger(__name__)

# How long to wait after each try that failed. Let's Encrypt allows five of those an hour.
_PAUSES = (30.0, 900.0, 900.0, 3600.0)
_LOOK = 3600.0  # Seconds between two looks at how old it is.


class Renewal:
    """One certificate for one name."""

    def __init__(self, fncNew: Callable[[], None], fncProblem: Callable[[str], None]) -> None:
        """``fncNew`` is called when a new one is there, and ``fncProblem`` with words when there is none."""
        self._fncNew, self._fncProblem = fncNew, fncProblem
        self._objTask: Task | None = None
        self._intFailed = 0
        self._dblNext = 0.0

    def start(self) -> None:
        """Begins again, for a new name or another web server."""
        self.stop()
        self._intFailed, self._dblNext = 0, 0.0

    def stop(self) -> None:
        """Ends what is under way."""
        if self._objTask is not None:
            self._objTask.cancel()
        self._objTask = None

    def look(self, pthData: Path, strName: str) -> None:
        """Gets a new one when it is time. Called every few seconds, and quick when there is nothing to do."""
        dblNow = time.monotonic()
        if self._objTask is not None or dblNow < self._dblNext:
            return
        if not letsencrypt.due(pthData / "certificates", strName):
            self._dblNext = dblNow + _LOOK
            return
        self._objTask = Task("Getting a certificate")
        threading.Thread(target=self._get, args=(self._objTask, pthData, strName), name="certificate", daemon=True).start()

    def _listens(self, objTask: Task) -> bool:
        """Waits until the web server answers. A try before that would fail, and those are counted."""
        for _intTry in range(40):
            with contextlib.suppress(OSError), socket.create_connection(("127.0.0.1", front.PORTS[0]), 2):
                return True
            objTask.sleep(0.25)
        return False

    def _get(self, objTask: Task, pthData: Path, strName: str) -> None:
        """The slow part."""
        strProblem = ""
        try:
            if not self._listens(objTask):
                self._objTask = None if objTask is self._objTask else self._objTask
                return
            letsencrypt.obtain(pthData / "certificates", strName, pthData / "proof", objTask)
        except Cancelled:
            return
        except letsencrypt.NoCertificate as excError:
            strProblem = str(excError)
        except Exception:
            logApp.exception("Getting the certificate failed")
            strProblem = letsencrypt.refused("")
        if objTask is not self._objTask:
            return
        self._objTask = None
        if strProblem:
            self._dblNext = time.monotonic() + _PAUSES[min(self._intFailed, len(_PAUSES) - 1)]
            self._intFailed += 1
            self._fncProblem(strProblem)
        else:
            self._intFailed, self._dblNext = 0, time.monotonic() + _LOOK
            self._fncNew()
