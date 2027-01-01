"""Backups of a website or a game: the files, and the database of a website, together in one ordinary ZIP file."""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import shutil
import stat
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath

from ..files import open_zip, remove_tree, replace_with_retry
from ..hosting.kit import KitError
from ..settings import WebsiteSettings
from ..tasks import Task
from . import kinds
from .database import Database

logApp = logging.getLogger(__name__)

BY_HAND, BEFORE, UPDATE = "hand", "before", "update"
_NAME = re.compile(rf"(\d{{8}}-\d{{6}})(?:-({BY_HAND}|{BEFORE}|{UPDATE}))?\.zip")
_DETAILS, _DATA, _FILES = "website.json", "database.sql", "files/"
# These are packed already. Doing it once more only takes time.
_PACKED = frozenset(
    [
        ".7z",
        ".avif",
        ".br",
        ".gif",
        ".gz",
        ".jpeg",
        ".jpg",
        ".m4a",
        ".m4v",
        ".mov",
        ".mp3",
        ".mp4",
        ".ogg",
        ".opus",
        ".pdf",
        ".png",
        ".rar",
        ".webm",
        ".webp",
        ".woff",
        ".woff2",
        ".xz",
        ".zip",
    ]
)
# Room that has to be left on the disk.
_SPARE = 256 * 1024**2
_MOST = 500 * 1024**3
_LAST = 7
# What is made before a restore or an update is only there to take it back.
_LAST_BEFORE = 2
# Folders inside of the website while a copy is put back. A name with a dot in front is hidden from visitors.
_NEW, _OLD, _GONE = ".xk-new", ".xk-old", ".xk-gone"
_OURS = frozenset((_NEW, _OLD, _GONE))

# Says of a name in the folder, with a stroke at its end for a folder, if it is left out.
Skip = Callable[[str], bool]


@dataclass(frozen=True, slots=True)
class Copy:
    """One backup of a website."""

    pthFile: Path
    dblMadeAt: float
    # By hand, before a restore, before an update, or nothing when the app made it by itself.
    strWhy: str
    intSize: int


def all_in(pthKept: Path) -> list[Copy]:
    """Every backup of a website, the newest first."""
    lstFound = []
    with contextlib.suppress(OSError):
        for pthFile in pthKept.iterdir():
            if mchName := _NAME.fullmatch(pthFile.name):
                dblMade = datetime.strptime(mchName[1], "%Y%m%d-%H%M%S").timestamp()
                lstFound.append(Copy(pthFile, dblMade, mchName[2] or "", pthFile.stat().st_size))
    return sorted(lstFound, key=lambda objCopy: objCopy.dblMadeAt, reverse=True)


def _is_link(pthOne: Path) -> bool:
    """Says if something only leads to another place. It is left out, because that may be anywhere."""
    return pthOne.is_symlink() or pthOne.is_junction()


def _no_skip(_strName: str) -> bool:
    """A backup of a website leaves nothing out."""
    return False


def _look(pthRoot: Path, fncSkip: Skip = _no_skip) -> list[tuple[Path, str, os.stat_result]]:
    """Every file in a folder with its name inside of it, and every folder that is empty."""
    lstFound = []
    for strFolder, lstNames, lstFiles in os.walk(pthRoot):
        pthFolder = Path(strFolder)
        lstNames[:] = sorted(strName for strName in lstNames if not _is_link(pthFolder / strName))
        if pthFolder == pthRoot:
            lstNames[:] = [strName for strName in lstNames if strName not in _OURS]
        lstNames[:] = [strName for strName in lstNames if not fncSkip(f"{strName}/")]
        lstFiles[:] = [strName for strName in lstFiles if not fncSkip(strName)]
        for pthOne in [pthFolder / strName for strName in sorted(lstFiles)] or ([] if lstNames else [pthFolder]):
            with contextlib.suppress(OSError):
                objFacts = pthOne.lstat()
                if pthOne != pthRoot and (stat.S_ISREG(objFacts.st_mode) or stat.S_ISDIR(objFacts.st_mode)):
                    lstFound.append((pthOne, pthOne.relative_to(pthRoot).as_posix(), objFacts))
    return lstFound


def _mark(lstFiles: list[tuple[Path, str, os.stat_result]], pthData: Path | None) -> str:
    """A short text that is another one as soon as anything in the website is."""
    objMark = hashlib.sha256()
    for _pthFile, strName, objFacts in lstFiles:
        objMark.update(f"{strName}\0{objFacts.st_size}\0{objFacts.st_mtime_ns}\n".encode("utf-8", "surrogateescape"))
    if pthData is not None:
        with pthData.open("rb") as filData:
            while bytPart := filData.read(1024 * 1024):
                objMark.update(bytPart)
    return objMark.hexdigest()


