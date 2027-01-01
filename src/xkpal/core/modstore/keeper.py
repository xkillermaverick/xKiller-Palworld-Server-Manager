"""Puts mods in the server and remembers every file, so that a mod can be updated, taken out, or put back as it was."""

from __future__ import annotations

import contextlib
import json
import shutil
import tempfile
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field, replace
from pathlib import Path, PurePosixPath
from typing import Any

from .. import mods
from ..files import fingerprint, from_row, read_json, replace_with_retry, to_row, write_json
from ..layout import ServerLayout
from ..power import copy_file
from . import archive, placing
from .placing import Home, Plan

FILE = "file"  # The source of a mod that somebody picked from their own computer.
# Files that people change by hand. An update leaves those alone that were changed.
_SETTINGS = (".ini", ".cfg", ".toml", ".txt", ".json", ".jsonc", ".yaml", ".yml")
_SETTING_WORDS = ("config", "settings", "options")


class Lacking(ValueError):
    """A mod needs a loader that is not on the server. The page offers to install it."""

    def __init__(self, tupNeeds: tuple[str, ...], strWords: str) -> None:
        """Keeps which ones are missing, beside the words for people."""
        super().__init__(strWords)
        self.tupNeeds = tupNeeds


@dataclass(frozen=True, slots=True)
class Origin:
    """Where a mod came from."""

    strName: str
    strSource: str = FILE
    strMod: str = ""
    strFile: str = ""
    strVersion: str = ""
    strAuthor: str = ""
    strPage: str = ""


@dataclass(slots=True)
class Kept:
    """One mod that this app put in a server."""

    strId: str
    strName: str
    strServer: str
    strKinds: str = ""
    strSource: str = FILE
    strMod: str = ""
    strFile: str = ""
    strVersion: str = ""
    strAuthor: str = ""
    strPage: str = ""
    dblAt: float = 0.0
    lstFiles: list[str] = field(default_factory=list)
    # The fingerprints of settings files as the author made them, to see later if somebody changed them.
    dicMarks: dict[str, str] = field(default_factory=dict)
    # The version before the last update: its number, its file on the website, its files and their fingerprints.
    dicBefore: dict[str, Any] = field(default_factory=dict)
    # Not saved: settings files that an update left alone because they were changed by hand.
    lstSpared: list[str] = field(default_factory=list)


def _is_setting(strFile: str) -> bool:
    """Says if a file is one that people change by hand."""
    pthFile = PurePosixPath(strFile)
    strName = pthFile.name.lower()
    if strName in ("enabled.txt", "info.json"):
        return False
    return pthFile.suffix.lower() in _SETTINGS or (
        pthFile.suffix.lower() == ".lua" and any(strWord in strName for strWord in _SETTING_WORDS)
    )


def _is_shared(strTarget: str) -> bool:
    """Says if a file goes to the folder that script mods share with each other."""
    return "/Mods/shared/" in strTarget


