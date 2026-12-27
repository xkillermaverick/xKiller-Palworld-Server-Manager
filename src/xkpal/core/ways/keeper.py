"""What this app wants from any program that already looks after a server."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from ..process import Usage
from .base import WayError


class Phase(StrEnum):
    """What a server is doing, as the other program says."""

    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    # It is being installed, updated or restored.
    WORKING = "working"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Found:
    """A server that another program looks after."""

    strId: str
    strTitle: str
    strDetail: str = ""


class Keeper:
    """The program that looks after a server. Each kind says how it is asked."""

    strTitle = ""
    # It can look after a server on another computer too.
    blnDistant = False

    def __init__(self, strId: str = "") -> None:
        """Remembers which of its servers is meant."""
        self.strId = strId
        self.objUsage: Usage | None = None

    def problem(self) -> str:
        """Why it cannot be used, or nothing."""
        return "" if self.strId else f"Choose which server {self.strTitle} looks after."

    def find(self, strFolder: str = "") -> list[Found]:
        """The servers it looks after. Only those in one folder, when there is a folder and it can tell."""
        raise NotImplementedError

    def phase(self) -> Phase:
        """What the server is doing now."""
        raise NotImplementedError

    def start(self) -> None:
        """Starts the server."""
        raise NotImplementedError

    def stop(self) -> None:
        """Asks the server to stop."""
        raise NotImplementedError

    def kill(self) -> None:
        """Ends the server at once. Most programs do that by themselves when stopping takes too long."""
        self.stop()

    def update(self) -> bool:
        """Updates the server. Says False when it leaves that to this app."""
        return False

    def log(self) -> str:
        """The newest lines the server wrote."""
        return ""

    def log_file(self) -> Path | None:
        """The file the server's words go to, when there is one."""
        return None

    @staticmethod
    def wait_for(fncReady: Callable[[], bool], dblLimit: float, strProblem: str) -> None:
        """Waits until something is so."""
        dblEnd = time.monotonic() + dblLimit
        while not fncReady():
            if time.monotonic() > dblEnd:
                raise WayError(strProblem)
            time.sleep(1)