def _details(pthFile: Path) -> dict:
    """What a backup says about itself."""
    with contextlib.suppress(OSError, KeyError, ValueError, zipfile.BadZipFile), open_zip(pthFile) as filArchive:
        varRaw = json.loads(filArchive.read(_DETAILS))
        return varRaw if isinstance(varRaw, dict) else {}
    return {}


def _add(filArchive: zipfile.ZipFile, pthFile: Path, strName: str, objTask: Task) -> None:
    """Puts one file in, piece by piece, so that a long video does not have to fit into the memory."""
    objInfo = zipfile.ZipInfo.from_file(pthFile, strName, strict_timestamps=False)
    if objInfo.is_dir():
        filArchive.writestr(objInfo, b"")
        return
    blnPacked = pthFile.suffix.casefold() in _PACKED
    objInfo.compress_type = zipfile.ZIP_STORED if blnPacked else zipfile.ZIP_DEFLATED
    with pthFile.open("rb") as filSource, filArchive.open(objInfo, "w", force_zip64=True) as filTarget:
        while bytPart := filSource.read(1024 * 1024):
            objTask.check()
            filTarget.write(bytPart)


def make(
    objSite: WebsiteSettings,
    objDatabase: Database,
    pthKept: Path,
    objTask: Task,
    strWhy: str = "",
    *,
    blnEvenSame: bool = True,
) -> Copy | None:
    """Makes a backup and checks it. Gives nothing when it would be the same as the last one and need not be made."""
    if objSite.strDatabase and not objDatabase.running:
        raise KitError("Its database does not run. Turn the website on first.")

    def export(pthData: Path) -> None:
        """The database goes along."""
        objDatabase.export(objSite.strDatabase, pthData, objTask)

    return pack(
        kinds.root(Path(objSite.strFolder)),
        objSite.strName,
        pthKept,
        objTask,
        strWhy,
        blnEvenSame=blnEvenSame,
        fncData=export if objSite.strDatabase else None,
        dicMore={"database": objSite.strDatabase},
    )


def pack(
    pthRoot: Path,
    strName: str,
    pthKept: Path,
    objTask: Task,
    strWhy: str = "",
    *,
    blnEvenSame: bool = True,
    fncData: Callable[[Path], None] | None = None,
    fncSkip: Skip = _no_skip,
    dicMore: dict[str, str] | None = None,
) -> Copy | None:
    """Makes a backup of a folder and checks it. ``fncData`` writes what goes along beside the files."""
    if not pthRoot.is_dir():
        raise KitError("Its folder is not there.")
    pthKept.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):
        # It holds passwords and everything visitors wrote.
        pthKept.chmod(0o700)
    dtmNow = datetime.now()
    strStamp = f"{dtmNow:%Y%m%d-%H%M%S}"
    pthPart, pthData = pthKept / f"{strStamp}.partial", pthKept / f"{strStamp}.sql"
    try:
        lstFiles = _look(pthRoot, fncSkip)
        intAll = sum(objFacts.st_size for _pthFile, _strName, objFacts in lstFiles)
        if shutil.disk_usage(pthKept).free < intAll + _SPARE:
            raise KitError(f"There is not enough free space in {pthKept} for a backup.")
        if fncData is not None:
            objTask.update("Database")
            fncData(pthData)
        strMark = _mark(lstFiles, pthData if fncData is not None else None)
        lstHave = all_in(pthKept)
        if not blnEvenSame and lstHave and _details(lstHave[0].pthFile).get("mark") == strMark:
            return None
        with zipfile.ZipFile(pthPart, "w", zipfile.ZIP_DEFLATED, compresslevel=4) as filArchive:
            dicDetails = {"format": 1, "name": strName, **(dicMore or {}), "mark": strMark}
            filArchive.writestr(_DETAILS, json.dumps(dicDetails, indent=2))
            intDone = 0
            for pthFile, strInside, objFacts in lstFiles:
                objTask.update(strName, intDone * 90 / max(1, intAll))
                # Websites and games make and delete small files all the time.
                with contextlib.suppress(FileNotFoundError):
                    _add(filArchive, pthFile, _FILES + strInside, objTask)
                intDone += objFacts.st_size
            if fncData is not None:
                _add(filArchive, pthData, _DATA, objTask)
        objTask.update("Checking the backup", 95)
        with open_zip(pthPart) as filArchive:
            if filArchive.testzip() is not None:
                raise KitError("The backup could not be read again, so it was not kept.")
        pthTarget = pthKept / f"{strStamp}{f'-{strWhy}' if strWhy else ''}.zip"
        replace_with_retry(pthPart, pthTarget)
    except (OSError, zipfile.BadZipFile) as excError:
        raise KitError(f"The backup could not be written: {excError}") from excError
    finally:
        for pthLeft in (pthPart, pthData):
            with contextlib.suppress(OSError):
                pthLeft.unlink(missing_ok=True)
    return Copy(pthTarget, dtmNow.replace(microsecond=0).timestamp(), strWhy, pthTarget.stat().st_size)


