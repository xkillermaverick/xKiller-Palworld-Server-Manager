"""Finds another Python on this computer, which may be newer than the one that came with the finished program.

Nothing is used just because it is newer. bundle.py tries the whole app with it first, out of sight, and the program
people open goes back to its own Python when anything is wrong.
"""

from __future__ import annotations

import json
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .paths import builtin_python

WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
HIDDEN = 0x08000000 if WINDOWS else 0  # Windows opens no black window for a program started with this.
OLDEST = (3, 14, 0)  # The program people open uses functions that came with this one.
AHEAD = 6  # How many versions after the built-in one are looked for by their names.

# What a Python says about itself. It has to come as a library too, because the app runs inside its own program.
_ASK = """
import json, os, platform, struct, sys, sysconfig
get = sysconfig.get_config_var
if os.name == "nt":
    library = os.path.join(sys.base_prefix, "python%d%d.dll" % sys.version_info[:2])
elif get("PYTHONFRAMEWORK"):
    library = os.path.join(get("PYTHONFRAMEWORKPREFIX") or "", get("LDLIBRARY") or "")
else:
    # One that was moved after it was built, such as those of uv, still names the folder of its makers.
    places = [os.path.join(place, get("INSTSONAME") or "") for place in (get("LIBDIR") or "", sys.base_prefix + "/lib")]
    library = next((place for place in places if os.path.isfile(place)), "")
print(json.dumps({"version": list(sys.version_info[:3]), "level": sys.version_info[3], "bits": struct.calcsize("P"),
    "free": bool(get("Py_GIL_DISABLED")), "library": library, "machine": platform.machine()}))
"""


@dataclass(frozen=True, slots=True)
class Found:
    """A Python that could run the app."""

    tupVersion: tuple[int, int, int]
    strProgram: str
    strLibrary: str

    @property
    def strVersion(self) -> str:
        """The version as people write it."""
        return ".".join(map(str, self.tupVersion))


def _ask(strProgram: str) -> dict[str, Any]:
    """Asks a Python about itself. It looks at nothing that somebody else set up. Nothing when it does not answer."""
    try:
        objDone = subprocess.run(
            [strProgram, "-I", "-c", _ASK],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=30,
            check=False,
            creationflags=HIDDEN,
        )
        varSaid = json.loads(objDone.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return {}
    return varSaid if isinstance(varSaid, dict) else {}


def _version(dicSaid: dict[str, Any]) -> tuple[int, int, int]:
    """The version in an answer. 0.0.0 when there is none."""
    try:
        intMajor, intMinor, intFix = map(int, dicSaid["version"])
    except (ValueError, KeyError, TypeError):
        return 0, 0, 0
    return intMajor, intMinor, intFix


def builtin_version() -> tuple[int, int, int]:
    """The version of the Python that came with the program."""
    tupVersion = _version(_ask(str(builtin_python())))
    return tupVersion if any(tupVersion) else sys.version_info[:3]


def _in_registry() -> list[str]:
    """The programs that Windows knows, as every installer of Python writes them down (PEP 514)."""
    if sys.platform != "win32":
        return []
    import winreg

    lstFound = []
    for intRoot in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(intRoot, r"Software\Python\PythonCore") as objCore:
                lstTags = [winreg.EnumKey(objCore, intAt) for intAt in range(winreg.QueryInfoKey(objCore)[0])]
                for strTag in lstTags:
                    try:
                        with winreg.OpenKey(objCore, rf"{strTag}\InstallPath") as objPlace:
                            strFolder = str(winreg.QueryValueEx(objPlace, "")[0])
                    except OSError:
                        continue
                    # pythonw.exe is the same Python without a black window.
                    lstFound.append(str(Path(strFolder) / "pythonw.exe"))
        except OSError:
            continue
    return lstFound


def _by_name(intFrom: int) -> list[str]:
    """The programs with a version in their name, where a Linux or a Mac keeps them."""
    lstFound = []
    for intMinor in range(intFrom, intFrom + AHEAD):
        strName = f"python3.{intMinor}"
        lstPlaces = [shutil.which(strName) or ""]
        if MAC:
            # A program opened from the Finder does not know the folders of a terminal.
            lstPlaces += [
                f"/Library/Frameworks/Python.framework/Versions/3.{intMinor}/bin/{strName}",
                f"/opt/homebrew/bin/{strName}",
                f"/usr/local/bin/{strName}",
            ]
        lstFound += [strPlace for strPlace in lstPlaces if strPlace]
    return lstFound


def look_at(strProgram: str) -> Found | None:
    """What a Python is, when the app could run on it. An unfinished version, or one for another processor, cannot be used."""
    if not Path(strProgram).is_file():
        return None
    # The quiet program of Windows has nowhere to answer, so its talking twin is asked.
    dicSaid = _ask(str(Path(strProgram).with_name("python.exe")) if WINDOWS else strProgram)
    strLibrary = str(dicSaid.get("library", ""))
    blnFits = dicSaid.get("level") == "final" and dicSaid.get("bits") == 8 and not dicSaid.get("free")
    # A Mac and Windows on ARM can run Pythons for two kinds of processors. Only the kind of this one fits.
    if not blnFits or dicSaid.get("machine") != platform.machine() or not Path(strLibrary).is_file():
        return None
    return Found(_version(dicSaid), strProgram, strLibrary)


def newest(tupFrom: tuple[int, int, int] = OLDEST) -> Found | None:
    """The newest finished Python on this computer that the app can run on, when it is at least the version named."""
    lstFound = [look_at(strProgram) for strProgram in dict.fromkeys(_in_registry() if WINDOWS else _by_name(tupFrom[1]))]
    return max(
        (objFound for objFound in lstFound if objFound is not None and objFound.tupVersion >= tupFrom),
        key=lambda objFound: objFound.tupVersion,
        default=None,
    )
