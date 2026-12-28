"""One program that runs beside the app for as long as it is needed."""

from __future__ import annotations

import contextlib
import logging
import os
import subprocess
import threading
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

import psutil

from ..layout import WINDOWS
from ..power import quiet_process

logApp = logging.getLogger(__name__)


class Helper:
    """Starts the program, reads what it says, and ends it."""

    def __init__(self, strName: str, fncHeard: Callable[[str], None], dblPatience: float = 5.0) -> None:
        """``fncHeard`` gets every line the program says, on a thread of its own.

        ``dblPatience`` is how many seconds it gets to end by itself.
        """
        self.strName, self._fncHeard, self._dblPatience = strName, fncHeard, dblPatience
        self.objLast: deque[str] = deque(maxlen=60)
        self._prcOther: subprocess.Popen[bytes] | None = None

    @property
    def running(self) -> bool:
        """Says if it runs now."""
        return self._prcOther is not None and self._prcOther.poll() is None

    @property
    def pid(self) -> int:
        """Its number in the system, or 0."""
        return self._prcOther.pid if self._prcOther is not None and self.running else 0

    def start(
        self,
        lstCommand: Sequence[str],
        pthFolder: Path,
        dicMore: Mapping[str, str] | None = None,
        *,
        blnAlone: bool = False,
    ) -> None:
        """Starts it without a window. Raises OSError when the system refuses.

        ``blnAlone`` keeps what is set for this app away from it. It only gets what ``dicMore`` says.
        """
        self.stop()
        self.objLast.clear()
        self._prcOther = subprocess.Popen(
            list(lstCommand),
            cwd=pthFolder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if WINDOWS else 0,
            env={**({} if blnAlone else os.environ), **(dicMore or {})},
        )
        quiet_process(self._prcOther.pid)
        threading.Thread(target=self._read, args=(self._prcOther,), name=f"{self.strName}-words", daemon=True).start()

    def _read(self, prcOther: subprocess.Popen[bytes]) -> None:
        """Reads until the program ends. A pipe nobody reads would stop it."""
        assert prcOther.stdout is not None
        for bytLine in prcOther.stdout:
            strLine = bytLine.decode("utf-8", "replace").strip()
            if prcOther is not self._prcOther or not strLine:
                continue
            self.objLast.append(strLine)
            logApp.debug("%s: %s", self.strName, strLine)
            try:
                self._fncHeard(strLine)
            except Exception:
                logApp.exception("A line of %s could not be read", self.strName)

    def stop(self) -> None:
        """Ends it, first with a friendly word."""
        prcOther, self._prcOther = self._prcOther, None
        if prcOther is None or prcOther.poll() is not None:
            return
        # Windows ends only this one. nginx and Apache have others that do the work, and those would keep the ports.
        lstMore: list[psutil.Process] = []
        with contextlib.suppress(psutil.Error, OSError):
            lstMore = psutil.Process(prcOther.pid).children(recursive=True) if WINDOWS else []
        prcOther.terminate()
        for prcOne in lstMore:
            with contextlib.suppress(psutil.Error, OSError):
                prcOne.kill()
        psutil.wait_procs(lstMore, timeout=5)
        try:
            prcOther.wait(self._dblPatience)
        except subprocess.TimeoutExpired:
            prcOther.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                prcOther.wait(5)
