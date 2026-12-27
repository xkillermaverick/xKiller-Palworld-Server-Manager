"""Talks to each system about speed and sleep, with the system's own interfaces.

Three things people notice: the app and the server are not slowed down while their windows are hidden, heavy work in
the background leaves the fast processor cores to the game, and the computer does not go to sleep with players on it.
Everything here is a favor asked of the system. When the system refuses, the app works all the same.
"""

from __future__ import annotations

import contextlib
import ctypes
import logging
import os
import shutil
import subprocess
import threading
from pathlib import Path

from .layout import LINUX, MAC, WINDOWS

logApp = logging.getLogger(__name__)

# macOS: how urgent a thread's work is. Utility work goes to the cores that use little power.
_QOS_UTILITY = 0x11
# macOS: keeps the app running at full speed while hidden, but still lets the Mac sleep.
_ACTIVITY = 0x00FFFFFF & ~(1 << 20)
_ASSERTION_ON, _UTF8 = 255, 0x08000100

# Windows: from processthreadsapi.h and winnt.h.
_POWER_THROTTLING, _THROTTLE_SPEED, _THROTTLE_TIMER = 4, 1, 4
_SET_INFORMATION = 0x0200
_PRIORITY_LOWEST = -2
_REQUEST_SYSTEM = 1

# Linux: asks the file system to share the data of two files until one of them changes.
_FICLONE = 0x40049409


# Files


def clone_file(pthSource: Path, pthTarget: Path) -> bool:
    """Copies a file at once and without using space, on file systems that can (APFS, Btrfs, XFS).

    Windows does this by itself when a file is copied the normal way. Says False when it was not possible.
    """
    try:
        if MAC:
            objLibrary = ctypes.CDLL(None, use_errno=True)
            return objLibrary.clonefile(os.fsencode(pthSource), os.fsencode(pthTarget), 0) == 0
        if LINUX:
            import fcntl

            with pthSource.open("rb") as filSource, pthTarget.open("xb") as filTarget:
                try:
                    fcntl.ioctl(filTarget.fileno(), _FICLONE, filSource.fileno())
                except OSError:
                    pthTarget.unlink()
                    return False
            shutil.copystat(pthSource, pthTarget)
            return True
    except (OSError, AttributeError):
        pass
    return False


def copy_file(pthSource: Path | str, pthTarget: Path | str) -> str:
    """Copies a file with its dates and rights, in the fastest way this computer has."""
    pthFrom, pthTo = Path(pthSource), Path(pthTarget)
    if pthTo.is_dir():
        pthTo /= pthFrom.name
    if pthFrom.is_symlink() or pthTo.exists() or not clone_file(pthFrom, pthTo):
        shutil.copy2(pthFrom, pthTo)
    return str(pthTo)


# Speed


def go_quiet() -> None:
    """Makes the thread that calls this give way to the game. Only for threads that end after their work."""
    with contextlib.suppress(OSError, AttributeError):
        if WINDOWS:
            objKernel = ctypes.WinDLL("kernel32", use_last_error=True)
            objKernel.GetCurrentThread.restype = ctypes.c_void_p
            objKernel.SetThreadPriority(ctypes.c_void_p(objKernel.GetCurrentThread()), _PRIORITY_LOWEST)
        elif MAC:
            ctypes.CDLL(None).pthread_set_qos_class_self_np(_QOS_UTILITY, 0)
        else:
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)


def quiet_process(intPid: int) -> None:
    """Makes another program give way to the game."""
    with contextlib.suppress(OSError, AttributeError):
        if MAC:
            # Also slows down its use of the disk, which plain priorities do not do.
            os.setpriority(os.PRIO_DARWIN_PROCESS, intPid, os.PRIO_DARWIN_BG)
        elif not WINDOWS:  # Windows gets this as a flag when the program starts.
            os.setpriority(os.PRIO_PROCESS, intPid, 10)


