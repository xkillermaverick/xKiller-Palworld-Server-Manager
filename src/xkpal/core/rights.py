"""Who may read, change and run the server's files on Linux and a Mac, and what is wrong with that.

A server folder that was copied from Windows, unpacked by hand or once started with sudo often has the wrong
permissions. The server then does not start, does not save, or leaves its passwords open to every account on
the computer. This finds such files, says what it would change before it does, and can put it back.

Windows works with its own lists of rights. There, only the check that the folders can be written to is made.
"""

from __future__ import annotations

import contextlib
import os
import stat
import subprocess
import tempfile
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path, PurePath

import psutil

from .layout import LINUX, MAC, WINDOWS, ServerLayout
from .text import count

# The nine permission bits and the bit that lets new files take over the group of their folder.
BITS = 0o777 | stat.S_ISGID
# Groups that every account belongs to, so what they may do, everybody may do.
EVERYBODY = {"staff", "users", "everyone", "nogroup", "nobody"}
# Kinds of disks that forget Unix permissions.
FORGETFUL = {"vfat", "exfat", "msdos", "ntfs", "ntfs3", "fuseblk"}
CLOUDS = {"onedrive", "dropbox", "google drive", "googledrive", "icloud drive", "iclouddrive"}
# A server folder has a few thousand files. This stops a check of a folder that was picked by mistake.
MOST_FILES = 100_000
QUARANTINE = "com.apple.quarantine"


@dataclass(frozen=True, slots=True)
class Step:
    """One file or folder whose permissions are changed."""

    pthFile: Path
    intBefore: int
    intAfter: int
    blnFolder: bool = False
    # The group before and after. The same number means it stays.
    intGroupBefore: int = -1
    intGroupAfter: int = -1


@dataclass(frozen=True, slots=True)
class Finding:
    """One thing that is wrong, with everything needed to put it right."""

    strId: str
    strTitle: str
    strText: str
    tupSteps: tuple[Step, ...] = ()
    # Files that belong to somebody else. Only an administrator can hand them over.
    tupForeign: tuple[Path, ...] = ()
    # Files that macOS holds back because they came from the internet.
    tupHeld: tuple[Path, ...] = ()
    blnAdvice: bool = False

    @property
    def fixable(self) -> bool:
        """Says if the app can do something about it."""
        return bool(self.tupSteps or self.tupForeign or self.tupHeld)


@dataclass(frozen=True, slots=True)
class Places:
    """The files and folders to look at."""

    pthData: Path
    pthBackups: Path
    pthProgram: Path
    pthSteam: Path | None = None
    objLayout: ServerLayout | None = None
    # A group of people who look after the server together, or nothing.
    strGroup: str = ""
    strServerUser: str = ""


# Looking


def check(objPlaces: Places) -> list[Finding]:
    """Everything that is wrong, the most important first."""
    lstResult = [*_disk(objPlaces), *_cloud(objPlaces)]
    if WINDOWS:
        return lstResult + _closed(objPlaces)
    if any(objItem.strId == "forgets" for objItem in lstResult):
        # Changing permissions does nothing on such a disk, so there is no point in offering it.
        return lstResult
    lstAll = _server_files(objPlaces.objLayout) if objPlaces.objLayout else []
    lstForeign = _foreign(objPlaces, lstAll)
    return [
        *lstForeign,
        *_run(objPlaces),
        *_locked(lstAll, objPlaces),
        *_private(objPlaces),
        *_open(lstAll),
        *_group(objPlaces, lstAll),
        *_held(objPlaces),
        *_root(objPlaces),
        *lstResult,
        *([] if lstForeign else _closed(objPlaces)),
    ]


def _too_wide(pthRoot: Path) -> bool:
    """Says if a folder holds much more than a server: the whole disk, or the home folder and what is above it."""
    pthReal = pthRoot.resolve()
    return Path.home().resolve().is_relative_to(pthReal)


def _server_files(objLayout: ServerLayout) -> list[tuple[Path, os.stat_result]]:
    """All of the server's files. None when it has no folder of its own, so that nothing else is changed by mistake."""
    return [] if _too_wide(objLayout.pthRoot) else list(_walk(objLayout.pthRoot))


def look(pthFile: Path) -> os.stat_result | None:
    """What the computer knows about a file, never about what a link points to."""
    try:
        return pthFile.lstat()
    except OSError:
        return None


