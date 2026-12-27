"""Changes the permissions of the server's files, remembers how they were, and puts them back when asked."""

from __future__ import annotations

import contextlib
import os
import shlex
import shutil
import stat
import subprocess
import time
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import psutil

from . import pieces, rights
from .files import read_json, share_new_files, write_json
from .layout import LINUX
from .paths import program_folder
from .rights import BITS, QUARANTINE, Finding, Places, Step, look, xattr
from .text import count

if TYPE_CHECKING:
    from .engine import Engine

KEEP_UNDO = 10


class RightsError(RuntimeError):
    """Permissions could not be changed, in words the user can read."""


def owner_command(tupForeign: Sequence[Path], objPlaces: Places) -> list[str]:
    """The command that hands files over to you. It never follows links, so nothing outside is touched."""
    lstRoots = [objPlaces.pthData, objPlaces.pthBackups]
    if objPlaces.objLayout is not None:
        lstRoots.insert(0, objPlaces.objLayout.pthRoot)
    lstTop: list[Path] = []
    for pthRoot in lstRoots:
        blnNeeded = any(pthFile.is_relative_to(pthRoot) for pthFile in tupForeign)
        if blnNeeded and not any(pthRoot.is_relative_to(pthAbove) for pthAbove in lstTop):
            lstTop.append(pthRoot)
    return ["chown", "-R", "-h", "-P", f"{os.geteuid()}:{os.getegid()}", "--", *map(str, lstTop)]


