"""Lends the window a library that this Linux does not have.

The portable folder and the AppImage bring the libraries that are often missing, in a folder called "libraries". The
system's own ones always come first, because they get security updates.

This file only uses what comes with Python, because it runs before the app itself.
"""

from __future__ import annotations

import ctypes
import re
from pathlib import Path

FOLDER = "libraries"


def _opens(strName: str) -> bool:
    """Loads a library. Whatever asks for the same name afterwards gets this one."""
    try:
        ctypes.CDLL(strName)
    except OSError:
        return False
    return True


def lend(pthFolder: Path) -> list[str]:
    """Loads what the system cannot, and says which libraries came from the folder."""
    lstLent: list[str] = []
    lstLeft = sorted(pthFile.name for pthFile in pthFolder.iterdir()) if pthFolder.is_dir() else []
    blnMoved = True
    # Some of them need each other, so this goes on as long as another one opens.
    while lstLeft and blnMoved:
        lstStill = []
        for strName in lstLeft:
            if _opens(strName):
                continue
            if _opens(str(pthFolder / strName)):
                lstLent.append(strName)
            else:
                lstStill.append(strName)
        blnMoved, lstLeft = len(lstStill) < len(lstLeft), lstStill
    return lstLent


def missing(strProblem: str) -> str:
    """The library that a problem is about, or nothing when it is about something else."""
    mchFound = re.search(r"(lib[\w.+-]+\.so[.\d]*): cannot open shared object file", strProblem)
    return mchFound[1] if mchFound else ""
