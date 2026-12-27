"""Runs other programs that take a while, in a way that can be stopped and does not get in the server's way."""

from __future__ import annotations

import os
import subprocess
import tempfile
import time
from collections.abc import Mapping, Sequence

from .layout import WINDOWS
from .power import quiet_process
from .tasks import Task


class ProgramError(RuntimeError):
    """Another program could not do its job, in words the user can read."""


def run_long(
    lstCommand: Sequence[str], objTask: Task, *, dicMore: Mapping[str, str] | None = None, dblLimit: float = 3600
) -> tuple[int, str]:
    """Runs a program at low priority until it is done. Returns its code and everything it said."""
    intFlags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if WINDOWS else 0
    dblEnd = time.monotonic() + dblLimit
    # A file and not a pipe: a program that says a lot would otherwise stop and wait for somebody to read it.
    with tempfile.TemporaryFile() as filOutput:
        try:
            prcOther = subprocess.Popen(
                list(lstCommand),
                stdin=subprocess.DEVNULL,
                stdout=filOutput,
                stderr=subprocess.STDOUT,
                creationflags=intFlags,
                env={**os.environ, **(dicMore or {})},
            )
        except OSError as excError:
            raise ProgramError(f"It could not be started: {excError.strerror or excError}.") from excError
        try:
            quiet_process(prcOther.pid)
            while prcOther.poll() is None:
                objTask.sleep(0.1)  # Stops here when somebody cancels.
                if time.monotonic() > dblEnd:
                    raise ProgramError("It took too long.")
        finally:
            if prcOther.poll() is None:
                prcOther.kill()
                prcOther.wait(10)
        filOutput.seek(0)
        return prcOther.returncode, filOutput.read().decode("utf-8", "replace")