class FileCare:
    """Looks after the permissions of one server: finds what is wrong, puts it right, and can undo that."""

    def __init__(self, objEngine: Engine) -> None:
        """Looks after the files of this engine's server."""
        self._objEngine = objEngine
        self._pthRecord = objEngine.objPaths.pthRoot / "rights.json"
        share_new_files(bool(objEngine.settings.objServer.strGroup))

    # Looking

    def places(self) -> Places:
        """The folders to look at, as they are chosen now."""
        objEngine = self._objEngine
        prcServer = objEngine.objProcess.find() if objEngine.objProcess is not None else None
        strUser = ""
        if prcServer is not None:
            with contextlib.suppress(psutil.Error, KeyError):
                strUser = prcServer.username()
        return Places(
            objEngine.objPaths.pthRoot,
            objEngine.backup_folder,
            pieces.home() or program_folder().parent.parent,
            objEngine.steamcmd.pthFolder,
            objEngine.objLayout if objEngine.objLayout is not None and objEngine.objLayout.pthRoot.is_dir() else None,
            objEngine.settings.objServer.strGroup,
            strUser,
        )

    def check(self) -> list[Finding]:
        """Everything that is wrong with the files now."""
        return rights.check(self.places())

    def sharing(self, strGroup: str) -> Finding | None:
        """What sharing with another group, or with nobody, would change. Nothing is changed by asking."""
        objLayout = self._objEngine.objLayout
        return rights.share(objLayout, strGroup, self._objEngine.settings.objServer.strGroup) if objLayout else None

    # Changing

    def share(self, strGroup: str, objChange: Finding | None) -> None:
        """Shares the server's files with a group from now on. No group means only you."""
        if strGroup and strGroup not in rights.groups():
            raise RightsError(f"You are not in the group {strGroup}, so you cannot share with it.")
        if objChange is not None:
            self.fix([objChange])
        self._objEngine.settings.objServer.strGroup = strGroup
        share_new_files(bool(strGroup))
        self._objEngine.save_settings()

    def _batches(self) -> list[dict]:
        """What was changed before, the newest last."""
        varStored = read_json(self._pthRecord)
        return [dicBatch for dicBatch in varStored if isinstance(dicBatch, dict)] if isinstance(varStored, list) else []

    def last(self) -> str:
        """What the last change was about, or nothing when there is nothing to put back."""
        lstBatches = self._batches()
        return str(lstBatches[-1].get("title", "")) if lstBatches else ""

    def fix(self, lstFindings: Sequence[Finding]) -> int:
        """Makes the changes and says how many files were changed. What cannot be changed is reported at the end."""
        lstDone: list[dict] = []
        lstRefused: list[str] = []
        # Files are handed over first. The other changes can need it.
        for objItem in lstFindings:
            if objItem.tupForeign:
                self._take_over(owner_command(objItem.tupForeign, self.places()))
        for objItem in lstFindings:
            for objStep in objItem.tupSteps:
                self._change(objStep, lstDone, lstRefused)
            for pthFile in objItem.tupHeld:
                strMark = xattr("-p", QUARANTINE, str(pthFile))
                if strMark is not None and xattr("-d", QUARANTINE, str(pthFile)) is not None:
                    lstDone.append({"file": str(pthFile), "mark": strMark})
        if lstDone:
            strTitle = lstFindings[0].strTitle if len(lstFindings) == 1 else f"{len(lstFindings)} things were fixed"
            dicBatch = {"time": time.time(), "title": strTitle, "files": lstDone}
            write_json(self._pthRecord, [*self._batches(), dicBatch][-KEEP_UNDO:], blnPrivate=True)
        if lstRefused:
            raise RightsError(f"{count(len(lstRefused), 'file')} could not be changed: {', '.join(lstRefused[:3])}.")
        return len(lstDone) + sum(len(objItem.tupForeign) for objItem in lstFindings)

    @staticmethod
    def _change(objStep: Step, lstDone: list[dict], lstRefused: list[str]) -> None:
        """Changes one file, unless it is not what it was when it was shown."""
        objState = look(objStep.pthFile)
        if objState is None:
            return
        intNow = stat.S_IMODE(objState.st_mode) & BITS
        # Two findings can be about the same file, so each one only adds and takes away its own bits.
        intAdd, intTake = objStep.intAfter & ~objStep.intBefore, objStep.intBefore & ~objStep.intAfter
        intWanted = (intNow | intAdd) & ~intTake
        if stat.S_ISLNK(objState.st_mode) or stat.S_ISDIR(objState.st_mode) is not objStep.blnFolder:
            lstRefused.append(objStep.pthFile.name)
            return
        try:
            if objStep.intGroupAfter != objStep.intGroupBefore:
                os.chown(objStep.pthFile, -1, objStep.intGroupAfter, follow_symlinks=False)
            objStep.pthFile.chmod(intWanted)
        except OSError:
            lstRefused.append(objStep.pthFile.name)
            return
        lstDone.append(
            {"file": str(objStep.pthFile), "before": intNow, "after": intWanted}
            | ({"group": objState.st_gid} if objStep.intGroupAfter != objStep.intGroupBefore else {})
        )

    @staticmethod
    def _take_over(lstCommand: Sequence[str]) -> None:
        """Hands files over to this account. Linux asks for the administrator password itself."""
        strAsk = shutil.which("pkexec")
        if not can_ask() or strAsk is None:
            raise RightsError(f"Run this once in a terminal, then check again: {typed(lstCommand)}")
        try:
            objResult = subprocess.run([strAsk, *lstCommand], capture_output=True, timeout=300, check=False)
        except (OSError, subprocess.TimeoutExpired) as excError:
            raise RightsError("The administrator password was not given, so nothing changed.") from excError
        if objResult.returncode in (126, 127):
            raise RightsError("The administrator password was not given, so nothing changed.")
        if objResult.returncode:
            raise RightsError("Some files could not be handed over to you.")

    def undo(self) -> int:
        """Puts the last change back. A file that was changed again since then is left alone."""
        lstBatches = self._batches()
        if not lstBatches:
            return 0
        intDone = 0
        # The other way around, so that a folder that was closed first is opened last.
        for dicRow in reversed(lstBatches.pop().get("files", [])):
            pthFile = Path(str(dicRow.get("file", "")))
            if "mark" in dicRow:
                intDone += xattr("-w", QUARANTINE, str(dicRow["mark"]), str(pthFile)) is not None
                continue
            objState = look(pthFile)
            if objState is None or stat.S_ISLNK(objState.st_mode):
                continue
            if stat.S_IMODE(objState.st_mode) & BITS != dicRow.get("after"):
                continue
            with contextlib.suppress(OSError, TypeError, ValueError):
                if "group" in dicRow:
                    os.chown(pthFile, -1, int(dicRow["group"]), follow_symlinks=False)
                pthFile.chmod(int(dicRow["before"]) & BITS)
                intDone += 1
        write_json(self._pthRecord, lstBatches, blnPrivate=True)
        return intDone


def can_ask() -> bool:
    """Says if Linux can show its own window for the administrator password."""
    blnScreen = bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
    return LINUX and blnScreen and shutil.which("pkexec") is not None


def typed(lstCommand: Sequence[str]) -> str:
    """A command as it is typed in a terminal, for an administrator."""
    return "sudo " + shlex.join(lstCommand)
