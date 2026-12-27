"""Unpacks what mods come in. A zip is opened here, and .7z and .rar with a program that the system already has."""

from __future__ import annotations

import contextlib
import shutil
import subprocess
from pathlib import Path

from .. import addons
from ..files import folder_size
from ..layout import WINDOWS

ENDINGS = (".zip", ".pak", ".7z", ".rar")
LIMIT = 300  # Seconds that unpacking may take.


def _tool(strEnding: str) -> list[str] | None:
    """The program that opens this kind of file here, without the names of the file and the folder."""
    for strName in ("7z", "7zz", "7za"):
        if strFound := shutil.which(strName):
            return [strFound, "x", "-y", "-bd"]
    if WINDOWS and (pthSeven := Path("C:/Program Files/7-Zip/7z.exe")).is_file():
        return [str(pthSeven), "x", "-y", "-bd"]
    # Windows 11 and macOS come with a tar that opens these too. On Linux it is called bsdtar.
    strFound = shutil.which("bsdtar") or (shutil.which("tar") if WINDOWS else None)
    if strFound:
        return [strFound, "-x", "-f"]
    if strEnding == ".rar" and (strFound := shutil.which("unrar")):
        return [strFound, "x", "-y"]
    return None


def _command(lstTool: list[str], pthArchive: Path, pthFolder: Path) -> list[str]:
    """The whole command. Every program wants the folder said in its own way."""
    if lstTool[1] == "-x":
        return [*lstTool, str(pthArchive), "-C", str(pthFolder)]
    if "unrar" in Path(lstTool[0]).name:
        return [*lstTool, str(pthArchive), f"{pthFolder}/"]
    return [*lstTool, f"-o{pthFolder}", str(pthArchive)]


def unpack(pthArchive: Path, pthFolder: Path) -> list[str]:
    """Unpacks a file into an empty folder and returns the names inside. Raises ValueError when it cannot be used."""
    strEnding = pthArchive.suffix.lower()
    pthFolder.mkdir(parents=True, exist_ok=True)
    if strEnding == ".pak":
        shutil.copyfile(pthArchive, pthFolder / pthArchive.name)
        return [pthArchive.name]
    if strEnding not in (".7z", ".rar"):
        return addons.unpack(pthArchive, pthFolder)
    lstTool = _tool(strEnding)
    if lstTool is None:
        raise ValueError(f"This computer has no program for {strEnding} files. Install 7-Zip, then try again.")
    _run(_command(lstTool, pthArchive.resolve(), pthFolder.resolve()), pthFolder)
    lstNames = []
    for pthItem in sorted(pthFolder.rglob("*")):
        # A link could lead out of the folder, so a mod with one is not used.
        if pthItem.is_symlink() or not pthItem.resolve().is_relative_to(pthFolder.resolve()):
            raise ValueError("That file contains an unsafe path, so it was not used.")
        if pthItem.is_file():
            lstNames.append(pthItem.relative_to(pthFolder).as_posix())
    if not lstNames:
        raise ValueError("That file is empty, or it could not be opened.")
    return lstNames


def _run(lstCommand: list[str], pthFolder: Path) -> None:
    """Lets the program work, and stops it when the files get too large or it takes too long."""
    prcTool = subprocess.Popen(
        lstCommand,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        for _ in range(LIMIT * 2):
            with contextlib.suppress(subprocess.TimeoutExpired):
                if prcTool.wait(0.5):
                    raise ValueError("That file could not be opened. It may be damaged, or have a password.")
                return
            if folder_size(pthFolder) > addons.MAX_UNPACKED:
                raise ValueError("That file is too large.")
        raise ValueError("Opening that file took too long.")
    finally:
        if prcTool.poll() is None:
            prcTool.kill()
            prcTool.wait()
