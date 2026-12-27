"""Replaces the app with a downloaded copy of itself, and puts the old one back if that fails.

The new copy is unpacked beside the settings and does the work, because Windows will not
let a program replace its own files while it is open.
"""

from __future__ import annotations

import contextlib
import logging
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path, PureWindowsPath

from .download import DownloadError
from .layout import WINDOWS
from .paths import PORTABLE_MARKER, is_frozen, program_folder

logApp = logging.getLogger(__name__)

FINISH_FLAG = "--finish-update"
FAILED_FLAG = "--update-failed"
UPDATED_FLAG = "--updated"
PARTS = "_internal"
OLD = ".old"
MAXIMUM = 2 * 1024**3


def can_swap() -> bool:
    """True for the built app in a folder this user may write to."""
    if not is_frozen():
        return False
    pthProbe = program_folder() / ".write-test"
    try:
        pthProbe.touch()
        pthProbe.unlink()
    except OSError:
        return False
    return True


def _outside(strName: str) -> bool:
    """Says if a name in a package points outside the folder it is unpacked into."""
    objName = PureWindowsPath(strName)
    return bool(objName.drive or objName.root) or ".." in objName.parts


def unpack(pthPackage: Path, pthFolder: Path, tupNeeds: tuple[str, str]) -> Path:
    """Unpack an update and return the folder that holds the new program: a file and a folder with these names."""
    shutil.rmtree(pthFolder, ignore_errors=True)
    pthFolder.mkdir(parents=True)
    try:
        with zipfile.ZipFile(pthPackage) as filArchive:
            if sum(objItem.file_size for objItem in filArchive.infolist()) > MAXIMUM:
                raise DownloadError("The update is far larger than it should be, so it was not used.")
            if any(_outside(objItem.orig_filename) for objItem in filArchive.infolist()):
                raise DownloadError("The update wants to write outside its own folder, so it was not used.")
            filArchive.extractall(pthFolder)
    except DownloadError:
        shutil.rmtree(pthFolder, ignore_errors=True)
        raise
    except (OSError, zipfile.BadZipFile, RuntimeError) as excError:
        shutil.rmtree(pthFolder, ignore_errors=True)
        raise DownloadError(f"The update could not be unpacked: {excError}") from excError
    for pthPlace in (pthFolder, *(pthItem for pthItem in pthFolder.iterdir() if pthItem.is_dir())):
        if (pthPlace / tupNeeds[0]).is_file() and (pthPlace / tupNeeds[1]).is_dir():
            return pthPlace
    shutil.rmtree(pthFolder, ignore_errors=True)
    raise DownloadError("The update does not contain this app, so it was not used.")


def _launch(pthProgram: Path, *strArguments: str) -> None:
    """Starts the other copy of the app, free of this one."""
    dicEnvironment = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    intFlags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0
    subprocess.Popen(
        [str(pthProgram), *strArguments],
        cwd=pthProgram.parent,
        env=dicEnvironment,
        close_fds=True,
        creationflags=intFlags,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def hand_over(pthNew: Path, strProfile: str = "") -> None:
    """Start the new copy, which waits for this one to close. Close the app right after."""
    pthCurrent = Path(sys.executable).resolve()
    _launch(pthNew / pthCurrent.name, FINISH_FLAG, str(pthCurrent.parent), str(os.getpid()), strProfile)


def replace_program(pthNew: Path, pthTarget: Path, strProgram: str) -> None:
    """Swap the program and its parts. Anything else in the folder is left alone."""
    tupNames = (strProgram, PARTS)
    lstMoved: list[str] = []
    try:
        for strName in tupNames:
            pthSpare = pthTarget / (strName + OLD)
            _remove(pthSpare)
            _patiently(lambda strName=strName, pthSpare=pthSpare: (pthTarget / strName).rename(pthSpare))
            lstMoved.append(strName)
        for strName in tupNames:
            pthSource = pthNew / strName
            if pthSource.is_dir():
                shutil.copytree(pthSource, pthTarget / strName)
            else:
                shutil.copy2(pthSource, pthTarget / strName)
    except OSError:
        for strName in lstMoved:
            _remove(pthTarget / strName)
            (pthTarget / (strName + OLD)).rename(pthTarget / strName)
        raise


def _patiently(varAction, dblSeconds: float = 20) -> None:
    """Virus scanners and a closing app can hold files open for a moment."""
    dblDeadline = time.monotonic() + dblSeconds
    while True:
        try:
            varAction()
        except OSError:
            if time.monotonic() > dblDeadline:
                raise
            time.sleep(0.5)
        else:
            return


def _remove(pthLocation: Path) -> None:
    """Deletes a file or folder if it can."""
    if pthLocation.is_dir():
        shutil.rmtree(pthLocation, ignore_errors=True)
    else:
        with contextlib.suppress(OSError):
            pthLocation.unlink()


def finish(pthTarget: Path, intPid: int, strProfile: str = "") -> int:
    """Runs inside the new copy: wait for the old app, take its place, then open it."""
    import psutil

    strProgram = Path(sys.executable).name
    lstAgain = ["--profile", strProfile] if strProfile else []
    with contextlib.suppress(psutil.Error):
        psutil.Process(intPid).wait(timeout=60)
    if not (pthTarget / strProgram).is_file():
        return 2
    try:
        replace_program(program_folder(), pthTarget, strProgram)
    except OSError:
        logApp.exception("The update could not take the place of the old version")
        _launch(pthTarget / strProgram, FAILED_FLAG, *lstAgain)
        return 1
    _launch(pthTarget / strProgram, UPDATED_FLAG, *lstAgain)
    return 0


def tidy(pthDownloads: Path) -> None:
    """Remove what an update left behind. Files still in use are left for next time."""
    pthFolder = pthDownloads / "update"
    if pthFolder.exists():
        shutil.rmtree(pthFolder, ignore_errors=True)
    if is_frozen():
        for strName in (Path(sys.executable).name, PARTS):
            _remove(program_folder() / (strName + OLD))


def is_portable() -> bool:
    """Says if the app keeps its files beside the program."""
    return is_frozen() and (program_folder() / PORTABLE_MARKER).is_file()