def _walk(pthRoot: Path) -> Iterator[tuple[Path, os.stat_result]]:
    """The folder and everything in it. Links are left out, so nothing outside the folder is ever touched."""
    objTop = look(pthRoot)
    if objTop is None or not stat.S_ISDIR(objTop.st_mode):
        return
    yield pthRoot, objTop
    intSeen = 0
    lstOpen = [pthRoot]
    while lstOpen and intSeen < MOST_FILES:
        with contextlib.suppress(OSError), os.scandir(lstOpen.pop()) as objEntries:
            for objEntry in objEntries:
                intSeen += 1
                with contextlib.suppress(OSError):
                    objState = objEntry.stat(follow_symlinks=False)
                    if stat.S_ISDIR(objState.st_mode):
                        lstOpen.append(Path(objEntry.path))
                    elif not stat.S_ISREG(objState.st_mode):
                        continue
                    yield Path(objEntry.path), objState


def _step(pthFile: Path, objState: os.stat_result, intAfter: int, intGroup: int = -1) -> Step:
    """A change of one file, from what it is now."""
    return Step(
        pthFile,
        stat.S_IMODE(objState.st_mode) & BITS,
        intAfter & BITS,
        stat.S_ISDIR(objState.st_mode),
        objState.st_gid,
        objState.st_gid if intGroup < 0 else intGroup,
    )


def _shared_by_all(intGroup: int) -> bool:
    """Says if a group is one that everybody belongs to."""
    return group_name(intGroup) in EVERYBODY


def _others(objState: os.stat_result) -> int:
    """What other accounts may do with a file: 4 read, 2 change, 1 run or go in."""
    intResult = objState.st_mode & 0o7
    if _shared_by_all(objState.st_gid):
        intResult |= objState.st_mode >> 3 & 0o7
    return intResult


def _reachable(pthFile: Path) -> bool:
    """Says if other accounts can get to a file at all. A closed folder above it keeps everybody out."""
    for pthAbove in pthFile.absolute().parents:
        objState = look(pthAbove)
        if objState is not None and stat.S_ISLNK(objState.st_mode):
            with contextlib.suppress(OSError):
                objState = pthAbove.stat()
        if objState is not None and not _others(objState) & 1:
            return False
    return True


def _run(objPlaces: Places) -> list[Finding]:
    """Programs that the computer refuses to run."""
    lstPrograms: list[Path] = []
    if objPlaces.objLayout is not None:
        lstPrograms += [objPlaces.objLayout.launcher, objPlaces.objLayout.console_binary]
    if objPlaces.pthSteam is not None:
        lstPrograms += [
            objPlaces.pthSteam / strName
            for strName in ("steamcmd.sh", "linux32/steamcmd", "linux32/steamerrorreporter", "linux64/steamcmd")
        ]
    lstPrograms.append(objPlaces.pthProgram / ("Launcher.command" if MAC else "Launcher.sh"))
    lstSteps = []
    for pthFile in lstPrograms:
        objState = look(pthFile)
        if (
            objState is not None
            and stat.S_ISREG(objState.st_mode)
            and not objState.st_mode & stat.S_IXUSR
            and _mine(objState)
        ):
            # Whoever may read it may also run it, as usual for programs.
            lstSteps.append(_step(pthFile, objState, objState.st_mode | (objState.st_mode & 0o444) >> 2 | stat.S_IXUSR))
    if not lstSteps:
        return []
    return [
        Finding(
            "run",
            f"{count(len(lstSteps), 'program')} may not run",
            f"This happens when files are copied from Windows or unpacked by hand: {_names(lstSteps)}.",
            tuple(lstSteps),
        )
    ]


def _mine(objState: os.stat_result) -> bool:
    """Says if this account may change the permissions of a file. Only its owner and root may."""
    return os.geteuid() in (0, objState.st_uid)


def _locked(lstAll: Sequence[tuple[Path, os.stat_result]], objPlaces: Places) -> list[Finding]:
    """Own files that not even the owner may change. The settings files are left out, the settings check has those."""
    assert objPlaces.objLayout is not None or not lstAll
    lstSteps = []
    for pthFile, objState in lstAll:
        blnFolder = stat.S_ISDIR(objState.st_mode)
        intNeeded = 0o700 if blnFolder else 0o600
        if objState.st_mode & intNeeded == intNeeded or not _mine(objState):
            continue
        if objPlaces.objLayout is not None and not blnFolder and pthFile.parent == objPlaces.objLayout.config:
            continue
        lstSteps.append(_step(pthFile, objState, objState.st_mode | intNeeded))
    if not lstSteps:
        return []
    return [
        Finding(
            "locked",
            f"{count(len(lstSteps), 'file')} cannot be changed",
            f"The server cannot save to them and updates cannot replace them: {_names(lstSteps)}.",
            tuple(lstSteps),
        )
    ]


