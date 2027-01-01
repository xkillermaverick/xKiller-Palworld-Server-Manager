"""The parts this app is made of: Python itself, and the packages it uses. Finds newer ones and helps to use them.

A copy of the source leaves the heavy work to launch.py at the top of the project, because that can still run when a new
part turns out to be broken. It keeps two sets of packages. This file asks it to fill the spare one, and tells it when the
app runs well. The finished program does the same with bundle.py.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, replace
from importlib import metadata
from pathlib import Path
from typing import Any

from . import bundle
from .download import DownloadError, fetch_json
from .files import write_atomic
from .layout import MAC, WINDOWS, of_windows
from .paths import helper_command, is_finished, starter
from .tasks import Task

PROJECT = "xkiller-palworld-server-manager"
LAUNCHER = "launch.py"
SETS = ("a", "b")
PYTHON_LIST = "https://www.python.org/api/v2/downloads/release/?version=3&is_published=true&pre_release=false"
PYTHON_PAGE = "https://www.python.org/downloads/"
HIDDEN = 0x08000000  # Windows opens no black window for a program started with this.


@dataclass(frozen=True, slots=True)
class Piece:
    """One package, with the version in use and the newest one that fits."""

    strName: str
    strHave: str
    strNewest: str = ""
    # The app asks for this one itself. The others are there because one of these needs them.
    blnMain: bool = False

    @property
    def newer(self) -> bool:
        """Says if there is a newer version."""
        return bool(self.strNewest) and self.strNewest != self.strHave


def home() -> Path | None:
    """The project folder, when the app was started through launch.py. Otherwise somebody else looks after the parts."""
    pthSet = Path(sys.prefix)
    if is_finished() or pthSet.name not in SETS or pthSet.parent.name != ".venv":
        return None
    pthHome = pthSet.parent.parent
    return pthHome if (pthHome / LAUNCHER).is_file() else None


def _python(blnWindow: bool = False) -> str:
    """The Python on this computer that the sets are made with. It stays free when a set is replaced."""
    pthPython = Path(getattr(sys, "_base_executable", "") or sys.executable)
    pthQuiet = pthPython.with_name("pythonw.exe")
    return str(pthQuiet if WINDOWS and not blnWindow and pthQuiet.is_file() else pthPython)


def start_command(*strArguments: str) -> list[str]:
    """The command that opens the app, whichever set of parts is in use at that time."""
    pthHome = home()
    if is_finished():
        return [str(starter()), *strArguments]
    if pthHome is None:
        lstCommand = helper_command(*strArguments)
        return [lstCommand[0].replace("python.exe", "pythonw.exe"), *lstCommand[1:]]
    return [_python(), str(pthHome / LAUNCHER), *strArguments]


def can_prepare() -> bool:
    """Says if the app can get newer packages by itself. A copy that was set up by hand is left to its owner."""
    return is_finished() or home() is not None


def prove() -> None:
    """Tells the launcher that the app runs well with these parts, so it can come back to them later."""
    if is_finished():
        bundle.prove()
        return
    pthHome = home()
    if pthHome is None:
        return
    pthSet = Path(sys.prefix)
    # From now on a failure is not the app's own update, so the version from before is not needed any more.
    shutil.rmtree(pthHome / ".venv" / "previous", ignore_errors=True)
    with contextlib.suppress(OSError):
        (pthSet / "good.txt").write_text("", encoding="utf-8")
        (pthSet / "tried.txt").unlink(missing_ok=True)


def waiting() -> bool:
    """Says if newer parts are ready and will be used from the next start on."""
    if is_finished():
        return bundle.waiting()
    pthHome = home()
    if pthHome is None:
        return False
    with contextlib.suppress(OSError):
        strSet = (pthHome / ".venv" / "which.txt").read_text(encoding="utf-8").strip()
        return strSet in SETS and strSet != Path(sys.prefix).name
    return False


# Packages


def _asked_for() -> list[str]:
    """The packages this app asks for, with the versions it can use."""
    # The list beside the program comes first, because it belongs to exactly this version.
    with contextlib.suppress(OSError, ValueError, KeyError):
        strList = (Path(__file__).parents[3] / "pyproject.toml").read_text(encoding="utf-8")
        dicProject = tomllib.loads(strList)["project"]
        if dicProject["name"] == PROJECT:
            return list(dicProject["dependencies"])
    with contextlib.suppress(metadata.PackageNotFoundError):
        return list(metadata.requires(PROJECT) or [])
    return []


def _plain(strName: str) -> str:
    """One way to write a package's name, because people write them in several ways."""
    return re.sub(r"[-_.]+", "-", strName).lower()


