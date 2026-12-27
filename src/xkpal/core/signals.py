"""Asks a server to close the way Ctrl+C would, for when the REST API is off."""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys

from .layout import WINDOWS
from .paths import is_frozen

HELPER_FLAG = "--ask-to-close"


def ask_to_close(intPid: int) -> bool:
    """Asks the server to close the way Ctrl+C does, so that it saves first."""
    if not WINDOWS:
        with contextlib.suppress(OSError):
            os.kill(intPid, signal.SIGINT)
            return True
        return False
    # A process can only signal a console it is attached to, so a short-lived helper does it.
    lstCommand = [sys.executable] if is_frozen() else [sys.executable, "-m", "xkpal"]
    try:
        objDone = subprocess.run(
            [*lstCommand, HELPER_FLAG, str(intPid)],
            timeout=20,
            creationflags=subprocess.DETACHED_PROCESS,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return objDone.returncode == 0


def helper(intPid: int) -> int:
    """Runs inside the helper process on Windows."""
    if not WINDOWS:
        return 1
    import ctypes

    objKernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    objKernel32.FreeConsole()
    if not objKernel32.AttachConsole(intPid):
        return 2
    objKernel32.SetConsoleCtrlHandler(None, True)
    intCtrlBreak = 1
    varWorked = objKernel32.GenerateConsoleCtrlEvent(intCtrlBreak, intPid)
    objKernel32.FreeConsole()
    return 0 if varWorked else 3