def _private(objPlaces: Places) -> list[Finding]:
    """Folders with passwords, players or keys that other accounts on this computer can open."""
    lstFolders = [objPlaces.pthData, objPlaces.pthBackups]
    if objPlaces.objLayout is not None:
        lstFolders += [objPlaces.objLayout.saved, objPlaces.objLayout.binaries / "PalDefender"]
    lstSteps = []
    for pthFolder in dict.fromkeys(lstFolders):
        objState = look(pthFolder)
        if objState is None or not stat.S_ISDIR(objState.st_mode) or not _mine(objState):
            continue
        # Closing the folder is enough: nobody can get to what is inside, also not to files made later.
        if _others(objState) and _reachable(pthFolder):
            intAfter = objState.st_mode & ~0o007
            if _shared_by_all(objState.st_gid):
                intAfter &= ~0o070
            lstSteps.append(_step(pthFolder, objState, intAfter))
    if not lstSteps:
        return []
    return [
        Finding(
            "private",
            "Other accounts can read your passwords",
            "The server keeps its passwords as plain text. Anyone with an account on this computer can open "
            f"{_names(lstSteps)}. Closing the folder keeps them out.",
            tuple(lstSteps),
        )
    ]


def _open(lstAll: Sequence[tuple[Path, os.stat_result]]) -> list[Finding]:
    """Files that every account may change. Someone could swap the server's program."""
    if not lstAll or not _reachable(lstAll[0][0]):
        return []
    lstSteps = []
    for pthFile, objState in lstAll:
        if not _others(objState) & 2 or not _mine(objState):
            continue
        intAfter = objState.st_mode & ~0o002
        if _shared_by_all(objState.st_gid):
            intAfter &= ~0o020
        lstSteps.append(_step(pthFile, objState, intAfter))
    if not lstSteps:
        return []
    return [
        Finding(
            "open",
            f"Everybody may change {count(len(lstSteps), 'file')}",
            "Any account or program on this computer could replace them, and the server would run what it finds. "
            f"This is what chmod 777 does: {_names(lstSteps)}.",
            tuple(lstSteps),
        )
    ]


def _foreign(objPlaces: Places, lstAll: Sequence[tuple[Path, os.stat_result]]) -> list[Finding]:
    """Files that belong to another account, usually root after one start with sudo."""
    if os.geteuid() == 0:
        return []
    lstFiles = [*lstAll, *_walk(objPlaces.pthData)]
    if not objPlaces.pthBackups.is_relative_to(objPlaces.pthData):
        lstFiles += _walk(objPlaces.pthBackups)
    # A file of somebody else is fine when the shared group may change it.
    lstForeign = [
        (pthFile, objState)
        for pthFile, objState in lstFiles
        if objState.st_uid != os.geteuid() and not (objPlaces.strGroup and os.access(pthFile, os.R_OK | os.W_OK))
    ]
    if not lstForeign:
        return []
    strOwners = ", ".join(sorted({_user(objState.st_uid) for _, objState in lstForeign}))
    return [
        Finding(
            "owner",
            f"{count(len(lstForeign), 'file')} {'belongs' if len(lstForeign) == 1 else 'belong'} to {strOwners}",
            "The server and this app cannot change them, so saving and updating can fail. "
            "Handing them over to you needs the administrator password once.",
            tupForeign=tuple(pthFile for pthFile, _ in lstForeign),
        )
    ]


def _root(objPlaces: Places) -> list[Finding]:
    """A server that may do everything on this computer."""
    blnApp = os.geteuid() == 0
    if not blnApp and objPlaces.strServerUser != "root":
        return []
    strFolder = str(objPlaces.objLayout.pthRoot) if objPlaces.objLayout else "the server's folder"
    return [
        Finding(
            "root",
            "This app runs as root" if blnApp else "The server runs as root",
            "A hole in the game or in a mod would then open the whole computer. Give the server an account of its own: "
            f'sudo useradd --create-home palworld, then sudo chown -R palworld: "{strFolder}", and start it from there.',
            blnAdvice=True,
        )
    ]