def installed() -> list[Piece]:
    """Every package in use: the ones this app asks for, and the ones those need."""
    dicFound: dict[str, Piece] = {}
    lstOpen = [strLine for strLine in _asked_for() if "extra ==" not in strLine]
    intMain = len(lstOpen)
    while lstOpen:
        strLine = lstOpen.pop(0)
        intMain -= 1
        mchName = re.match(r"[\w.-]+", strLine)
        if mchName is None or _plain(mchName[0]) in dicFound:
            continue
        # A package that is not there is only needed on another system.
        with contextlib.suppress(metadata.PackageNotFoundError):
            objPackage = metadata.distribution(mchName[0])
            dicFound[_plain(mchName[0])] = Piece(
                mchName[0] if intMain >= 0 else objPackage.metadata["Name"] or mchName[0],
                objPackage.version,
                blnMain=intMain >= 0,
            )
            lstOpen += [strNeed for strNeed in objPackage.requires or [] if "extra ==" not in strNeed]
    return sorted(dicFound.values(), key=lambda objPiece: objPiece.strName.lower())


def _planned(*strArguments: str) -> list[dict[str, Any]]:
    """Asks Python's own installer what it would install, without installing it."""
    pthAdded = bundle.parts_folder() if is_finished() else None
    lstCommand = (
        bundle.pip("install", "--dry-run", "--quiet")
        if is_finished()
        else [sys.executable, "-m", "pip", "--disable-pip-version-check", "install", "--dry-run", "--quiet"]
    )
    try:
        objAnswer = subprocess.run(
            [*lstCommand, "--report", "-", *strArguments],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env={**os.environ, "PYTHONPATH": str(pthAdded)} if pthAdded else None,
            timeout=180,
            check=False,
            creationflags=HIDDEN if WINDOWS else 0,
        )
    except (OSError, subprocess.TimeoutExpired) as excError:
        raise DownloadError("Python's list of packages did not answer.") from excError
    if objAnswer.returncode:
        raise DownloadError("The newest packages could not be looked up.")
    try:
        return list(json.loads(objAnswer.stdout)["install"])
    except (ValueError, KeyError, TypeError) as excError:
        raise DownloadError("The list of newest packages could not be read.") from excError


def _ask_pip(*strArguments: str) -> dict[str, str]:
    """The newest versions of everything the app asks for, by their plain names."""
    try:
        lstMeta = [dicItem["metadata"] for dicItem in _planned(*strArguments, *_asked_for())]
        return {_plain(dicMeta["name"]): str(dicMeta["version"]) for dicMeta in lstMeta}
    except (KeyError, TypeError) as excError:
        raise DownloadError("The list of newest packages could not be read.") from excError


def file_of(strPackage: str, strVersion: str) -> tuple[str, str]:
    """Where the file of a package for this computer is, and its SHA-256."""
    lstFound = _planned("--no-deps", "--ignore-installed", "--only-binary=:all:", f"{strPackage}=={strVersion}")
    try:
        dicFrom = lstFound[0]["download_info"]
        return str(dicFrom["url"]), str(dicFrom["archive_info"]["hashes"]["sha256"])
    except (IndexError, KeyError, TypeError) as excError:
        raise DownloadError("The list of newest packages could not be read.") from excError


def look() -> list[Piece]:
    """Every package in use, with the newest version that works with the others."""
    dicNewest = _ask_pip("--upgrade", "--upgrade-strategy", "eager")
    return [
        replace(objPiece, strNewest=dicNewest.get(_plain(objPiece.strName), objPiece.strHave)) for objPiece in installed()
    ]


