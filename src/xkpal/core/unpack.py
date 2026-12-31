"""Unpacks a new version of this app, and refuses packages that are not what they should be."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path, PureWindowsPath

from .download import DownloadError
from .files import open_zip

MAXIMUM = 2 * 1024**3


def _outside(strName: str) -> bool:
    """Says if a name in a package points outside the folder it is unpacked into."""
    objName = PureWindowsPath(strName)
    return bool(objName.drive or objName.root) or ".." in objName.parts


def unpack(pthPackage: Path, pthFolder: Path, tupNeeds: tuple[str, str]) -> Path:
    """Unpack an update and return the folder that holds the new program: a file and a folder with these names."""
    shutil.rmtree(pthFolder, ignore_errors=True)
    pthFolder.mkdir(parents=True)
    try:
        with open_zip(pthPackage) as filArchive:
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


def tidy(pthDownloads: Path) -> None:
    """Removes what an update left behind. Files still in use are left for next time."""
    shutil.rmtree(pthDownloads / "update", ignore_errors=True)