class Keeper:
    """The list of mods this app put in place, for all servers."""

    def __init__(self, pthRecords: Path) -> None:
        """Keeps the list in pthRecords, and the versions from before updates in a folder beside it."""
        self._pthRecords = pthRecords
        self._pthBefore = pthRecords.with_name("mods-before")
        self._lckRecords = threading.RLock()

    # The list

    def _all(self) -> list[Kept]:
        """Everything in the list. A line that cannot be read is left out."""
        varRaw = read_json(self._pthRecords)
        lstAll = []
        for dicRow in varRaw if isinstance(varRaw, list) else []:
            with contextlib.suppress(TypeError, KeyError):
                lstAll.append(from_row(Kept, dicRow))
        return lstAll

    def _save(self, objKept: Kept, *, blnGone: bool = False) -> None:
        """Writes one line, or takes it out."""
        with self._lckRecords:
            lstAll = [objOne for objOne in self._all() if objOne.strId != objKept.strId]
            if not blnGone:
                lstAll.append(replace(objKept, lstSpared=[]))
            write_json(self._pthRecords, [to_row(objOne) for objOne in lstAll])

    def carried(self, objLayout: ServerLayout, objCopy: ServerLayout, pthRecords: Path) -> Keeper:
        """A list for a copy of a server, with the same mods in it. Nothing done there is written down here."""
        objKeeper = Keeper(pthRecords)
        for objKept in self.kept(objLayout):
            objKeeper._save(replace(objKept, strServer=str(objCopy.pthRoot)))
        return objKeeper

    def kept(self, objLayout: ServerLayout) -> list[Kept]:
        """The mods this app put in this server, as long as something of them is still there."""
        strServer = str(objLayout.pthRoot)
        return [
            objKept
            for objKept in self._all()
            if objKept.strServer == strServer
            and any(placing.as_it_is(objLayout.pthRoot / strFile).exists() for strFile in objKept.lstFiles)
        ]

    def holder(self, objLayout: ServerLayout, pthPlace: Path, lstKept: list[Kept] | None = None) -> Kept | None:
        """The entry that a file or folder of the server belongs to."""
        for objKept in self.kept(objLayout) if lstKept is None else lstKept:
            for strFile in objKept.lstFiles:
                pthFile = placing.as_it_is(objLayout.pthRoot / strFile)
                if pthFile == pthPlace or pthPlace in pthFile.parents:
                    return objKept
        return None

    # Putting mods in

    @contextlib.contextmanager
    def _opened(self, pthFile: Path, strName: str) -> Iterator[tuple[Path, Plan]]:
        """Unpacks a file in a place that is thrown away afterwards, and sorts out what is in it."""
        with tempfile.TemporaryDirectory(prefix="xkpal-") as strTemporary:
            pthFolder = Path(strTemporary)
            lstNames = archive.unpack(pthFile, pthFolder)

            def package(strInfo: str) -> str:
                """Reads the name of a Workshop mod."""
                try:
                    return str(json.loads((pthFolder / strInfo).read_text(encoding="utf-8-sig")).get("PackageName") or "")
                except (OSError, ValueError, AttributeError):
                    return ""

            if strLoader := placing.brings_loader(lstNames):
                raise ValueError(
                    f"That file brings {strLoader} along. Install {strLoader} from the community tools, "
                    "so that it stays up to date, and choose the file with only the mod."
                )
            objPlan = placing.sort_out(lstNames, strName, package)
            if not objPlan.dicMoves:
                raise ValueError(placing.refuse(lstNames))
            yield pthFolder, objPlan

    @staticmethod
    def _targets(objLayout: ServerLayout, objPlan: Plan) -> dict[str, str]:
        """Where each file goes, as a name inside the server's folder, with the name inside the package."""
        if tupNeeds := placing.missing(objLayout, objPlan):
            strNeeds = " and ".join({placing.UE4SS: "UE4SS", placing.SCHEMA: "PalSchema"}[strNeed] for strNeed in tupNeeds)
            strWords = f"This is a {objPlan.kinds}, which needs {strNeeds}."
            if not objLayout.blnWindows:
                strWords += " UE4SS only works with the Windows version of the server."
            raise Lacking(tupNeeds, strWords)
        dicTargets = {}
        for strInside, (enmHome, strPlace) in objPlan.dicMoves.items():
            pthTarget = placing.folder(objLayout, enmHome) / Path(*PurePosixPath(strPlace).parts)
            strTarget = pthTarget.relative_to(objLayout.pthRoot).as_posix()
            if strTarget in dicTargets:
                raise ValueError(
                    f"That file holds {pthTarget.name} more than once, so it is a choice between variants. "
                    "Unpack it yourself, and add only the one you want."
                )
            dicTargets[strTarget] = strInside
        return dicTargets

    def _replaces(
        self, objLayout: ServerLayout, objFrom: Origin, dicTargets: dict[str, str], pthFolder: Path, strReplaces: str
    ) -> Kept | None:
        """Finds the entry that this is a new version of. Refuses to write over anything else."""
        lstKept = self.kept(objLayout)
        objOld = next((objKept for objKept in lstKept if objKept.strId == strReplaces), None)
        lstThere = [
            strTarget
            for strTarget in dicTargets
            if not _is_shared(strTarget) and placing.as_it_is(objLayout.pthRoot / strTarget).exists()
        ]
        blnSame = bool(lstThere) and len(lstThere) == sum(not _is_shared(strTarget) for strTarget in dicTargets)
        for strTarget in lstThere:
            pthThere = placing.as_it_is(objLayout.pthRoot / strTarget)
            blnSame = blnSame and fingerprint(pthThere) == fingerprint(pthFolder / dicTargets[strTarget])
            objHolder = next((objKept for objKept in lstKept if strTarget in objKept.lstFiles), None)
            if (
                objOld is None
                and objHolder is not None
                and (objHolder.strSource, objHolder.strMod)
                == (
                    objFrom.strSource,
                    objFrom.strMod,
                )
            ):
                objOld = objHolder
            if objHolder is not None and objHolder is not objOld:
                raise ValueError(
                    f"{objHolder.strName} already has a file named {pthThere.name}. Remove it first, or keep only that one."
                )
            if objHolder is None and not blnSame:
                raise ValueError(f"{pthThere.stem} is already installed. Remove the old copy first.")
        if blnSame and objOld is not None:
            raise ValueError(f"{objOld.strName} is already installed, and this is the same version.")
        return objOld

    def put(
        self,
        objLayout: ServerLayout,
        pthFile: Path,
        objFrom: Origin,
        *,
        strReplaces: str = "",
        objPause: AbstractContextManager[None] | None = None,
        blnRunning: bool = False,
    ) -> Kept:
        """Puts a mod from a file in the server, or a new version in the place of the old one.

        objPause stops the server while files are replaced. It is only used for a new version, because new files
        do not get in the way of a server that runs. Without it, blnRunning says that a new version has to wait.
        Settings that were changed by hand are kept. When anything goes wrong, everything is as it was before.
        """
        with self._opened(pthFile, objFrom.strName) as (pthFolder, objPlan):
            dicTargets = self._targets(objLayout, objPlan)
            objOld = self._replaces(objLayout, objFrom, dicTargets, pthFolder, strReplaces)
            if objOld and objPause is None and blnRunning:
                raise ValueError(
                    f"This is another version of {objOld.strName}, which the server is using. Stop the server first."
                )
            pthRoot = objLayout.pthRoot
            # Several mods bring the same shared files. The first one to do so keeps them.
            for strTarget in [strTarget for strTarget in dicTargets if _is_shared(strTarget)]:
                if (pthRoot / strTarget).exists() and strTarget not in (objOld.lstFiles if objOld else ()):
                    del dicTargets[strTarget]
            objNew = Kept(
                strId=objOld.strId if objOld else uuid.uuid4().hex[:12],
                strName=objFrom.strName,
                strServer=str(pthRoot),
                strKinds=objPlan.kinds,
                strSource=objFrom.strSource,
                strMod=objFrom.strMod,
                strFile=objFrom.strFile,
                strVersion=objFrom.strVersion,
                strAuthor=objFrom.strAuthor,
                strPage=objFrom.strPage,
                dblAt=time.time(),
                lstFiles=sorted(dicTargets),
                dicMarks={
                    strTarget: fingerprint(pthFolder / strInside)
                    for strTarget, strInside in dicTargets.items()
                    if _is_setting(strTarget)
                },
            )
            with (objPause or nullcontext()) if objOld else nullcontext():
                if objOld:
                    self._keep_old(pthRoot, objOld)
                    objNew.dicBefore = {
                        "version": objOld.strVersion,
                        "file": objOld.strFile,
                        "files": objOld.lstFiles,
                        "marks": objOld.dicMarks,
                    }
                    objNew.lstSpared = self._changed(pthRoot, objOld, set(dicTargets))
                try:
                    self._write(
                        objLayout, objNew, objOld, objPlan, {strTo: pthFolder / strIn for strTo, strIn in dicTargets.items()}
                    )
                except (OSError, ValueError):
                    self._undo(pthRoot, objNew, objOld)
                    raise
                self._save(objNew)
            return objNew

    def _write(
        self, objLayout: ServerLayout, objNew: Kept, objOld: Kept | None, objPlan: Plan, dicFiles: dict[str, Path]
    ) -> None:
        """Copies the files to their places. What is on stays on, and what somebody turned off stays off."""
        pthRoot = objLayout.pthRoot
        dicOff = {objPiece: self._was_off(objLayout, objPiece, objOld) for objPiece in objPlan.lstPieces}
        blnPaksOff = objOld is not None and any((pthRoot / (strFile + placing.OFF)).exists() for strFile in objOld.lstFiles)
        for strTarget, pthNew in dicFiles.items():
            if strTarget in objNew.lstSpared:
                continue
            pthTarget = placing.as_it_is(pthRoot / strTarget)
            if blnPaksOff and pthTarget.suffix.lower() in placing.PAK_ENDINGS:
                pthTarget = pthTarget.with_name(pthTarget.name + placing.OFF)
            _place(pthNew, pthTarget)
        if objOld:
            _take_out(pthRoot, [strFile for strFile in objOld.lstFiles if strFile not in dicFiles])
        for objPiece, blnOff in dicOff.items():
            if objPiece.enmHome is Home.SCRIPT:
                pthSwitch = placing.folder(objLayout, Home.SCRIPT) / objPiece.strName / "enabled.txt"
                if blnOff:
                    pthSwitch.unlink(missing_ok=True)
                else:
                    pthSwitch.touch()
                objNew.lstFiles = sorted({*objNew.lstFiles, pthSwitch.relative_to(pthRoot).as_posix()})
            elif objPiece.enmHome is Home.WORKSHOP and not objOld:
                mods.set_enabled(objLayout, objPiece.strName, True)

    def _undo(self, pthRoot: Path, objNew: Kept, objOld: Kept | None) -> None:
        """Takes back what was done before something went wrong, as far as that is possible."""
        lstBefore = objOld.lstFiles if objOld else []
        with contextlib.suppress(OSError, ValueError):
            _take_out(pthRoot, [strFile for strFile in objNew.lstFiles if strFile not in lstBefore])
        for strFile in lstBefore:
            pthOld = self._pthBefore / objNew.strId / strFile
            with contextlib.suppress(OSError, ValueError):
                if pthOld.is_file():
                    _place(pthOld, placing.as_it_is(pthRoot / strFile))

    @staticmethod
    def _was_off(objLayout: ServerLayout, objPiece: placing.Piece, objOld: Kept | None) -> bool:
        """Says if somebody turned a script mod off, so that an update does not turn it on again."""
        if objOld is None or objPiece.enmHome is not Home.SCRIPT:
            return False
        pthMod = placing.folder(objLayout, Home.SCRIPT) / objPiece.strName
        return pthMod.is_dir() and not (pthMod / "enabled.txt").exists()

    @staticmethod
    def _changed(pthRoot: Path, objOld: Kept, setStays: set[str]) -> list[str]:
        """The settings files that somebody changed since they were put there."""
        lstChanged = []
        for strFile, strMark in objOld.dicMarks.items():
            pthFile = placing.as_it_is(pthRoot / strFile)
            if strFile in setStays and pthFile.is_file() and fingerprint(pthFile) != strMark:
                lstChanged.append(strFile)
        return lstChanged

    # Taking them out, and going back

    def _keep_old(self, pthRoot: Path, objOld: Kept) -> None:
        """Copies the files of the version in use, before a new one takes their place."""
        pthOld = self._pthBefore / objOld.strId
        shutil.rmtree(pthOld, ignore_errors=True)
        for strFile in objOld.lstFiles:
            pthFile = placing.as_it_is(pthRoot / strFile)
            if pthFile.is_file():
                (pthOld / strFile).parent.mkdir(parents=True, exist_ok=True)
                copy_file(pthFile, pthOld / strFile)

    def go_back(self, objLayout: ServerLayout, objKept: Kept) -> Kept:
        """Puts the version from before the last update back. Settings that are there now stay."""
        dicBefore, pthOld, pthRoot = objKept.dicBefore, self._pthBefore / objKept.strId, objLayout.pthRoot
        if not dicBefore or not pthOld.is_dir():
            raise ValueError(f"There is no older version of {objKept.strName} to go back to.")
        lstFiles = [str(strFile) for strFile in dicBefore.get("files") or []]
        dicPlaces = {strFile: placing.as_it_is(pthRoot / strFile) for strFile in lstFiles}
        for strFile, pthTarget in dicPlaces.items():
            if (pthOld / strFile).is_file() and not (_is_setting(strFile) and pthTarget.exists()):
                _place(pthOld / strFile, pthTarget)
        _take_out(pthRoot, [strFile for strFile in objKept.lstFiles if strFile not in dicPlaces])
        objBack = replace(
            objKept,
            strVersion=str(dicBefore.get("version") or ""),
            strFile=str(dicBefore.get("file") or ""),
            lstFiles=lstFiles,
            dicMarks=dict(dicBefore.get("marks") or {}),
            dicBefore={},
        )
        self._save(objBack)
        shutil.rmtree(pthOld, ignore_errors=True)
        return objBack

    def take_out(self, objLayout: ServerLayout, objKept: Kept) -> None:
        """Takes a mod out: the files this app put there, and what the mod wrote into its own folder."""
        for objMod in mods.list_mods(objLayout):
            if objMod.strPackage and self.holder(objLayout, objMod.pthLocation, [objKept]):
                mods.set_enabled(objLayout, objMod.strPackage, False)
        _take_out(objLayout.pthRoot, objKept.lstFiles)
        # What such a mod wrote into its own folder since then goes too.
        for enmHome in (Home.WORKSHOP, Home.SCRIPT, Home.SCHEMA):
            with contextlib.suppress(ValueError):
                strPlace = placing.folder(objLayout, enmHome).relative_to(objLayout.pthRoot).as_posix()
                for strFile in objKept.lstFiles:
                    strOwn = strFile[len(strPlace) + 1 :].partition("/")[0]
                    if strFile.startswith(f"{strPlace}/") and strOwn.lower() not in ("shared", "palschema"):
                        shutil.rmtree(objLayout.pthRoot / strPlace / strOwn, ignore_errors=True)
        self._save(objKept, blnGone=True)
        shutil.rmtree(self._pthBefore / objKept.strId, ignore_errors=True)