def refused(lstPieces: Sequence[Piece]) -> bool:
    """Says if exactly these versions were tried before and did not work."""
    pthHome = home()
    pthNotes = bundle.start.home() if is_finished() else pthHome / ".venv" if pthHome else None
    if pthNotes is None:
        return False
    try:
        lstLines = (pthNotes / "refused.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    setBad = {(_plain(strLine.partition("==")[0]), strLine.partition("==")[2]) for strLine in lstLines}
    return all((_plain(objPiece.strName), objPiece.strNewest) in setBad for objPiece in lstPieces if objPiece.newer)


def prepare(objTask: Task) -> None:
    """Puts the newest packages in the spare set and tries them out. The app keeps running on the set it has."""
    if is_finished():
        bundle.prepare(objTask)
        return
    pthHome = home()
    if pthHome is None:
        raise DownloadError("This copy of the app was set up by hand, so its packages are updated by hand too.")
    prcWork = subprocess.Popen(
        [_python(blnWindow=True), "-u", str(pthHome / LAUNCHER), "--prepare"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=HIDDEN if WINDOWS else 0,
    )
    assert prcWork.stdout is not None
    strLast = ""
    for strLine in prcWork.stdout:
        if strLine.strip():
            strLast = strLine.strip()
            objTask.update(strLast)
    if prcWork.wait():
        raise DownloadError(strLast or "The newest packages could not be prepared.")


# Python


def _numbers(strVersion: str) -> tuple[int, ...]:
    """Compares as numbers, so 3.15 is newer than 3.9."""
    return tuple(int(strPart) for strPart in strVersion.split("."))


def newest_python() -> str:
    """The newest Python that the packages can be used with, or nothing when this one is the newest.

    A brand new Python is only named when every package has a version for it. Until then the newest
    fix for the Python in use is named.
    """
    varRaw = fetch_json(PYTHON_LIST, intLimit=4 * 1024 * 1024)
    dicNewest: dict[tuple[int, ...], str] = {}
    for dicItem in varRaw if isinstance(varRaw, list) else []:
        mchVersion = re.fullmatch(r"Python (3\.\d+\.\d+)", str(dicItem.get("name", "")))
        if mchVersion is None:
            continue
        tupLine = _numbers(mchVersion[1])[:2]
        if tupLine >= sys.version_info[:2] and _numbers(mchVersion[1]) > _numbers(dicNewest.get(tupLine, "0")):
            dicNewest[tupLine] = mchVersion[1]
    for tupLine in sorted(dicNewest, reverse=True):
        strVersion = dicNewest[tupLine]
        if _numbers(strVersion) <= sys.version_info[:3]:
            break
        if tupLine == sys.version_info[:2] or _fits(".".join(map(str, tupLine))):
            return strVersion
    return ""


def _fits(strLine: str) -> bool:
    """Says if every package has a version for another Python."""
    try:
        _ask_pip("--python-version", strLine, "--only-binary=:all:", "--target", os.devnull, "--ignore-installed")
    except DownloadError:
        return False
    return True


def python_command(strVersion: str) -> list[str]:
    """How this app can bring a newer Python to this computer, or nothing when that is up to the system."""
    pthHome = home()
    strLine = ".".join(strVersion.split(".")[:2])
    if WINDOWS and pthHome is not None:
        # A program cannot replace the Python it runs on, so the launcher does it after the app has closed.
        return [of_windows("cmd.exe"), "/d", "/c", str(pthHome / "Launcher.cmd"), "--new-python", strLine, str(os.getpid())]
    if MAC and "/Cellar/" in str(Path(_python()).resolve()) and (strBrew := shutil.which("brew")):
        return [strBrew, "install" if strLine not in sys.version[:5] else "upgrade", f"python@{strLine}"]
    return []


# Starting again


def restart(strProfile: str = "", *strMore: str, blnShow: bool = False) -> None:
    """Opens the app again as soon as this one has closed. Close the app right after."""
    lstProfile = ["--profile", strProfile] if strProfile else []
    lstCommand = start_command("--after", str(os.getpid()), *lstProfile, *strMore)
    dicOptions: dict[str, object] = {}
    if WINDOWS:
        # Getting new parts takes a while, so then a window shows what is happening.
        dicOptions["creationflags"] = 0x00000010 if blnShow else 0x00000008 | 0x00000200
        if blnShow:
            lstCommand[0] = _python(blnWindow=True)
    else:
        dicOptions["start_new_session"] = True
    if not blnShow or not WINDOWS:
        dicOptions |= dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.DEVNULL)
    subprocess.Popen(lstCommand, cwd=str(home() or Path.home()), **dicOptions)  # type: ignore[arg-type]


def use_update(pthNew: Path, strProfile: str = "") -> None:
    """Opens the app again with a new version that is ready. Close the app right after."""
    if is_finished():
        bundle.switch(pthNew)
        restart(strProfile, "--updated")
        return
    pthHome = home()
    assert pthHome is not None
    # The launcher puts it in place when this copy has closed.
    write_atomic(pthHome / ".venv" / "update.txt", str(pthNew).encode())
    # New packages may have to be fetched first, so this shows what is happening.
    restart(strProfile, blnShow=True)


def can_replace_app() -> bool:
    """Says if the app can put a new version of itself in place. A copy made with git is left to git."""
    if is_finished():
        return True
    pthHome = home()
    return pthHome is not None and not (pthHome / ".git").exists() and os.access(pthHome, os.W_OK)