def _disk(objPlaces: Places) -> list[Finding]:
    """Disks where the server cannot run or cannot save."""
    if objPlaces.objLayout is None or not hasattr(os, "statvfs"):
        return []
    try:
        intFlags = os.statvfs(objPlaces.objLayout.pthRoot).f_flag
    except OSError:
        return []
    lstResult = []
    if intFlags & os.ST_RDONLY:
        lstResult.append(
            Finding("read-only", "The disk can only be read", "The server cannot save there. Move it to another disk.")
        )
    if intFlags & getattr(os, "ST_NOEXEC", 0):
        lstResult.append(
            Finding(
                "noexec",
                "This disk may not run programs",
                "It was connected with the option noexec. Take that option away, usually in /etc/fstab, or move the server.",
            )
        )
    if (strKind := _disk_kind(objPlaces.objLayout.pthRoot)) in FORGETFUL:
        lstResult.append(
            Finding(
                "forgets",
                "This disk does not keep permissions",
                f"It is a {strKind} disk, made for Windows. Every account can read the passwords on it, and the app cannot "
                "change that. A Linux disk such as ext4 is better for a server.",
                blnAdvice=True,
            )
        )
    return lstResult


def _disk_kind(pthFolder: Path) -> str:
    """The kind of the disk a folder is on, for example ext4."""
    with contextlib.suppress(OSError, psutil.Error, RuntimeError):
        strFolder = str(pthFolder.resolve())
        lstDisks = [
            (len(objDisk.mountpoint), objDisk.fstype.lower())
            for objDisk in psutil.disk_partitions(all=False)
            if PurePath(strFolder).is_relative_to(objDisk.mountpoint)
        ]
        return max(lstDisks, default=(0, ""))[1]
    return ""


def _cloud(objPlaces: Places) -> list[Finding]:
    """A server in a place where it should not be: inside a folder that a cloud program copies, or without its own."""
    if objPlaces.objLayout is None:
        return []
    if _too_wide(objPlaces.objLayout.pthRoot):
        return [
            Finding(
                "wide",
                "The server has no folder of its own",
                f"Its files lie loose in {objPlaces.objLayout.pthRoot}, so their permissions are not checked. "
                "Move them into a folder that holds only the server.",
                blnAdvice=True,
            )
        ]
    strPart = next((strPart for strPart in objPlaces.objLayout.pthRoot.parts if _plain(strPart) in CLOUDS), "")
    if not strPart:
        return []
    return [
        Finding(
            "cloud",
            f"The server is inside {strPart}",
            "The cloud program can hold a file while the game writes it, which damages worlds. "
            "Move the server out of it. Backups can stay there.",
            blnAdvice=True,
        )
    ]


def _plain(strPart: str) -> str:
    """A folder's name without the company that is added to it, as in OneDrive - Contoso."""
    return strPart.partition(" - ")[0].strip().lower()


def _closed(objPlaces: Places) -> list[Finding]:
    """Folders this app cannot write to, tried for real. Windows says too little about it in any other way."""
    lstFolders = [objPlaces.pthData, objPlaces.pthBackups]
    if objPlaces.objLayout is not None:
        lstFolders.append(objPlaces.objLayout.pthRoot)
    lstClosed = [pthFolder for pthFolder in dict.fromkeys(lstFolders) if pthFolder.is_dir() and not can_write(pthFolder)]
    if not lstClosed:
        return []
    strWhere = " and ".join(str(pthFolder) for pthFolder in lstClosed)
    strWhy = (
        "Windows lets only administrators write in Program Files. Move the server to a folder such as C:\\PalServer."
        if WINDOWS and "program files" in strWhere.lower()
        else "Pick another folder, or let an administrator give you the right to change it."
    )
    return [Finding("closed", "This app may not write in every folder it needs", f"{strWhere} is closed. {strWhy}")]


def can_write(pthFolder: Path) -> bool:
    """Tries to make a file, which is gone again at once."""
    try:
        with tempfile.TemporaryFile(dir=pthFolder):
            return True
    except OSError:
        return False