def _place(pthSource: Path, pthTarget: Path) -> None:
    """Copies a file next to its place first, so that a half one is never used."""
    pthTarget.parent.mkdir(parents=True, exist_ok=True)
    pthSpare = pthTarget.with_name(pthTarget.name + ".new")
    copy_file(pthSource, pthSpare)
    try:
        replace_with_retry(pthSpare, pthTarget)
    except PermissionError as excError:
        pthSpare.unlink(missing_ok=True)
        raise ValueError(f"{pthTarget.name} is in use. Stop the server first.") from excError


def _take_out(pthRoot: Path, lstFiles: list[str]) -> None:
    """Removes files, and then the folders that are left empty. The places for mods themselves stay."""
    setFolders: set[Path] = set()
    for strFile in lstFiles:
        pthFile = placing.as_it_is(pthRoot / strFile)
        try:
            pthFile.unlink(missing_ok=True)
        except PermissionError as excError:
            raise ValueError(f"{pthFile.name} is in use. Stop the server first.") from excError
        setFolders.update(pthUp for pthUp in pthFile.parents if pthRoot in pthUp.parents)
    for pthFolder in sorted(setFolders, key=lambda pthItem: len(pthItem.parts), reverse=True):
        if pthFolder.name.lower() not in ("mods", "workshop", "~mods", "logicmods", "mods-off"):
            with contextlib.suppress(OSError):
                pthFolder.rmdir()
