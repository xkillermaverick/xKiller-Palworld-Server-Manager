"""What every virus scanner has in common, and how their programs are run."""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from ..layout import WINDOWS
from ..power import quiet_process
from ..tasks import Task


class ScannerError(RuntimeError):
    """A scanner could not look at a file, in words the user can read."""


class Answer(StrEnum):
    """What a scanner thinks of a file."""

    CLEAN = "clean"
    FOUND = "found"
    UNSURE = "unsure"


@dataclass(frozen=True, slots=True)
class Said:
    """The answer of one scanner about one file."""

    strScanner: str
    strAnswer: str
    strWords: str = ""


@dataclass(frozen=True, slots=True)
class Threat:
    """One file a scanner does not like, and what it calls the problem."""

    pthFile: Path
    strName: str


class Scanner(Protocol):
    """What the app needs from a virus scanner."""

    strId: str
    strName: str

    def problem(self) -> str:
        """Why it cannot be used on this computer, or nothing when it can."""
        ...

    def scan(self, lstPlaces: Sequence[Path], objTask: Task) -> list[Threat]:
        """Looks at files and folders. Raises ScannerError when it could not look at all of them."""
        ...


def ask(
    lstCommand: Sequence[str], objTask: Task, *, dicMore: Mapping[str, str] | None = None, dblLimit: float = 3600
) -> tuple[int, str]:
    """Runs a scanner's program out of the way of the server. Returns its code and everything it said."""
    intFlags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if WINDOWS else 0
    dblEnd = time.monotonic() + dblLimit
    with tempfile.TemporaryFile() as filOutput:
        try:
            prcScan = subprocess.Popen(
                list(lstCommand),
                stdin=subprocess.DEVNULL,
                stdout=filOutput,
                stderr=subprocess.STDOUT,
                creationflags=intFlags,
                env={**os.environ, **(dicMore or {})},
            )
        except OSError as excError:
            raise ScannerError(f"It could not be started: {excError.strerror or excError}.") from excError
        try:
            quiet_process(prcScan.pid)
            while prcScan.poll() is None:
                objTask.sleep(0.1)  # Stops here when somebody cancels.
                if time.monotonic() > dblEnd:
                    raise ScannerError("It took too long.")
        finally:
            if prcScan.poll() is None:
                prcScan.kill()
                prcScan.wait(10)
        filOutput.seek(0)
        return prcScan.returncode, filOutput.read().decode("utf-8", "replace")