def _held(objPlaces: Places) -> list[Finding]:
    """Files of this app that macOS holds back because they were downloaded."""
    if not MAC:
        return []
    lstHeld = [
        pthFile
        for strName in ("Launcher.command", "launch.py")
        if (pthFile := objPlaces.pthProgram / strName).is_file() and xattr("-p", QUARANTINE, str(pthFile)) is not None
    ]
    if not lstHeld:
        return []
    return [
        Finding(
            "held",
            "macOS holds this app back",
            "It came from the internet, so macOS asks or refuses when you open it. Allow it only if you got it from "
            "xKiller's page on GitHub.",
            tupHeld=tuple(lstHeld),
        )
    ]


def xattr(*strWords: str) -> str | None:
    """Runs the Mac's tool for extra file marks. None means it did not work or the mark is not there."""
    try:
        objResult = subprocess.run(["/usr/bin/xattr", *strWords], capture_output=True, text=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return objResult.stdout.strip() if objResult.returncode == 0 else None


# Sharing with a group


def group_name(intGroup: int) -> str:
    """The name of a group, or its number when it has none."""
    try:
        import grp

        return grp.getgrgid(intGroup).gr_name
    except (ImportError, KeyError, OverflowError):
        return str(intGroup)


def _user(intUser: int) -> str:
    """The name of an account, or its number when it has none."""
    try:
        import pwd

        return pwd.getpwuid(intUser).pw_name
    except (ImportError, KeyError, OverflowError):
        return f"account {intUser}"


def groups() -> list[str]:
    """The groups you belong to that can be used for sharing. The system's own are left out."""
    if not LINUX:
        return []
    setNumbers = {intGroup for intGroup in os.getgroups() if 1000 <= intGroup < 65534}
    # Most systems give every account a group with its own name. Nobody else is in that one.
    return sorted({group_name(intGroup) for intGroup in setNumbers} - EVERYBODY - {_user(os.geteuid())})


def _group(objPlaces: Places, lstAll: Sequence[tuple[Path, os.stat_result]]) -> list[Finding]:
    """Files that the group you share with cannot use yet."""
    if not objPlaces.strGroup:
        return []
    lstSteps = sharing_steps(objPlaces.strGroup, lstAll)
    if not lstSteps:
        return []
    return [
        Finding(
            "group",
            f"{objPlaces.strGroup} cannot use {count(len(lstSteps), 'file')}",
            "The server is shared with this group, but these files were made without it.",
            tuple(lstSteps),
        )
    ]


def sharing_steps(strGroup: str, lstAll: Iterable[tuple[Path, os.stat_result]]) -> list[Step]:
    """What has to change so that a group can use the files too, now and those made later."""
    import grp

    try:
        intGroup = grp.getgrnam(strGroup).gr_gid
    except KeyError:
        return []
    lstSteps = []
    for pthFile, objState in lstAll:
        intMode = stat.S_IMODE(objState.st_mode)
        intAfter = intMode | 0o060
        if stat.S_ISDIR(objState.st_mode):
            intAfter |= stat.S_IXGRP | stat.S_ISGID
        elif intMode & stat.S_IXUSR:
            intAfter |= stat.S_IXGRP
        if _mine(objState) and (intAfter & BITS != intMode & BITS or objState.st_gid != intGroup):
            lstSteps.append(_step(pthFile, objState, intAfter, intGroup))
    return lstSteps


def _closing_steps(strGroup: str, lstAll: Iterable[tuple[Path, os.stat_result]]) -> list[Step]:
    """What has to change so that a group cannot use the files any more."""
    return [
        _step(pthFile, objState, objState.st_mode & ~0o070 & ~stat.S_ISGID, os.getegid())
        for pthFile, objState in lstAll
        if group_name(objState.st_gid) == strGroup and _mine(objState)
    ]


def share(objLayout: ServerLayout, strGroup: str, strBefore: str = "") -> Finding | None:
    """What sharing the server with a group would change, or None when there is nothing to change.

    No group means that sharing with the one before ends.
    """
    lstAll = _server_files(objLayout)
    lstSteps = sharing_steps(strGroup, lstAll) if strGroup else _closing_steps(strBefore, lstAll)
    if not lstSteps:
        return None
    if not strGroup:
        return Finding("group", f"Stop sharing with {strBefore}", "Only you can use these files then.", tuple(lstSteps))
    return Finding(
        "group",
        f"Share the server with {strGroup}",
        "Everyone in this group can then read and change the server's files, including its passwords and worlds.",
        tuple(lstSteps),
    )


# Saying what would change


def _names(lstSteps: Sequence[Step], intMost: int = 3) -> str:
    """The names of the first files, and how many more there are."""
    lstNames = [objStep.pthFile.name for objStep in lstSteps[:intMost]]
    intMore = len(lstSteps) - len(lstNames)
    if intMore:
        return f"{', '.join(lstNames)} and {intMore} more"
    return _listed(lstNames)


def _listed(lstWords: Sequence[str]) -> str:
    """Words as they are said: a, b and c."""
    return " and ".join([", ".join(lstWords[:-1]), lstWords[-1]] if len(lstWords) > 1 else lstWords)


def _may(intBits: int, blnFolder: bool) -> str:
    """What permission bits let someone do, in words."""
    lstWords = []
    if intBits & 4 or (blnFolder and intBits & 1):
        lstWords.append("look inside" if blnFolder else "read it")
    if intBits & 2:
        lstWords.append("change it")
    if intBits & 1 and not blnFolder:
        lstWords.append("run it")
    return _listed(lstWords)


def _letters(intMode: int, blnFolder: bool) -> str:
    """The permissions as Linux writes them, for example rwxr-x---."""
    return stat.filemode(intMode | (stat.S_IFDIR if blnFolder else stat.S_IFREG))[1:]


def together(lstFindings: Iterable[Finding]) -> list[Step]:
    """All steps, with one for each file. Two things can be wrong with the same file."""
    dicSteps: dict[Path, Step] = {}
    for objItem in lstFindings:
        for objStep in objItem.tupSteps:
            objFirst = dicSteps.get(objStep.pthFile)
            if objFirst is None:
                dicSteps[objStep.pthFile] = objStep
                continue
            intAfter = objFirst.intAfter | objStep.intAfter & ~objStep.intBefore
            intAfter &= ~(objStep.intBefore & ~objStep.intAfter)
            blnMoves = objStep.intGroupAfter != objStep.intGroupBefore
            intGroup = objStep.intGroupAfter if blnMoves else objFirst.intGroupAfter
            dicSteps[objStep.pthFile] = replace(objFirst, intAfter=intAfter, intGroupAfter=intGroup)
    return list(dicSteps.values())


def describe(tupSteps: Sequence[Step]) -> list[tuple[str, str]]:
    """All changes as names and what happens to them. Files with the same change share one line, so nothing is left out."""
    dicSame: dict[tuple[bool, int, int, int, int], list[Step]] = {}
    for objStep in tupSteps:
        tupKey = (objStep.blnFolder, objStep.intBefore, objStep.intAfter, objStep.intGroupBefore, objStep.intGroupAfter)
        dicSame.setdefault(tupKey, []).append(objStep)
    lstResult = []
    for (blnFolder, intBefore, intAfter, intGroupBefore, intGroupAfter), lstSteps in dicSame.items():
        lstWords = []
        # The same news for several people is one sentence.
        dicNews: dict[str, list[str]] = {}
        for strWho, intShift in (("you", 6), ("the group", 3), ("everybody else", 0)):
            intGained, intLost = (intFrom >> intShift & 7 for intFrom in (intAfter & ~intBefore, intBefore & ~intAfter))
            if strGained := _may(intGained, blnFolder):
                dicNews.setdefault(f"can now {strGained}", []).append(strWho)
            if strLost := _may(intLost, blnFolder):
                dicNews.setdefault(f"can no longer {strLost}", []).append(strWho)
        for strNews, lstWho in dicNews.items():
            strSentence = f"{_listed(lstWho)} {strNews}."
            lstWords.append(strSentence[0].upper() + strSentence[1:])
        if intGroupBefore != intGroupAfter:
            lstWords.append(f"Group: {group_name(intGroupBefore)} becomes {group_name(intGroupAfter)}.")
        if (intBefore ^ intAfter) & stat.S_ISGID:
            lstWords.append("New files inside take over the group.")
        strBefore, strAfter = _letters(intBefore, blnFolder), _letters(intAfter, blnFolder)
        lstWords.append(f"({strBefore} to {strAfter})" if strBefore != strAfter else "")
        strMany = "folder" if blnFolder else "file"
        strName = _names(lstSteps) if len(lstSteps) < 4 else f"{count(len(lstSteps), strMany)}: {_names(lstSteps, 2)}"
        lstResult.append((strName, " ".join(filter(None, lstWords))))
    return lstResult