def thin(pthKept: Path, intLast: int = _LAST) -> None:
    """Keeps the last ones and one for each month of half a year. What somebody made by hand always stays."""
    setMonths: set[str] = set()
    lstAll = all_in(pthKept)
    lstOurs = [objCopy for objCopy in lstAll if not objCopy.strWhy]
    lstGone = []
    for strWhy in (BEFORE, UPDATE):
        lstGone += [objCopy for objCopy in lstAll if objCopy.strWhy == strWhy][_LAST_BEFORE:]
    for objCopy in lstOurs[intLast:]:
        strMonth = f"{datetime.fromtimestamp(objCopy.dblMadeAt):%Y-%m}"
        if strMonth in setMonths or len(setMonths) >= 6:
            lstGone.append(objCopy)
        setMonths.add(strMonth)
    for objCopy in lstGone:
        with contextlib.suppress(OSError):
            objCopy.pthFile.unlink()


def move(pthFrom: Path, pthTo: Path) -> None:
    """Takes the backups of every website along to another folder. Each one is only deleted once it is there."""
    for pthOld in sorted(pthFrom.glob("*/*.zip")):
        if _NAME.fullmatch(pthOld.name):
            carry(pthOld, pthTo / pthOld.parent.name)
            pthOld.unlink()


def carry(pthFile: Path, pthFolder: Path) -> None:
    """Puts a second copy of a backup somewhere else."""
    pthFolder.mkdir(parents=True, exist_ok=True)
    pthPart = pthFolder / f"{pthFile.name}.partial"
    try:
        shutil.copyfile(pthFile, pthPart)
        if pthPart.stat().st_size != pthFile.stat().st_size:
            raise OSError("The copy is shorter than the original.")
        replace_with_retry(pthPart, pthFolder / pthFile.name)
    finally:
        with contextlib.suppress(OSError):
            pthPart.unlink(missing_ok=True)


# Putting one back


def _unpack(filArchive: zipfile.ZipFile, pthTarget: Path, objTask: Task) -> None:
    """Unpacks the files of a website. A name that leads out of the folder ends it."""
    lstFiles = [objItem for objItem in filArchive.infolist() if objItem.filename.startswith(_FILES)]
    intAll = sum(objItem.file_size for objItem in lstFiles)
    if intAll > _MOST or shutil.disk_usage(pthTarget.parent).free < intAll + _SPARE:
        raise KitError("There is not enough free space to restore this backup.")
    intDone = 0
    pthTarget.mkdir()
    for objItem in lstFiles:
        objTask.check()
        objTask.update("Copying the files back", intDone * 90 / max(1, intAll))
        strName = objItem.filename.removeprefix(_FILES)
        objName = PurePosixPath(strName)
        if objName.is_absolute() or ".." in objName.parts or ":" in strName or "\\" in strName:
            raise KitError("This backup contains an unsafe path and was not used.")
        pthFile = pthTarget.joinpath(*objName.parts)
        if objItem.is_dir():
            pthFile.mkdir(parents=True, exist_ok=True)
            continue
        pthFile.parent.mkdir(parents=True, exist_ok=True)
        with filArchive.open(objItem) as filSource, pthFile.open("wb") as filTarget:
            shutil.copyfileobj(filSource, filTarget, 1024 * 1024)
        if intMode := objItem.external_attr >> 16 & 0o777:
            pthFile.chmod(intMode)
        intDone += objItem.file_size


def _drop(pthOne: Path) -> None:
    """Deletes a file, a link or a folder with everything in it."""
    if pthOne.is_dir() and not _is_link(pthOne):
        remove_tree(pthOne)
    elif pthOne.exists() or _is_link(pthOne):
        pthOne.unlink()


