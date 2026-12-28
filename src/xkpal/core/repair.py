"""Puts a changed or damaged copy of this app right, with the original from GitHub.

There are two ways. ``mend`` brings the same version and replaces only the files that are different. ``whole`` installs the
newest version again, the way an update does. What was changed is kept in the app's data folder, so nobody loses work.
"""

from __future__ import annotations

import contextlib
import os
import shutil
from datetime import datetime
from pathlib import Path

from .. import REPOSITORY, __version__
from . import ownfiles, pieces
from .download import DownloadError, fetch_json
from .files import remove_tree, replace_with_retry
from .parts import updater
from .paths import AppPaths, asset
from .tasks import Task

_LIST = f"assets/{ownfiles.LIST}"
_KEEP = 5  # So many repairs back, the changed files are still there.


def can_mend() -> bool:
    """Says if this app may write to its own files. A copy made with git is left to git."""
    return pieces.can_replace_app() and os.access(asset(ownfiles.LIST).parent, os.W_OK)


def whole(objPaths: AppPaths, objTask: Task) -> Path:
    """Gets the newest version ready to take the place of this one. Gives its folder."""
    objRelease = updater.latest_release(None)
    if objRelease is None or updater.is_newer(__version__, objRelease.strVersion):
        raise DownloadError("There is no original of this version to download.")
    return updater.fetch(objRelease, objPaths.downloads, objTask, blnRepair=True)


def mend(objPaths: AppPaths, objTask: Task) -> int:
    """Replaces the files that are not the original ones. Says how many there were. They count from the next start on."""
    strAddress = f"https://api.github.com/repos/{REPOSITORY}/releases/tags/v{__version__}"
    objRelease = updater.from_github(fetch_json(strAddress, dicHeaders={"Accept": "application/vnd.github+json"}))
    if objRelease is None:
        raise DownloadError("There is no original of this version to download.")
    pthNew = updater.unpacked(objRelease, objPaths.downloads, objTask)
    try:
        return _replace(pthNew / "src" / "xkpal", asset(ownfiles.LIST).parent.parent, objPaths.pthRoot, objTask)
    except OSError as excError:
        raise DownloadError(
            f"A file could not be replaced: {excError.strerror or excError}. Replace the whole app instead."
        ) from excError
    finally:
        remove_tree(pthNew)


def _replace(pthRight: Path, pthApp: Path, pthRoot: Path, objTask: Task) -> int:
    """Compares both folders, keeps what is different, and puts the original there."""
    objRight = ownfiles.look(pthRight / _LIST)
    if not objRight.blnPublished or objRight.tupChanged:
        raise DownloadError("The original has no list of its files. Replace the whole app instead.")
    objTask.update("Replacing the files")
    dicRight, dicNow = _every(pthRight), _every(pthApp)
    lstNames = sorted(ownfiles.different(dicRight, dicNow))
    pthKept = pthRoot / "changed-files" / datetime.now().strftime("%Y-%m-%d %H.%M.%S")
    for strName in lstNames:
        pthFile, pthCopy = pthApp / strName, pthKept / strName
        if strName in dicNow:
            pthCopy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pthFile, pthCopy)
        if strName not in dicRight:
            pthFile.unlink()
            continue
        pthFile.parent.mkdir(parents=True, exist_ok=True)
        pthPart = pthFile.with_name(f"{pthFile.name}.new")
        try:
            shutil.copyfile(pthRight / strName, pthPart)
            replace_with_retry(pthPart, pthFile)
        finally:
            with contextlib.suppress(OSError):
                pthPart.unlink(missing_ok=True)
    if pthKept.parent.is_dir():
        for pthOld in sorted(pthKept.parent.iterdir())[:-_KEEP]:
            remove_tree(pthOld)
    return len(lstNames)


def _every(pthApp: Path) -> dict[str, str]:
    """All files of an app with their fingerprints, and its list as well."""
    dicFiles = ownfiles.fingerprints(pthApp)
    if (pthApp / _LIST).is_file():
        dicFiles[_LIST] = ownfiles.fingerprint(pthApp / _LIST)
    return dicFiles