def full_speed(intPid: int = 0) -> bool:
    """Tells the system not to slow this app, or another program, down while no window of it can be seen.

    Windows 11 lowers the clock of hidden programs and makes their timers coarse, which a game server feels as lag.
    macOS does the same and calls it App Nap. Linux has nothing like it.
    """
    try:
        if WINDOWS:
            return _full_speed_windows(intPid)
        if MAC and not intPid:
            return _no_nap()
    except (OSError, AttributeError):
        logApp.debug("The system would not promise full speed", exc_info=True)
    return LINUX


class _Throttling(ctypes.Structure):
    """PROCESS_POWER_THROTTLING_STATE of Windows."""

    _fields_ = (("intVersion", ctypes.c_ulong), ("intControl", ctypes.c_ulong), ("intState", ctypes.c_ulong))


def _full_speed_windows(intPid: int) -> bool:
    """Switches both kinds of slowing down off for one program."""
    objKernel = ctypes.WinDLL("kernel32", use_last_error=True)
    objKernel.GetCurrentProcess.restype = objKernel.OpenProcess.restype = ctypes.c_void_p
    ptrProcess = objKernel.OpenProcess(_SET_INFORMATION, False, intPid) if intPid else objKernel.GetCurrentProcess()
    if not ptrProcess:
        return False
    try:
        for intControl in (_THROTTLE_SPEED | _THROTTLE_TIMER, _THROTTLE_SPEED):  # Windows 10 only knows the first one.
            objState = _Throttling(1, intControl, 0)
            tupState = (_POWER_THROTTLING, ctypes.byref(objState), ctypes.sizeof(objState))
            if objKernel.SetProcessInformation(ctypes.c_void_p(ptrProcess), *tupState):
                return True
        return False
    finally:
        if intPid:
            objKernel.CloseHandle(ctypes.c_void_p(ptrProcess))


_lstActivity: list[int] = []  # macOS counts the promise as over when its object is gone, so it is kept here.


def _no_nap() -> bool:
    """Asks macOS to keep App Nap away from this app for as long as it runs."""
    if _lstActivity:
        return True
    ctypes.CDLL("/System/Library/Frameworks/Foundation.framework/Foundation")
    objRuntime = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
    objRuntime.objc_getClass.restype = objRuntime.sel_registerName.restype = ctypes.c_void_p
    objRuntime.objc_getClass.argtypes = objRuntime.sel_registerName.argtypes = [ctypes.c_char_p]

    def send(ptrObject: int, bytMessage: bytes, *tupValues: object, lstTypes: tuple[type, ...] = ()) -> int:
        """Sends one message to an object of macOS. Each shape of message needs its own description."""
        fncSend = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, *lstTypes)(
            ctypes.cast(objRuntime.objc_msgSend, ctypes.c_void_p).value or 0
        )
        return fncSend(ptrObject, objRuntime.sel_registerName(bytMessage), *tupValues) or 0

    ptrText = objRuntime.objc_getClass(b"NSString")
    strWhy = b"Looks after a game server"
    ptrWhy = send(ptrText, b"stringWithUTF8String:", strWhy, lstTypes=(ctypes.c_char_p,))
    ptrProcess = send(objRuntime.objc_getClass(b"NSProcessInfo"), b"processInfo")
    ptrActivity = send(
        ptrProcess,
        b"beginActivityWithOptions:reason:",
        _ACTIVITY,
        ptrWhy,
        lstTypes=(ctypes.c_uint64, ctypes.c_void_p),
    )
    if not ptrActivity:
        return False
    _lstActivity.append(send(ptrActivity, b"retain"))
    return True


# Sleep


class _Reason(ctypes.Structure):
    """REASON_CONTEXT of Windows, with a plain sentence in it."""

    _fields_ = (("intVersion", ctypes.c_ulong), ("intFlags", ctypes.c_ulong), ("strWhy", ctypes.c_wchar_p))


