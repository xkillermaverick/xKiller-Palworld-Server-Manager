"""Says what kind of disk a folder is on. Slow ones with spinning plates can harm a world."""

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path

# Disks of computers that only exist inside another one. What they say about themselves means nothing.
_PRETENDED = ("qemu", "vmware", "virtio", "msft", "vbox", "xen", "google", "amazon", "red hat")


def spins(pthPlace: Path) -> bool | None:
    """Says if the folder is on a hard disk with spinning plates. None when the system does not know."""
    with contextlib.suppress(OSError, ValueError, AttributeError):
        if sys.platform == "win32":
            return _spins_on_windows(pthPlace)
        if sys.platform.startswith("linux"):
            return _spins_on_linux(pthPlace)
    return None


def _spins_on_linux(pthPlace: Path, pthSystem: Path = Path("/sys/dev/block")) -> bool | None:
    """Linux has a small file for each disk that says so."""
    intDevice = pthPlace.stat().st_dev
    # A partition has no answer of its own, but the disk above it has.
    pthDisk = (pthSystem / f"{os.major(intDevice)}:{os.minor(intDevice)}").resolve(strict=True)
    for pthLevel in (pthDisk, pthDisk.parent):
        pthAnswer = pthLevel / "queue" / "rotational"
        if pthAnswer.is_file():
            if pthLevel.name.startswith(("vd", "xvd", "loop", "dm-", "md")) or _pretended(pthLevel):
                return None
            return pthAnswer.read_text(encoding="ascii").strip() == "1"
    return None


def _pretended(pthDisk: Path) -> bool:
    """Says if the disk belongs to a computer inside another one."""
    strWords = ""
    for strName in ("vendor", "model"):
        with contextlib.suppress(OSError):
            strWords += (pthDisk / "device" / strName).read_text(encoding="utf-8", errors="replace").lower()
    return any(strMaker in strWords for strMaker in _PRETENDED)


def _spins_on_windows(pthPlace: Path) -> bool | None:
    """Windows knows if the disk needs time to move to another place, and tells everybody."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import byref, c_byte, c_uint32, c_void_p, c_wchar_p, sizeof

    class Question(ctypes.Structure):
        """What is asked about the disk."""

        _fields_ = (("intWhat", c_uint32), ("intKind", c_uint32), ("bytMore", c_byte * 4))

    class Answer(ctypes.Structure):
        """What the disk says."""

        _fields_ = (("intVersion", c_uint32), ("intSize", c_uint32), ("bytSpins", c_byte))

    strDrive = pthPlace.absolute().drive
    if len(strDrive) != 2:
        return None
    objKernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    objKernel32.CreateFileW.argtypes = (c_wchar_p, c_uint32, c_uint32, c_void_p, c_uint32, c_uint32, c_void_p)
    objKernel32.CreateFileW.restype = c_void_p
    ptrDisk = objKernel32.CreateFileW(f"\\\\.\\{strDrive}", 0, 3, None, 3, 0, None)
    if ptrDisk in (None, c_void_p(-1).value):
        return None
    try:
        # 7 is the question about moving parts.
        objQuestion, objAnswer, intLength = Question(intWhat=7), Answer(), c_uint32()
        blnTold = objKernel32.DeviceIoControl(
            c_void_p(ptrDisk),
            c_uint32(0x2D1400),
            byref(objQuestion),
            c_uint32(sizeof(objQuestion)),
            byref(objAnswer),
            c_uint32(sizeof(objAnswer)),
            byref(intLength),
            None,
        )
        return bool(objAnswer.bytSpins) if blnTold else None
    finally:
        objKernel32.CloseHandle(c_void_p(ptrDisk))
