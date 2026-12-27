"""The fence on Windows: the server runs with fewer rights than the user who starts it.

Windows gives every program a trust level. A program with the low level can write only where that is allowed on
purpose, which is how browsers guard the pages they show. The server's folder gets that permission. Everything else,
like documents, the desktop, other programs and the registry, cannot be changed by the server or its mods.
It can still read what every program of this user can read. Someone who wants that closed too should use a container.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
from ctypes import POINTER, byref, sizeof
from pathlib import Path
from typing import IO, Any

from ..layout import WINDOWS
from ..process import Child, LaunchError
from .base import WayError, ask, last_line

_LOW, _ADMINS = "S-1-16-4096", "S-1-5-32-544"
_TOKEN_RIGHTS = 0x0001 | 0x0002 | 0x0008 | 0x0080  # Give to a program, copy, read, and change its defaults.
_DROP_PRIVILEGES = 0x1
_INTEGRITY, _INTEGRITY_GROUP = 25, 0x20
_USE_HANDLES = 0x100
_UNICODE_ENVIRONMENT = 0x400
_STILL_ACTIVE, _WAIT_TIMEOUT, _FOREVER = 259, 258, 0xFFFFFFFF


class _SidAndAttributes(ctypes.Structure):
    """SID_AND_ATTRIBUTES: a group and what it counts for."""

    _fields_ = (("ptrSid", ctypes.c_void_p), ("intAttributes", ctypes.c_uint32))


class _StartupInfo(ctypes.Structure):
    """STARTUPINFOW: where the program's output goes."""

    _fields_ = (
        ("intSize", ctypes.c_uint32),
        ("strReserved", ctypes.c_wchar_p),
        ("strDesktop", ctypes.c_wchar_p),
        ("strTitle", ctypes.c_wchar_p),
        ("arrPlace", ctypes.c_uint32 * 7),
        ("intFlags", ctypes.c_uint32),
        ("intShow", ctypes.c_uint16),
        ("intMore", ctypes.c_uint16),
        ("ptrMore", ctypes.c_void_p),
        ("ptrInput", ctypes.c_void_p),
        ("ptrOutput", ctypes.c_void_p),
        ("ptrErrors", ctypes.c_void_p),
    )


class _ProcessInformation(ctypes.Structure):
    """PROCESS_INFORMATION: the new program."""

    _fields_ = (
        ("ptrProcess", ctypes.c_void_p),
        ("ptrThread", ctypes.c_void_p),
        ("intPid", ctypes.c_uint32),
        ("intThread", ctypes.c_uint32),
    )


def _libraries() -> tuple[Any, Any]:
    """The two parts of Windows this needs, told that handles are as wide as an address."""
    objKernel32: Any = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    objAdvapi32: Any = ctypes.WinDLL("advapi32", use_last_error=True)  # type: ignore[attr-defined]
    objKernel32.GetCurrentProcess.restype = ctypes.c_void_p
    objKernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
    objKernel32.LocalFree.argtypes = (ctypes.c_void_p,)
    objKernel32.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    objKernel32.GetExitCodeProcess.argtypes = (ctypes.c_void_p, POINTER(ctypes.c_uint32))
    objAdvapi32.OpenProcessToken.argtypes = (ctypes.c_void_p, ctypes.c_uint32, POINTER(ctypes.c_void_p))
    objAdvapi32.ConvertStringSidToSidW.argtypes = (ctypes.c_wchar_p, POINTER(ctypes.c_void_p))
    objAdvapi32.CreateRestrictedToken.argtypes = (
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_void_p,
        POINTER(ctypes.c_void_p),
    )
    objAdvapi32.SetTokenInformation.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32)
    objAdvapi32.GetLengthSid.argtypes = (ctypes.c_void_p,)
    objAdvapi32.CreateProcessAsUserW.argtypes = (
        ctypes.c_void_p,
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.c_uint32,
        ctypes.c_wchar_p,
        ctypes.c_wchar_p,
        POINTER(_StartupInfo),
        POINTER(_ProcessInformation),
    )
    return objKernel32, objAdvapi32


def _check(varWorked: object, strWhat: str) -> None:
    """Stops with Windows' own words when a step was refused."""
    if not varWorked:
        intError = ctypes.get_last_error()  # type: ignore[attr-defined]
        strWords = ctypes.FormatError(intError).strip()  # type: ignore[attr-defined]
        raise LaunchError(f"The sandbox could not {strWhat}: {strWords}")


class LowChild:
    """A program that was started with fewer rights. It can be waited for like any other."""

    def __init__(self, objKernel32: Any, ptrProcess: int, intPid: int) -> None:
        """Holds on to the program, so that its exit code can be read."""
        self._objKernel32 = objKernel32
        self._ptrProcess: int | None = ptrProcess
        self._intPid = intPid
        self._intCode: int | None = None

    @property
    def pid(self) -> int:
        """Its number."""
        return self._intPid

    def poll(self) -> int | None:
        """The code it ended with, or None while it runs."""
        if self._intCode is None and self._objKernel32.WaitForSingleObject(self._ptrProcess, 0) != _WAIT_TIMEOUT:
            intCode = ctypes.c_uint32(_STILL_ACTIVE)
            self._objKernel32.GetExitCodeProcess(self._ptrProcess, byref(intCode))
            self._intCode = intCode.value
            self._objKernel32.CloseHandle(self._ptrProcess)
            self._ptrProcess = None
        return self._intCode

    def wait(self, timeout: float | None = None) -> int:
        """Waits until it ended."""
        if self._intCode is None:
            intLimit = _FOREVER if timeout is None else int(timeout * 1000)
            if self._objKernel32.WaitForSingleObject(self._ptrProcess, intLimit) == _WAIT_TIMEOUT:
                raise subprocess.TimeoutExpired("PalServer", timeout or 0)
        return self.poll() or 0