def recover(pthRoot: Path) -> None:
    """Brings back what was moved away, when a restore did not get to its end. Also after the computer went off."""
    for strOne in (_NEW, _GONE):
        _drop(pthRoot / strOne)
    if not (pthOld := pthRoot / _OLD).is_dir():
        return
    for pthOne in list(pthOld.iterdir()):
        _drop(pthRoot / pthOne.name)
        replace_with_retry(pthOne, pthRoot / pthOne.name)
    pthOld.rmdir()


def _keep_rest(pthRoot: Path, pthOld: Path, fncSkip: Skip) -> None:
    """Links and what was left out are in no backup, so the ones that were there stay."""
    for strFolder, lstNames, lstFiles in os.walk(pthOld):
        for strName in (*[f"{strOne}/" for strOne in lstNames], *lstFiles):
            pthOne = Path(strFolder) / strName.rstrip("/")
            pthPlace = pthRoot / pthOne.relative_to(pthOld)
            if (_is_link(pthOne) or fncSkip(strName)) and pthPlace.parent.is_dir() and not pthPlace.exists():
                with contextlib.suppress(OSError):
                    os.replace(pthOne, pthPlace)


def _swap(pthRoot: Path, fncLoad: Callable[[], None], fncSkip: Skip) -> None:
    """Puts the new files in the place of the old ones, and turns that back when one of them or the database refuses."""
    pthNew, pthOld, lstPut = pthRoot / _NEW, pthRoot / _OLD, []
    pthOld.mkdir()
    try:
        for pthOne in [pthItem for pthItem in pthRoot.iterdir() if pthItem.name not in _OURS]:
            replace_with_retry(pthOne, pthOld / pthOne.name)
        for pthOne in list(pthNew.iterdir()):
            replace_with_retry(pthOne, pthRoot / pthOne.name)
            lstPut.append(pthRoot / pthOne.name)
        fncLoad()
    except BaseException:
        for pthOne in lstPut:
            _drop(pthOne)
        recover(pthRoot)
        raise
    _keep_rest(pthRoot, pthOld, fncSkip)
    # From here on it counts as done, even when the computer goes off before everything is deleted.
    replace_with_retry(pthOld, pthRoot / _GONE)
    with contextlib.suppress(OSError):
        _drop(pthRoot / _GONE)


def put_back(
    objSite: WebsiteSettings, strPassword: str, objDatabase: Database, objCopy: Copy, pthKept: Path, objTask: Task
) -> None:
    """Makes a website as it was. Its folder itself stays, with its permissions. Any mistake leaves everything as it is.

    The caller made a backup of how it is now, and nobody can open the website meanwhile.
    """
    pthData, blnData = pthKept / "restoring.sql", False

    def get(filArchive: zipfile.ZipFile) -> None:
        """Takes the database out of the backup."""
        nonlocal blnData
        blnData = bool(objSite.strDatabase) and _DATA in filArchive.namelist()
        if blnData and not objDatabase.running:
            raise KitError("Its database does not run. Turn the website on first.")
        if blnData:
            with filArchive.open(_DATA) as filSource, pthData.open("wb") as filTarget:
                shutil.copyfileobj(filSource, filTarget, 1024 * 1024)

    def load() -> None:
        """The database comes last, because it takes back its own mistakes."""
        if blnData:
            objDatabase.load(objSite.strDatabase, strPassword, pthData, objTask)

    try:
        lay_back(kinds.root(Path(objSite.strFolder)), objCopy, objTask, fncGet=get, fncLoad=load)
    except (OSError, zipfile.BadZipFile) as excError:
        raise KitError(f"The website could not be restored: {excError}") from excError
    finally:
        with contextlib.suppress(OSError):
            pthData.unlink(missing_ok=True)


def _nothing(*_tupAny: object) -> None:
    """Only the files are in this backup."""


def lay_back(
    pthRoot: Path,
    objCopy: Copy,
    objTask: Task,
    *,
    fncGet: Callable[[zipfile.ZipFile], None] = _nothing,
    fncLoad: Callable[[], None] = _nothing,
    fncSkip: Skip = _no_skip,
) -> None:
    """Makes a folder as it was in a backup. Any mistake leaves everything as it is."""
    try:
        recover(pthRoot)
        with open_zip(objCopy.pthFile) as filArchive:
            fncGet(filArchive)
            _unpack(filArchive, pthRoot / _NEW, objTask)
        objTask.check()
        objTask.update("Copying the files back", 95, blnCanCancel=False)
        _swap(pthRoot, fncLoad, fncSkip)
    finally:
        with contextlib.suppress(OSError):
            _drop(pthRoot / _NEW)