class Awake:
    """Keeps the computer from going to sleep by itself. The screen may still turn off, and people can still send it
    to sleep on purpose. Ends by itself when the app ends, also after a crash."""

    def __init__(self, strWhy: str) -> None:
        """The reason is what the system shows when somebody looks up what keeps the computer awake."""
        self._strWhy = strWhy
        self._ptrRequest = 0
        self._intAssertion = 0
        self._prcHolder: subprocess.Popen[bytes] | None = None

    @property
    def held(self) -> bool:
        """Says if the computer is being kept awake."""
        blnHolder = self._prcHolder is not None and self._prcHolder.poll() is None
        return bool(self._ptrRequest or self._intAssertion or blnHolder)

    def hold(self) -> bool:
        """Begins. Says if it worked."""
        if self.held:
            return True
        try:
            if WINDOWS:
                self._hold_windows()
            elif MAC:
                self._hold_mac()
            else:
                self._hold_linux()
        except (OSError, AttributeError):
            logApp.warning("The computer could not be kept awake", exc_info=True)
        return self.held

    def _hold_windows(self) -> None:
        """A power request, which powercfg /requests lists with its reason."""
        objKernel = ctypes.WinDLL("kernel32", use_last_error=True)
        objKernel.PowerCreateRequest.restype = ctypes.c_void_p
        objReason = _Reason(0, 1, self._strWhy)
        ptrRequest = objKernel.PowerCreateRequest(ctypes.byref(objReason))
        if ptrRequest in (None, ctypes.c_void_p(-1).value):
            return
        if objKernel.PowerSetRequest(ctypes.c_void_p(ptrRequest), _REQUEST_SYSTEM):
            self._ptrRequest = ptrRequest
        else:
            objKernel.CloseHandle(ctypes.c_void_p(ptrRequest))

    def _hold_mac(self) -> None:
        """A power assertion, which pmset -g assertions lists with its reason."""
        objCore = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        objPower = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
        objCore.CFStringCreateWithCString.restype = ctypes.c_void_p
        objCore.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        objCore.CFRelease.argtypes = [ctypes.c_void_p]
        objPower.IOPMAssertionCreateWithName.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint32,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_uint32),
        ]
        lstTexts = [
            objCore.CFStringCreateWithCString(None, strText.encode(), _UTF8)
            for strText in ("PreventUserIdleSystemSleep", self._strWhy)
        ]
        intNumber = ctypes.c_uint32()
        try:
            if not objPower.IOPMAssertionCreateWithName(lstTexts[0], _ASSERTION_ON, lstTexts[1], ctypes.byref(intNumber)):
                self._intAssertion = intNumber.value
        finally:
            for ptrText in lstTexts:
                objCore.CFRelease(ptrText)

    def _hold_linux(self) -> None:
        """An inhibitor of systemd. It waits for this app to close its end of the pipe, which a crash does too."""
        strProgram, strWait = shutil.which("systemd-inhibit"), shutil.which("cat")
        if not strProgram or not strWait:
            return
        lstWords = ["--what=sleep:idle", "--who=xKiller Palworld Server Manager", f"--why={self._strWhy}", "--mode=block"]
        self._prcHolder = subprocess.Popen(
            [strProgram, *lstWords, strWait],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        # Without permission it ends at once.
        with contextlib.suppress(subprocess.TimeoutExpired):
            self._prcHolder.wait(0.5)

    def let_go(self) -> None:
        """Lets the computer sleep again."""
        if self._ptrRequest:
            objKernel = ctypes.WinDLL("kernel32", use_last_error=True)
            objKernel.CloseHandle(ctypes.c_void_p(self._ptrRequest))
            self._ptrRequest = 0
        if self._intAssertion:
            ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit").IOPMAssertionRelease(self._intAssertion)
            self._intAssertion = 0
        if self._prcHolder is not None:
            if self._prcHolder.stdin is not None:
                self._prcHolder.stdin.close()
            with contextlib.suppress(subprocess.TimeoutExpired):
                self._prcHolder.wait(3)
            self._prcHolder = None
