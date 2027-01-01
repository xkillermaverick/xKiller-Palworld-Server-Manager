"""Asks a server to close the way Ctrl+C would, for when the REST API is off."""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess

from .layout import WINDOWS
from .paths import helper_command

HELPER_FLAG = "--ask-to-close"


def ask_to_close(intPid: int, *, blnBreak: bool = True) -> bool:
    """Asks the server to close the way Ctrl+C does, so that it saves first. ``blnBreak`` is for one in a group of its own."""
    if not WINDOWS:
        with contextlib.suppress(OSError):
            os.kill(intPid, signal.SIGINT)
            return True
        return False
    # A process can only signal a console it is attached to, so a short-lived helper does it.
    try:
        objDone = subprocess.run(
            helper_command(HELPER_FLAG, str(intPid), *([] if blnBreak else ["c"])),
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


def helper(intPid: int, blnBreak: bool = True) -> int:
    """Runs inside the helper process on Windows."""
    if not WINDOWS:
        return 1
    import ctypes

    objKernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    objKernel32.FreeConsole()
    if not objKernel32.AttachConsole(intPid):
        return 2
    objKernel32.SetConsoleCtrlHandler(None, True)
    # Ctrl+Break reaches a group. Ctrl+C only reaches everybody at that console, and this helper does not listen.
    varWorked = objKernel32.GenerateConsoleCtrlEvent(1, intPid) if blnBreak else objKernel32.GenerateConsoleCtrlEvent(0, 0)
    objKernel32.FreeConsole()
    return 0 if varWorked else 3
