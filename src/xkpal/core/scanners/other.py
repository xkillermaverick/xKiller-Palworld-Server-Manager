"""The antivirus of this computer, when it is not Microsoft's: asked in the way its maker or Windows offers.

Some come with a program for the command line: ESET, Kaspersky, Avast, AVG, Bitdefender for businesses and Emsisoft.
They are always told to change nothing, because this app holds a file back itself. All the others are asked through
AMSI, the common door of Windows, where an antivirus registers itself. An answer nobody understands is no answer.

The commands and their codes are from the makers' own pages: help.eset.com "Command line scanner",
support.kaspersky.com "SCAN" and "Return codes of the command line", businesshelp.avast.com "Command-Line Updates and
Scans", bitdefender.com "Using the command line interface", emsisoft.com/software/cmd and learn.microsoft.com
"AmsiScanBuffer". Not tried yet with a real one of them.
"""

from __future__ import annotations

import ctypes
import mmap
import os
import re
import sys
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from ..layout import WINDOWS
from ..tasks import Task
from .base import ScannerError, Threat, ask

# shortcut: larger files are not handed to the door, which takes one piece of memory at a time. The game's own files
# are that large; the antivirus looks at them when the server opens them.
LARGEST = 512 * 1024**2
DETECTED = 32768  # From here on AMSI means malware. 0x4000 to 0x4FFF: an administrator does not want it here.
FOUND = "Something harmful"


def _by_code(*intBad: int) -> Callable[[int, str], bool | None]:
    """Reads an answer that is only a number: zero is clean, these are not, and any other says nothing."""
    return lambda intCode, _strSaid: False if intCode == 0 else True if intCode in intBad else None


def _count(strSaid: str, strWhat: str) -> int:
    """A number in Bitdefender's summary, or -1 when it is not there."""
    objMatch = re.search(re.escape(strWhat) + r"\s*:\s*(\d{1,9})", strSaid, re.IGNORECASE)
    return int(objMatch[1]) if objMatch else -1


def _in_words(intCode: int, strSaid: str) -> bool | None:
    """Reads Bitdefender's summary. It always ends with zero, so only its words count, and only when it scanned."""
    if intCode or _count(strSaid, "Scanned items") < 1 or _count(strSaid, "Remaining issues") < 0:
        return None
    return _count(strSaid, "Remaining issues") > 0 or _count(strSaid, "Resolved issues") > 0


@dataclass(frozen=True, slots=True)
class Maker:
    """An antivirus with a program for the command line. The answer: found something, clean, or None for no answer."""

    strName: str
    strProgram: str
    lstWords: tuple[str, ...]
    fncRead: Callable[[int, str], bool | None]


MAKERS = (
    Maker("ESET", "ESET/*/ecls.exe", ("/clean-mode=none", "/no-quarantine", "{}"), _by_code(1, 50)),
    Maker("Kaspersky", "Kaspersky Lab/*/avp.com", ("SCAN", "{}", "/i0"), _by_code(101, 102)),
    Maker("Avast", "AVAST Software/Avast/ashCmd.exe", ("{}", "/_", "/a", "/p=4"), _by_code(1)),
    Maker("AVG", "AVG/Antivirus/ashCmd.exe", ("{}", "/_", "/a", "/p=4"), _by_code(1)),
    Maker(
        "Bitdefender",
        "Bitdefender/Endpoint Security/product.console.exe",
        (
            "/c",
            "FileScan.OnDemand.RunScanTask",
            "custom",
            "path={}",
            "infectedAction1=ignore",
            "infectedAction2=ignore",
            "smartScan=false",
        ),
        _in_words,
    ),
    Maker("Emsisoft", "Emsisoft Anti-Malware/a2cmd.exe", ("/f={}",), _by_code(1)),
)


def _roots() -> list[Path]:
    """The folders for programs. Only an administrator can put one there."""
    lstNames = ("PROGRAMFILES", "PROGRAMFILES(X86)") if WINDOWS else ()
    return [Path(os.environ[strName]) for strName in lstNames if os.environ.get(strName)]


def programs(lstRoots: Sequence[Path] | None = None) -> list[tuple[Maker, Path]]:
    """The makers whose own program is on this computer, with its place."""
    lstFound = []
    for objMaker in MAKERS:
        for pthRoot in _roots() if lstRoots is None else lstRoots:
            # A folder with a version in its name: the newest one.
            lstHere = sorted(pthRoot.glob(objMaker.strProgram), reverse=True) if pthRoot.is_dir() else []
            if lstHere:
                lstFound.append((objMaker, lstHere[0]))
                break
    return lstFound


