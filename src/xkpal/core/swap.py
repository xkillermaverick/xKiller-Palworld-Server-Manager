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
from pathlib import Path

from .download import DownloadError
from .layout import WINDOWS
from .paths import PORTABLE_MARKER, is_frozen, program_folder

log = logging.getLogger(__name__)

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
    probe = program_folder() / ".write-test"
    try:
        probe.touch()
        probe.unlink()
    except OSError:
        return False
    return True


def unpack(package: Path, folder: Path, program: str) -> Path:
    """Unpack an update and return the folder that holds the new program."""
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    try:
        with zipfile.ZipFile(package) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAXIMUM:
                raise DownloadError("The update is far larger than it should be, so it was not used.")
            archive.extractall(folder)
    except (OSError, zipfile.BadZipFile, RuntimeError) as error:
        shutil.rmtree(folder, ignore_errors=True)
        raise DownloadError(f"The update could not be unpacked: {error}") from error
    for place in (folder, *(item for item in folder.iterdir() if item.is_dir())):
        if (place / program).is_file() and (place / PARTS).is_dir():
            return place
    shutil.rmtree(folder, ignore_errors=True)
    raise DownloadError("The update does not contain this app, so it was not used.")


def _launch(program: Path, *arguments: str) -> None:
    environment = {**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0
    subprocess.Popen(
        [str(program), *arguments],
        cwd=program.parent,
        env=environment,
        close_fds=True,
        creationflags=flags,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def hand_over(new: Path, profile: str = "") -> None:
    """Start the new copy, which waits for this one to close. Close the app right after."""
    current = Path(sys.executable).resolve()
    _launch(new / current.name, FINISH_FLAG, str(current.parent), str(os.getpid()), profile)


def replace_program(new: Path, target: Path, program: str) -> None:
    """Swap the program and its parts. Anything else in the folder is left alone."""
    names = (program, PARTS)
    moved: list[str] = []
    try:
        for name in names:
            spare = target / (name + OLD)
            _remove(spare)
            _patiently(lambda name=name, spare=spare: (target / name).rename(spare))
            moved.append(name)
        for name in names:
            source = new / name
            if source.is_dir():
                shutil.copytree(source, target / name)
            else:
                shutil.copy2(source, target / name)
    except OSError:
        for name in moved:
            _remove(target / name)
            (target / (name + OLD)).rename(target / name)
        raise


def _patiently(action, seconds: float = 20) -> None:
    """Virus scanners and a closing app can hold files open for a moment."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            action()
        except OSError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.5)
        else:
            return


def _remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path, ignore_errors=True)
    else:
        with contextlib.suppress(OSError):
            path.unlink()


def finish(target: Path, pid: int, profile: str = "") -> int:
    """Runs inside the new copy: wait for the old app, take its place, then open it."""
    import psutil

    program = Path(sys.executable).name
    again = ["--profile", profile] if profile else []
    with contextlib.suppress(psutil.Error):
        psutil.Process(pid).wait(timeout=60)
    if not (target / program).is_file():
        return 2
    try:
        replace_program(program_folder(), target, program)
    except OSError:
        log.exception("The update could not take the place of the old version")
        _launch(target / program, FAILED_FLAG, *again)
        return 1
    _launch(target / program, UPDATED_FLAG, *again)
    return 0


def tidy(downloads: Path) -> None:
    """Remove what an update left behind. Files still in use are left for next time."""
    folder = downloads / "update"
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
    if is_frozen():
        for name in (Path(sys.executable).name, PARTS):
            _remove(program_folder() / (name + OLD))


def is_portable() -> bool:
    return is_frozen() and (program_folder() / PORTABLE_MARKER).is_file()
