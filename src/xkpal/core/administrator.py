"""Administrator rights on Windows: who has them, and how to ask for them.

Windows shows its own question every time, and the user may always say no.
"""

from __future__ import annotations

import ctypes
import functools
import os
import subprocess
import sys
from ctypes import Structure, byref, c_int, c_uint32, c_void_p, c_wchar_p, sizeof

from .layout import WINDOWS, of_windows

_ADMINS = "S-1-5-32-544"
_KEEP_PROCESS, _NO_MESSAGES, _CANCELLED = 0x40, 0x400, 1223
_HIDDEN, _NORMAL = 0, 1
_LONGEST = 600_000


class NotAllowed(RuntimeError):
    """Windows, or the user, said no."""


def all_rights() -> bool:
    """Says if this app may change everything on this computer."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin()) if WINDOWS else os.geteuid() == 0
    except (AttributeError, OSError):
        return False


@functools.cache
def may_ask() -> bool:
    """Says if this user is an administrator, who only has to agree. Anybody else needs the password of another account.

    An app that runs as another account would not find the settings of this one, so that is not offered.
    """
    if not WINDOWS:
        return False
    try:
        varResult = subprocess.run(
            [of_windows("whoami.exe"), "/groups", "/fo", "csv", "/nh"],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=15,
            creationflags=subprocess.CREATE_NO_WINDOW,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return _ADMINS in varResult.stdout


class _ShellJob(Structure):
    """What Windows wants to know before it starts a program with more rights."""

    _fields_ = (
        ("intSize", c_uint32),
        ("intMask", c_uint32),
        ("ptrWindow", c_void_p),
        ("strVerb", c_wchar_p),
        ("strFile", c_wchar_p),
        ("strParameters", c_wchar_p),
        ("strFolder", c_wchar_p),
        ("intShow", c_int),
        ("ptrInstance", c_void_p),
        ("ptrList", c_void_p),
        ("strClass", c_wchar_p),
        ("ptrKey", c_void_p),
        ("intHotKey", c_uint32),
        ("ptrIcon", c_void_p),
        ("ptrProcess", c_void_p),
    )


def run_as_administrator(lstCommand: list[str], *, blnWait: bool = True) -> None:
    """Starts a program as administrator, after Windows has asked. Waits until it is done, unless it is one with a window."""
    if sys.platform != "win32":
        raise NotAllowed("Only Windows can do this.")
    objJob = _ShellJob(
        intMask=_KEEP_PROCESS | _NO_MESSAGES,
        strVerb="runas",
        strFile=lstCommand[0],
        strParameters=subprocess.list2cmdline(lstCommand[1:]),
        intShow=_HIDDEN if blnWait else _NORMAL,
    )
    objJob.intSize = sizeof(objJob)
    objShell32, objKernel32 = ctypes.WinDLL("shell32", use_last_error=True), ctypes.WinDLL("kernel32")
    if not objShell32.ShellExecuteExW(byref(objJob)):
        intCode = ctypes.get_last_error()
        raise NotAllowed(
            "Nothing was changed." if intCode == _CANCELLED else f"Windows refused: {ctypes.FormatError(intCode).strip()}"
        )
    if not objJob.ptrProcess:
        raise NotAllowed("Windows did not say what became of it.")
    objKernel32.WaitForSingleObject.argtypes = (c_void_p, c_uint32)
    objKernel32.CloseHandle.argtypes = (c_void_p,)
    if blnWait:
        objKernel32.WaitForSingleObject(objJob.ptrProcess, _LONGEST)
    objKernel32.CloseHandle(objJob.ptrProcess)
