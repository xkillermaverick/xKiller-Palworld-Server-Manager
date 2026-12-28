"""Says what kind of disk a folder is on, and which disk it is.

Slow ones with spinning plates can harm a world. A backup on the same disk as the world is gone together with it.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import psutil

if TYPE_CHECKING:
    import ctypes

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
    import ctypes
    from ctypes import c_byte, c_uint32

    class Question(ctypes.Structure):
        """What is asked about the disk."""

        _fields_ = (("intWhat", c_uint32), ("intKind", c_uint32), ("bytMore", c_byte * 4))

    class Answer(ctypes.Structure):
        """What the disk says."""

        _fields_ = (("intVersion", c_uint32), ("intSize", c_uint32), ("bytSpins", c_byte))

    # 7 is the question about moving parts.
    objAnswer = _ask_windows(pthPlace, 0x2D1400, Answer(), Question(intWhat=7))
    return bool(objAnswer.bytSpins) if objAnswer is not None else None


def _number_on_windows(pthPlace: Path) -> str:
    """Windows gives every disk a number. Empty when the drive has none, such as a folder on another computer."""
    import ctypes
    from ctypes import c_uint32

    class Answer(ctypes.Structure):
        """The number of the disk and of the part of it."""

        _fields_ = (("intKind", c_uint32), ("intDisk", c_uint32), ("intPart", c_uint32))

    objAnswer = _ask_windows(pthPlace, 0x2D1080, Answer())
    return f"{objAnswer.intKind}:{objAnswer.intDisk}" if objAnswer is not None else ""


def _ask_windows(pthPlace: Path, intWhat: int, objAnswer: Any, objQuestion: ctypes.Structure | None = None) -> Any:
    """Asks Windows one thing about the drive of a folder. None when there is no answer."""
    strDrive = pthPlace.absolute().drive
    if sys.platform != "win32" or len(strDrive) != 2:
        return None
    import ctypes
    from ctypes import byref, c_uint32, c_void_p, c_wchar_p, sizeof

    objKernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    objKernel32.CreateFileW.argtypes = (c_wchar_p, c_uint32, c_uint32, c_void_p, c_uint32, c_uint32, c_void_p)
    objKernel32.CreateFileW.restype = c_void_p
    ptrDisk = objKernel32.CreateFileW(f"\\\\.\\{strDrive}", 0, 3, None, 3, 0, None)
    if ptrDisk in (None, c_void_p(-1).value):
        return None
    try:
        intLength = c_uint32()
        blnTold = objKernel32.DeviceIoControl(
            c_void_p(ptrDisk),
            c_uint32(intWhat),
            byref(objQuestion) if objQuestion is not None else None,
            c_uint32(sizeof(objQuestion) if objQuestion is not None else 0),
            byref(objAnswer),
            c_uint32(sizeof(objAnswer)),
            byref(intLength),
            None,
        )
        return objAnswer if blnTold else None
    finally:
        objKernel32.CloseHandle(c_void_p(ptrDisk))


# Which disk it is


def _existing(pthPlace: Path) -> Path:
    """The folder itself, or the nearest one above it that is there already."""
    pthPlace = pthPlace.absolute()
    return next((pthOne for pthOne in (pthPlace, *pthPlace.parents) if pthOne.exists()), pthPlace)


def _disks_of(pthPlace: Path) -> frozenset[str]:
    """The disks a folder is really on. One drive can be spread over several. Empty when the system does not know."""
    pthReal = _existing(pthPlace).resolve()
    with contextlib.suppress(OSError, ValueError, AttributeError, psutil.Error, RuntimeError):
        if sys.platform == "win32":
            strNumber = _number_on_windows(pthReal)
            return frozenset({strNumber} if strNumber else ())
        if sys.platform.startswith("linux"):
            intDevice = pthReal.stat().st_dev
            return _under(Path(f"/sys/dev/block/{os.major(intDevice)}:{os.minor(intDevice)}").resolve(strict=True))
        # A Mac names its disks disk3s1: the first part of the third disk.
        lstParts = [
            (len(objPart.mountpoint), objPart.device)
            for objPart in psutil.disk_partitions(all=False)
            if pthReal.is_relative_to(objPart.mountpoint)
        ]
        mchName = re.match(r"/dev/(disk\d+)", max(lstParts)[1])
        return frozenset({mchName[1]} if mchName else ())
    return frozenset()


def _under(pthDevice: Path) -> frozenset[str]:
    """The real disks below a device of Linux. Encrypted, joined and split ones lie on others."""
    lstBelow = list((pthDevice / "slaves").iterdir()) if (pthDevice / "slaves").is_dir() else []
    if lstBelow:
        return frozenset[str]().union(*(_under(pthOne.resolve()) for pthOne in lstBelow))
    # A part of a disk lies in the folder of its disk.
    return frozenset({pthDevice.parent.name if (pthDevice / "partition").is_file() else pthDevice.name})


def apart(pthOne: Path, pthOther: Path) -> bool | None:
    """Says if two folders are on different disks, so that one stays when the other breaks. None when nobody knows."""
    setOne, setOther = _disks_of(pthOne), _disks_of(pthOther)
    return setOne.isdisjoint(setOther) if setOne and setOther else None


def roomiest_other(pthPlace: Path) -> Path | None:
    """The drive with the most free space on another disk than this folder, if the app may write there."""
    from .finder.folders import drives

    lstFound = []
    for pthDrive in drives():
        with contextlib.suppress(OSError):
            if apart(pthPlace, pthDrive) and os.access(pthDrive, os.W_OK):
                lstFound.append((shutil.disk_usage(pthDrive).free, pthDrive))
    return max(lstFound)[1] if lstFound else None
