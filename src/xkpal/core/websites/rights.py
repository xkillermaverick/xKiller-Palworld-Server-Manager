"""Who may change the files of a website: finds what is open to everybody, repairs it, and can go back.

The usual rules: folders 755, files 644, and files with passwords 600. PHP runs as the user who owns the files here, so
it can still write where it needs to. On Windows the lists of the system take the place of the numbers.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import re
import stat
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from ..files import read_json, write_json
from ..layout import WINDOWS
from ..programs import run_long
from ..tasks import Task

FOLDER, FILE, SECRET = 0o755, 0o644, 0o600
_MOST = 200_000  # Files that are looked at. A website with more is no website.
_KEPT = 5  # How many repairs can be undone.
# Files with passwords in them, by their usual names.
SECRETS = re.compile(
    r"(^|/)(\.env(\..+)?|wp-config\.php|configuration\.php|config\.inc\.php|settings\.php|local\.xml|parameters\.ya?ml|"
    r"auth\.json|id_rsa|id_ed25519|[^/]+\.(key|pem|pfx|p12))$",
    re.IGNORECASE,
)


# What each kind of mistake means for the owner of the website.
WORDS = {
    "everybody": "Every user of this computer can change it.",
    "read": "It has passwords in it, and others on this computer can read it.",
    "leads": "It leads to a place outside of the folder.",
    "cannot": "The website cannot read it.",
}


@dataclass(frozen=True, slots=True)
class Wrong:
    """One file or folder whose rights are too wide, or that leads somewhere else."""

    strPath: str
    # "everybody" can change it, a file with passwords can be "read" by others, it "leads" out of the folder, or the
    # website "cannot" read it itself.
    strWhat: str
    intHave: int = 0
    intShould: int = 0


def walk(pthFolder: Path) -> Iterator[Path]:
    """Everything in a website, without following links to other places."""
    lstOpen, intSeen = [pthFolder], 0
    while lstOpen:
        with contextlib.suppress(OSError), os.scandir(lstOpen.pop()) as itrInside:
            for objOne in itrInside:
                intSeen += 1
                if intSeen > _MOST:
                    return
                yield Path(objOne.path)
                if objOne.is_dir(follow_symlinks=False):
                    lstOpen.append(Path(objOne.path))


def _should(strName: str, intHave: int, *, blnFolder: bool) -> int:
    """The rights something ought to have. What is stricter than that stays as it is."""
    if blnFolder:
        return FOLDER if intHave & 0o022 or intHave & 0o700 != 0o700 else intHave
    if SECRETS.search(strName):
        return SECRET if intHave & 0o077 or not intHave & 0o400 else intHave
    # A program that may be started stays one.
    return FILE | (intHave & 0o100) if intHave & 0o022 or not intHave & 0o400 else intHave


def find(pthFolder: Path) -> list[Wrong]:
    """Everything that is not as it should be."""
    lstFound: list[Wrong] = []
    pthReal = pthFolder.resolve()
    for pthOne in (pthFolder, *walk(pthFolder)):
        strName = pthOne.relative_to(pthFolder).as_posix()
        with contextlib.suppress(OSError):
            if pthOne != pthFolder and pthOne.is_symlink():
                if not pthOne.resolve().is_relative_to(pthReal):
                    lstFound.append(Wrong(strName, "leads"))
                continue
            if WINDOWS:
                # A folder that is open to everybody opens everything in it, so only the folder is told.
                lstCrowds = crowds_that_write(_written(pthOne))
                if any(blnRight or pthOne == pthFolder for _strWho, blnRight in lstCrowds):
                    lstFound.append(Wrong(strName, "everybody"))
                continue
            objStat = pthOne.lstat()
            intHave = stat.S_IMODE(objStat.st_mode)
            intShould = _should(f"/{strName}", intHave, blnFolder=stat.S_ISDIR(objStat.st_mode))
            if intShould != intHave:
                strWhat = "everybody" if intHave & 0o022 else "read" if intHave & 0o077 else "cannot"
                lstFound.append(Wrong(strName, strWhat, intHave, intShould))
    return lstFound


# Who "everybody" is on Windows: everyone, nobody signed in, guests, everybody signed in, and all users.
_CROWDS = {"WD": "*S-1-1-0", "AN": "*S-1-5-7", "BG": "*S-1-5-32-546", "AU": "*S-1-5-11", "BU": "*S-1-5-32-545"}
_ENTRY = re.compile(r"\((A);([A-Z]*);([^;]*);[^;]*;[^;]*;([^;)]+)\)")
# The rights that let somebody write, delete or give rights away, as letters and as bits.
_CHANGING = ("FA", "GA", "GW", "FW", "WD", "WO", "DC", "LC", "SD")
_CHANGING_BITS = 0x2 | 0x4 | 0x40 | 0x10000 | 0x40000 | 0x80000 | 0x10000000 | 0x40000000


def crowds_that_write(strRights: str) -> list[tuple[str, bool]]:
    """Which groups of everybody may change something, from the way Windows writes rights down.

    Each comes with whether that was set right there, and not taken over from the folder around it.
    """
    lstFound: list[tuple[str, bool]] = []
    for _strKind, strFlags, strMay, strWho in _ENTRY.findall(strRights.partition("D:")[2].partition("S:")[0]):
        if strWho not in _CROWDS or "IO" in re.findall("..", strFlags):
            continue
        if strMay.startswith("0x"):
            blnWrites = bool(int(strMay, 16) & _CHANGING_BITS)
        else:
            blnWrites = any(strOne in _CHANGING for strOne in re.findall("..", strMay))
        if blnWrites:
            lstFound.append((strWho, "ID" not in re.findall("..", strFlags)))
    return lstFound


if sys.platform == "win32":
    from ctypes import wintypes

    _objRights = ctypes.WinDLL("advapi32", use_last_error=True)
    _objBase = ctypes.WinDLL("kernel32", use_last_error=True)
    _objBase.LocalFree.argtypes = (ctypes.c_void_p,)
    _objRights.GetFileSecurityW.argtypes = (
        wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
    )  # fmt: skip
    _objRights.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = (
        ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p,
    )  # fmt: skip

    def _written(pthOne: Path) -> str:
        """The rights of a file the way Windows writes them down, or nothing."""
        intWhat, intSize = 0x4, wintypes.DWORD(0)
        _objRights.GetFileSecurityW(str(pthOne), intWhat, None, 0, ctypes.byref(intSize))
        objRaw = ctypes.create_string_buffer(intSize.value or 1)
        if not _objRights.GetFileSecurityW(str(pthOne), intWhat, objRaw, intSize.value, ctypes.byref(intSize)):
            return ""
        ptrText = ctypes.c_void_p()
        if not _objRights.ConvertSecurityDescriptorToStringSecurityDescriptorW(
            objRaw, 1, intWhat, ctypes.byref(ptrText), None
        ):
            return ""
        try:
            return ctypes.wstring_at(ptrText.value or 0) if ptrText.value else ""
        finally:
            _objBase.LocalFree(ptrText)

else:

    def _written(_pthOne: Path) -> str:
        """Only Windows writes them down this way."""
        return ""


class Repair:
    """Sets the rights as they should be. What was there before is kept, so it can go back."""

    def __init__(self, pthOwn: Path) -> None:
        """``pthOwn`` is the folder of the app for one website."""
        self._pthPast = pthOwn / "rights"

    @property
    def past(self) -> list[Path]:
        """The repairs that can be undone, the newest first."""
        return sorted(self._pthPast.glob("*.json"), reverse=True) if self._pthPast.is_dir() else []

    def do(self, pthFolder: Path, lstWrong: list[Wrong]) -> int:
        """Repairs what can be repaired. Returns how many files and folders were changed."""
        lstWrong = [objOne for objOne in lstWrong if objOne.strWhat != "leads"]
        if not lstWrong:
            return 0
        self._pthPast.mkdir(parents=True, exist_ok=True)
        # Two repairs in one second must not write over each other, because the first one could not be undone then.
        strStamp = f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**9:09d}"
        if WINDOWS:
            pthSaved = self._pthPast / f"{strStamp}.saved"
            self._on_windows(pthFolder, lstWrong, pthSaved)
            write_json(self._pthPast / f"{strStamp}.json", {"folder": str(pthFolder), "saved": pthSaved.name})
            intDone = len(lstWrong)
        else:
            dicBefore: dict[str, int] = {}
            for objOne in lstWrong:
                pthOne = pthFolder / objOne.strPath
                with contextlib.suppress(OSError):
                    if not pthOne.is_symlink():
                        pthOne.chmod(objOne.intShould)
                        dicBefore[objOne.strPath] = objOne.intHave
            write_json(self._pthPast / f"{strStamp}.json", {"folder": str(pthFolder), "before": dicBefore})
            intDone = len(dicBefore)
        for pthOld in self.past[_KEPT:]:
            pthOld.unlink(missing_ok=True)
            pthOld.with_suffix(".saved").unlink(missing_ok=True)
        return intDone

    def _on_windows(self, pthFolder: Path, lstWrong: list[Wrong], pthSaved: Path) -> None:
        """Takes the right to change things from everybody. This user keeps all rights, and others may still read."""
        self._ask("icacls", str(pthFolder), "/save", str(pthSaved), "/T", "/C", "/L", "/Q")
        strMe = f"{os.environ.get('USERDOMAIN', '.')}\\{os.environ.get('USERNAME', '')}"
        for objOne in lstWrong:
            pthOne = pthFolder / objOne.strPath
            strDeep = "(OI)(CI)" if pthOne.is_dir() else ""
            # What it takes over from the folder around it becomes its own first. Otherwise it could not be taken away.
            self._ask("icacls", str(pthOne), "/inheritance:d", "/L", "/Q")
            self._ask("icacls", str(pthOne), "/grant", f"{strMe}:{strDeep}F", "/L", "/Q")
            self._ask("icacls", str(pthOne), "/remove:g", *_CROWDS.values(), "/L", "/Q")
            self._ask("icacls", str(pthOne), "/grant", f"{_CROWDS['BU']}:{strDeep}RX", "/L", "/Q")

    @staticmethod
    def _ask(*tupWords: str) -> None:
        """Lets the program of Windows change rights."""
        intCode, strSaid = run_long(list(tupWords), Task("Repairing"), dblLimit=600)
        if intCode:
            raise OSError(strSaid.strip()[-200:])

    def undo(self) -> int:
        """Puts the rights from before the last repair back. Returns how many there were."""
        if not self.past:
            return 0
        pthLast = self.past[0]
        varRaw = read_json(pthLast)
        if WINDOWS and isinstance(varRaw, dict):
            # The list has the names from the folder around the website on.
            pthSaved = pthLast.with_suffix(".saved")
            self._ask("icacls", str(Path(str(varRaw["folder"])).parent), "/restore", str(pthSaved), "/C", "/L", "/Q")
            pthLast.unlink(missing_ok=True)
            pthSaved.unlink(missing_ok=True)
            return 1
        dicBefore = varRaw.get("before") if isinstance(varRaw, dict) else None
        intDone = 0
        for strName, varMode in dicBefore.items() if isinstance(dicBefore, dict) else ():
            pthOne = Path(str(varRaw["folder"])) / str(strName)
            with contextlib.suppress(OSError, ValueError, TypeError):
                if not pthOne.is_symlink():
                    pthOne.chmod(int(varMode))
                    intDone += 1
        pthLast.unlink(missing_ok=True)
        return intDone
