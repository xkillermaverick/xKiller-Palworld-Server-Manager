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


def ask_to_close(pid: int) -> bool:
    if not WINDOWS:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGINT)
            return True
        return False
    # A process can only signal a console it is attached to, so a short-lived helper does it.
    command = [sys.executable] if is_frozen() else [sys.executable, "-m", "xkpal"]
    try:
        done = subprocess.run(
            [*command, HELPER_FLAG, str(pid)],
            timeout=20,
            creationflags=subprocess.DETACHED_PROCESS,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def helper(pid: int) -> int:
    """Runs inside the helper process on Windows."""
    if not WINDOWS:
        return 1
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.FreeConsole()
    if not kernel32.AttachConsole(pid):
        return 2
    kernel32.SetConsoleCtrlHandler(None, True)
    ctrl_break = 1
    worked = kernel32.GenerateConsoleCtrlEvent(ctrl_break, pid)
    kernel32.FreeConsole()
    return 0 if worked else 3