class LowRights:
    """Starts the server with the low trust level."""

    def __init__(self, pthServer: Path) -> None:
        """Knows the only folder the server may write in."""
        self.pthServer = pthServer

    def problem(self) -> str:
        """There is nothing to install. Windows itself does this."""
        return "" if WINDOWS else "This sandbox is part of Windows."

    def wrap(self, lstCommand: list[str], dicExtra: dict[str, str]) -> tuple[list[str], dict[str, str]]:
        """Gives the server a folder for short-lived files that it may write in."""
        pthTemp = self.pthServer / "temp"
        pthTemp.mkdir(exist_ok=True)
        return lstCommand, {**dicExtra, "TEMP": str(pthTemp), "TMP": str(pthTemp)}

    def launch(self, lstCommand: list[str], pthFolder: Path, dicExtra: dict[str, str], filOutput: IO[bytes]) -> Child | None:
        """Opens the server's folder for it, makes a pass with fewer rights, and starts the server with that."""
        mark_folder(self.pthServer, "low")
        objKernel32, objAdvapi32 = _libraries()
        ptrPass = _weak_pass(objKernel32, objAdvapi32)
        try:
            return _start(objKernel32, objAdvapi32, ptrPass, lstCommand, pthFolder, {**os.environ, **dicExtra}, filOutput)
        finally:
            objKernel32.CloseHandle(ptrPass)


def mark_folder(pthFolder: Path, strLevel: str) -> None:
    """Says from which trust level on a program may write in a folder: low for the sandbox, medium is normal."""
    intCode, strOutput = ask(
        ["icacls", str(pthFolder), "/setintegritylevel", f"(OI)(CI){strLevel}", "/T", "/C", "/Q"], dblLimit=300
    )
    if intCode:
        raise WayError(f"Windows did not let the sandbox into the server's folder: {last_line(strOutput)}")


def _weak_pass(objKernel32: Any, objAdvapi32: Any) -> ctypes.c_void_p:
    """A copy of this app's own pass, without the administrator, without privileges and with the low level."""
    ptrMine, ptrWeak = ctypes.c_void_p(), ctypes.c_void_p()
    ptrAdmins, ptrLow = ctypes.c_void_p(), ctypes.c_void_p()
    _check(
        objAdvapi32.OpenProcessToken(objKernel32.GetCurrentProcess(), _TOKEN_RIGHTS, byref(ptrMine)), "read its own rights"
    )
    try:
        _check(objAdvapi32.ConvertStringSidToSidW(_ADMINS, byref(ptrAdmins)), "find the administrators")
        _check(objAdvapi32.ConvertStringSidToSidW(_LOW, byref(ptrLow)), "find the low level")
        objAdmins = _SidAndAttributes(ptrAdmins, 0)
        _check(
            objAdvapi32.CreateRestrictedToken(
                ptrMine, _DROP_PRIVILEGES, 1, byref(objAdmins), 0, None, 0, None, byref(ptrWeak)
            ),
            "give up rights",
        )
        objLevel = _SidAndAttributes(ptrLow, _INTEGRITY_GROUP)
        intSize = sizeof(objLevel) + objAdvapi32.GetLengthSid(ptrLow)
        _check(objAdvapi32.SetTokenInformation(ptrWeak, _INTEGRITY, byref(objLevel), intSize), "take the low level")
        return ptrWeak
    except BaseException:
        if ptrWeak:
            objKernel32.CloseHandle(ptrWeak)
        raise
    finally:
        objKernel32.CloseHandle(ptrMine)
        for ptrSid in (ptrAdmins, ptrLow):
            objKernel32.LocalFree(ptrSid)


def _start(
    objKernel32: Any,
    objAdvapi32: Any,
    ptrPass: ctypes.c_void_p,
    lstCommand: list[str],
    pthFolder: Path,
    dicAll: dict[str, str],
    filOutput: IO[bytes],
) -> LowChild:
    """Starts a program with another pass, without a window, and with its output going to a file."""
    import msvcrt

    objStart, objMade = _StartupInfo(), _ProcessInformation()
    objStart.intSize, objStart.intFlags = sizeof(objStart), _USE_HANDLES
    # Two names that differ only in capitals are one name to Windows, and the block has to be in order.
    dicNames = {strName.upper(): f"{strName}={strValue}" for strName, strValue in dicAll.items()}
    strBlock = "\0".join(dicNames[strName] for strName in sorted(dicNames)) + "\0\0"
    strLine = ctypes.create_unicode_buffer(subprocess.list2cmdline(lstCommand))
    intFlags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW | _UNICODE_ENVIRONMENT
    with open(os.devnull, "rb") as filInput:  # noqa: PTH123
        lstHandles = [msvcrt.get_osfhandle(filItem.fileno()) for filItem in (filInput, filOutput)]  # type: ignore[attr-defined]
        for intHandle in lstHandles:
            os.set_handle_inheritable(intHandle, True)  # type: ignore[attr-defined]
        objStart.ptrInput, objStart.ptrOutput, objStart.ptrErrors = lstHandles[0], lstHandles[1], lstHandles[1]
        try:
            varWorked = objAdvapi32.CreateProcessAsUserW(
                ptrPass, None, strLine, None, None, True, intFlags, strBlock, str(pthFolder), byref(objStart), byref(objMade)
            )
            _check(varWorked, "start the server")
        finally:
            os.set_handle_inheritable(lstHandles[1], False)  # type: ignore[attr-defined]
    objKernel32.CloseHandle(objMade.ptrThread)
    return LowChild(objKernel32, objMade.ptrProcess, objMade.intPid)
