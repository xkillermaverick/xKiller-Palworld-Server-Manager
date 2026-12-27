"""Microsoft Defender, the scanner that comes with Windows."""

from __future__ import annotations

import os
import re
from collections.abc import Sequence
from pathlib import Path

from ..layout import WINDOWS
from ..tasks import Task
from .base import ScannerError, Threat, ask

PROGRAM = "MpCmdRun.exe"
# Service switched off, not running, or taken over by another antivirus program.
_OFF = ("800106ba", "80070422", "800106b5", "80070426")
_LINE = re.compile(r"^\s*(Threat|file|containerfile)\s*:\s*(.+?)\s*$", re.IGNORECASE)


def _version(pthFolder: Path) -> tuple[int, ...]:
    """The version in the name of a folder, to find the newest one."""
    return tuple(int(strPart) for strPart in re.findall(r"\d+", pthFolder.name))


def program() -> Path | None:
    """The newest program Defender has for the command line. Updates put theirs in a folder of their own."""
    if not WINDOWS:
        return None
    pthUpdates = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData")) / "Microsoft" / "Windows Defender" / "Platform"
    try:
        lstFolders = sorted((pthItem for pthItem in pthUpdates.iterdir() if pthItem.is_dir()), key=_version, reverse=True)
    except OSError:
        lstFolders = []
    lstFolders.append(Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Windows Defender")
    return next((pthItem / PROGRAM for pthItem in lstFolders if (pthItem / PROGRAM).is_file()), None)


def read(strOutput: str, pthPlace: Path) -> list[Threat]:
    """Finds the threats in what Defender says. A file inside a package is counted as the package."""
    lstFound: list[Threat] = []
    strThreat = ""
    for strLine in strOutput.splitlines():
        objMatch = _LINE.match(strLine)
        if objMatch is None:
            continue
        strWord, strValue = objMatch[1].lower(), objMatch[2]
        if strWord == "threat":
            strThreat = strValue
            lstFound.append(Threat(pthPlace, strThreat))
        elif strThreat:
            pthFile = Path(strValue.partition("->")[0].strip())
            # The first place replaces the general one, and more places are added.
            if lstFound[-1] == Threat(pthPlace, strThreat):
                lstFound.pop()
            if Threat(pthFile, strThreat) not in lstFound:
                lstFound.append(Threat(pthFile, strThreat))
    return lstFound


class Defender:
    """Asks Defender about files without letting it change them, so that this app can hold them back."""

    strId = "defender"
    strName = "Microsoft Defender"

    def problem(self) -> str:
        """Why it cannot be used here."""
        return "" if program() else "It is not on this computer." if WINDOWS else "It is part of Windows."

    def scan(self, lstPlaces: Sequence[Path], objTask: Task) -> list[Threat]:
        """Looks at each place in turn."""
        pthProgram = program()
        if pthProgram is None:
            raise ScannerError(self.problem())
        lstFound: list[Threat] = []
        for pthPlace in lstPlaces:
            lstWords = ["-Scan", "-ScanType", "3", "-File", str(pthPlace), "-DisableRemediation"]
            intCode, strOutput = ask([str(pthProgram), *lstWords], objTask)
            lstHere = read(strOutput, pthPlace)
            if intCode and not lstHere:
                if any(strCode in strOutput.lower() for strCode in _OFF):
                    raise ScannerError(
                        "It is switched off on this computer, perhaps because another antivirus is in charge."
                    )
                strLast = next((strLine.strip() for strLine in reversed(strOutput.splitlines()) if strLine.strip()), "")
                raise ScannerError(f"It could not finish: {strLast[:200] or f'error {intCode}'}")
            lstFound += lstHere
        return lstFound