def doors() -> list[str]:
    """Who registered at the common door of Windows, without Microsoft: the folder each one lives in."""
    if sys.platform != "win32":
        return []
    import winreg

    def value(strKey: str) -> str:
        """The unnamed value of a key, with the names of folders filled in."""
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, strKey) as objKey:
            return os.path.expandvars(str(winreg.QueryValueEx(objKey, "")[0])).strip('"')

    lstNames = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\AMSI\Providers") as objAll:
            lstIds = [winreg.EnumKey(objAll, intAt) for intAt in range(winreg.QueryInfoKey(objAll)[0])]
    except OSError:
        return []
    for strId in lstIds:
        try:
            lstParts = Path(value(rf"SOFTWARE\Classes\CLSID\{strId}\InprocServer32")).parts
        except OSError:
            continue
        if len(lstParts) > 2 and not any("Windows Defender" in strPart for strPart in lstParts):
            lstNames.append(lstParts[2])
    return list(dict.fromkeys(lstNames))


def read_door(intHow: int, intSaid: int) -> bool | None:
    """What a number of the door means: found something, clean, or None when it did not work."""
    if intHow != 0:
        return None
    return intSaid >= DETECTED or 0x4000 <= intSaid <= 0x4FFF


def _through_door(pthFile: Path) -> bool | None:
    """Shows one file to whoever stands at the common door of Windows."""
    if sys.platform != "win32":
        return None
    intSize = pthFile.stat().st_size
    if intSize == 0:
        return False
    objDoor = ctypes.WinDLL("amsi.dll", winmode=0x800)  # Only from Windows' own folder.
    objHandle, intSaid = ctypes.c_void_p(), ctypes.c_int()
    objDoor.AmsiScanBuffer.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_ulong,
        ctypes.c_wchar_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    objDoor.AmsiUninitialize.argtypes = [ctypes.c_void_p]
    if objDoor.AmsiInitialize("xKiller Palworld", ctypes.byref(objHandle)):
        return None
    try:
        # ACCESS_COPY because ctypes only takes memory that may be written. The file itself stays as it is.
        with pthFile.open("rb") as filIn, mmap.mmap(filIn.fileno(), 0, access=mmap.ACCESS_COPY) as objMap:
            objBytes = (ctypes.c_char * intSize).from_buffer(objMap)
            try:
                intHow = objDoor.AmsiScanBuffer(
                    objHandle, ctypes.addressof(objBytes), intSize, pthFile.name, None, ctypes.byref(intSaid)
                )
            finally:
                del objBytes
        return read_door(intHow, intSaid.value)
    finally:
        objDoor.AmsiUninitialize(objHandle)


def _files(pthPlace: Path) -> Iterator[Path]:
    """The file itself, or every file in a folder that the door can take."""
    if pthPlace.is_file():
        yield pthPlace
        return
    for pthFile in pthPlace.rglob("*"):
        if pthFile.is_file() and not pthFile.is_symlink() and pthFile.stat().st_size <= LARGEST:
            yield pthFile


class OtherAntivirus:
    """Asks the antivirus that took the place of Microsoft's, whichever it is."""

    strId = "antivirus"

    @property
    def strName(self) -> str:
        """Its name, for the list of what was scanned."""
        lstNames = [objMaker.strName for objMaker, _ in programs()] or doors()
        return lstNames[0] if lstNames else "Another antivirus"

    def problem(self) -> str:
        """Why it cannot be used here."""
        return "" if programs() or doors() else "None was found that can be asked."

    def scan(self, lstPlaces: Sequence[Path], objTask: Task) -> list[Threat]:
        """Looks at each place in turn."""
        lstFound: list[Threat] = []
        for pthPlace in lstPlaces:
            lstHere = self._own(pthPlace, objTask)
            if lstHere is None:
                lstHere = self._door(pthPlace, objTask)
            if lstHere is None:
                raise ScannerError(self.problem() or "It did not answer.")
            lstFound += lstHere
        return lstFound

    def _own(self, pthPlace: Path, objTask: Task) -> list[Threat] | None:
        """Asks the maker's own program. None: there is none, or its answer makes no sense."""
        for objMaker, pthProgram in programs():
            lstCommand = [str(pthProgram), *(strWord.replace("{}", str(pthPlace)) for strWord in objMaker.lstWords)]
            try:
                blnBad = objMaker.fncRead(*ask(lstCommand, objTask))
            except ScannerError:
                continue
            if blnBad is None:
                continue
            if not blnBad:
                return []
            # It only says that there is something. In a folder, ask again about each part to find out which.
            lstParts = sorted(pthPlace.iterdir()) if pthPlace.is_dir() else []
            lstBad = [objThreat for pthPart in lstParts for objThreat in self._own(pthPart, objTask) or []]
            return lstBad or [Threat(pthPlace, FOUND)]
        return None

    @staticmethod
    def _door(pthPlace: Path, objTask: Task) -> list[Threat] | None:
        """Asks through the common door, file by file."""
        if not doors():
            return None
        lstFound = []
        for pthFile in _files(pthPlace):
            objTask.check()
            blnBad = _through_door(pthFile)
            if blnBad is None:
                return None
            if blnBad:
                lstFound.append(Threat(pthFile, FOUND))
        return lstFound
