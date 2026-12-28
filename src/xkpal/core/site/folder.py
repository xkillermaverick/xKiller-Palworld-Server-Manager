"""The one folder whose files can be reached from the control panel.

The person at this computer picks it. Everything asked for has to be inside it: links that lead out, other drives, and
the folders of the system or the app are refused. What is removed or replaced goes to a bin and can be put back.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import stat
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..files import PRIVATE, from_row, move_file, read_json, remove_tree, to_row, write_json
from ..layout import WINDOWS
from ..settings import SiteSettings
from .people import SiteError

# Files that hold the admin password or a key. They are never shown, whoever asks.
SECRET = frozenset(("palworldsettings.ini", "gameusersettings.ini", "worldoption.sav", "token.json", "tokens.json"))
SECRET_ENDS = (".pem", ".key", ".pfx", ".p12")
# What Windows, Linux or a Mac can run. The game's own mods need .dll files, so those are named with the programs.
PROGRAMS = frozenset(
    [
        ".exe",
        ".com",
        ".bat",
        ".cmd",
        ".ps1",
        ".psm1",
        ".psd1",
        ".vbs",
        ".vbe",
        ".js",
        ".jse",
        ".wsf",
        ".wsh",
        ".hta",
        ".msi",
        ".msp",
        ".msix",
        ".appx",
        ".scr",
        ".pif",
        ".cpl",
        ".dll",
        ".sys",
        ".drv",
        ".ocx",
        ".lnk",
        ".url",
        ".reg",
        ".inf",
        ".jar",
        ".py",
        ".pyw",
        ".sh",
        ".bash",
        ".run",
        ".so",
        ".dylib",
        ".app",
        ".command",
        ".appimage",
        ".deb",
        ".rpm",
        ".scf",
        ".library-ms",
        ".gadget",
        ".application",
    ]
)
_DEVICE = re.compile(r"^(con|prn|aux|nul|conin\$|conout\$|clock\$|(com|lpt)[0-9¹²³])(\..*)?$", re.IGNORECASE)
_BAD = re.compile(r'[<>:"|?*\\\x00-\x1f\x7f]')
MOST_SHOWN = 2000
SPARE_ROOM = 1024**3  # A full drive stops the server from saving, so this much always stays free.


def check_room(pthFolder: Path, intSize: int) -> None:
    """Refuses what would fill the drive this folder is on."""
    if shutil.disk_usage(pthFolder).free < intSize + SPARE_ROOM:
        raise SiteError("There is not enough room on the server's drive.")


@dataclass(slots=True)
class Thrown:
    """Something in the bin."""

    strId: str
    strPlace: str
    dblAt: float
    strBy: str
    intSize: int
    blnFolder: bool = False
    # A new file with the same name took its place.
    blnReplaced: bool = False


@dataclass(frozen=True, slots=True)
class Item:
    """One line of the list of files."""

    strName: str
    blnFolder: bool
    intSize: int
    dblChanged: float


def _system_folders() -> list[Path]:
    """Folders that belong to the system. Nothing in them, and nothing above them, may be opened to the network."""
    if WINDOWS:
        lstNames = [
            "SystemRoot",
            "ProgramFiles",
            "ProgramFiles(x86)",
            "ProgramW6432",
            "ProgramData",
            "APPDATA",
            "LOCALAPPDATA",
        ]
        return [Path(strFolder) for strName in lstNames if (strFolder := os.environ.get(strName))]
    lstPlaces = (
        "/bin /boot /dev /etc /lib /lib32 /lib64 /proc /root /run /sbin /sys /usr /var /System /Library /Applications"
    )
    return [Path(strFolder) for strFolder in lstPlaces.split()]


def check_root(pthFolder: Path, lstOurs: list[Path], pthServer: Path | None = None) -> Path:
    """Says if a folder may be opened, and gives it in its full form. Raises SiteError with the reason.

    The server folder is fine wherever it is, because Steam often puts it below Program Files.
    """
    try:
        pthReal = pthFolder.expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as excError:
        raise SiteError("That folder is not there.") from excError
    if not pthReal.is_dir():
        raise SiteError("Choose a folder.")
    if str(pthReal).startswith("\\\\"):
        raise SiteError("Choose a folder on this computer. A shared folder can lead anywhere.")
    if pthReal.parent == pthReal or os.path.ismount(pthReal):
        raise SiteError("A whole drive cannot be opened. Make a folder for it.")
    pthHome = Path.home().resolve()
    if pthReal == pthHome or pthReal in pthHome.parents:
        raise SiteError("That folder holds everything of this user. Make a folder for it.")
    for pthOurs in lstOurs:
        pthPlace = pthOurs.resolve()
        if pthReal == pthPlace or pthReal in pthPlace.parents or pthPlace in pthReal.parents:
            raise SiteError("That folder belongs to this app and holds its passwords. Choose another one.")
    if pthServer is not None and (pthReal == (pthServer := pthServer.resolve()) or pthServer in pthReal.parents):
        return pthReal
    for pthSystem in _system_folders():
        pthPlace = pthSystem.resolve()
        if pthReal == pthPlace or pthReal in pthPlace.parents or pthPlace in pthReal.parents:
            # Temporary folders and drives that are attached later are below these on a Mac and on Linux.
            if any(
                pthReal.is_relative_to(strOpen) and str(pthReal) != strOpen for strOpen in ("/run/media", "/var/lib/xkiller")
            ):
                continue
            raise SiteError("That folder belongs to the system. Choose another one.")
    return pthReal


def check_name(strName: str) -> str:
    """Refuses names that mean something special on any system."""
    if not strName or strName in (".", "..") or len(strName) > 200:
        raise SiteError("That name cannot be used.")
    if _BAD.search(strName) or "/" in strName or strName != strName.strip() or strName.endswith("."):
        raise SiteError("That name has a character that cannot be used.")
    if _DEVICE.match(strName):
        raise SiteError("That name belongs to the system.")
    return strName


def is_secret(strName: str) -> bool:
    """Says if a file is one that is never shown."""
    strPlain = strName.casefold()
    return strPlain in SECRET or strPlain.endswith(SECRET_ENDS)


def is_program(strName: str) -> bool:
    """Says if a file can run. Every ending counts, so ``map.exe.pak`` is fine and ``map.pak.exe`` is not."""
    return Path(strName.casefold()).suffix in PROGRAMS


def _is_link(objInfo: os.stat_result) -> bool:
    """Says if this is a link, or one of the other things in Windows that lead somewhere else."""
    return stat.S_ISLNK(objInfo.st_mode) or bool(getattr(objInfo, "st_file_attributes", 0) & 0x400)


class SafeFolder:
    """The files of one folder, for people who are allowed to see them."""

    def __init__(self, pthRoot: Path, pthBin: Path, objOptions: SiteSettings) -> None:
        """``pthRoot`` was checked before. The bin is outside of it, in the app's own folder."""
        self.pthRoot, self._pthBin, self._objOptions = pthRoot, pthBin, objOptions
        self._lckGuard = threading.RLock()

    # Finding

    def place(self, strPlace: str) -> Path:
        """Turns what was asked for into a place inside the folder. Every step on the way is looked at."""
        pthNow = self.pthRoot
        lstParts = [strPart for strPart in strPlace.split("/") if strPart]
        if len(lstParts) > 40:
            raise SiteError("That is too deep.")
        for strPart in lstParts:
            pthNow = pthNow / check_name(strPart)
            try:
                if _is_link(pthNow.lstat()):
                    raise SiteError("That is a link. Links are not followed here.")
            except FileNotFoundError:
                continue
            except OSError as excError:
                raise SiteError("That cannot be opened.") from excError
        if lstParts and is_secret(lstParts[-1]):
            raise SiteError("That file holds a password, so it can only be changed in the app.")
        # Short names such as PROGRA~1 come out in full here, so nothing gets past the checks above.
        pthReal = pthNow.resolve()
        if pthReal != self.pthRoot and self.pthRoot not in pthReal.parents:
            raise SiteError("That is outside of the folder.")
        if pthReal != self.pthRoot and is_secret(pthReal.name):
            raise SiteError("That file holds a password, so it can only be changed in the app.")
        return pthReal

    def show(self, strPlace: str) -> list[Item]:
        """What is in a folder: folders first, then files, by name."""
        pthFolder = self.place(strPlace)
        lstFound: list[Item] = []
        try:
            with os.scandir(pthFolder) as itrEntries:
                for objEntry in itrEntries:
                    try:
                        objInfo = objEntry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    if _is_link(objInfo) or is_secret(objEntry.name):
                        continue
                    blnFolder = stat.S_ISDIR(objInfo.st_mode)
                    if blnFolder or stat.S_ISREG(objInfo.st_mode):
                        lstFound.append(
                            Item(objEntry.name, blnFolder, 0 if blnFolder else objInfo.st_size, objInfo.st_mtime)
                        )
                    if len(lstFound) >= MOST_SHOWN:
                        break
        except (NotADirectoryError, FileNotFoundError) as excError:
            raise SiteError("That folder is not there any more.") from excError
        except OSError as excError:
            raise SiteError("That folder cannot be opened.") from excError
        return sorted(lstFound, key=lambda objItem: (not objItem.blnFolder, objItem.strName.casefold()))

    def file(self, strPlace: str) -> Path:
        """One file to download."""
        pthFile = self.place(strPlace)
        if not pthFile.is_file():
            raise SiteError("That file is not there any more.")
        return pthFile

    # Changing

    def check_upload(self, strPlace: str, strName: str, intSize: int) -> Path:
        """Says where an upload will go, or refuses it before the first byte."""
        check_name(strName)
        if is_program(strName) and not self._objOptions.blnPrograms:
            raise SiteError("Programs are not accepted here. The person at the server's computer can allow them.")
        if intSize > self._objOptions.intFileMb * 1024**2:
            raise SiteError(f"The largest file that is accepted here is {self._objOptions.intFileMb} MB.")
        if not self.place(strPlace).is_dir():
            raise SiteError("That folder is not there any more.")
        pthTarget = self.place(f"{strPlace}/{strName}")
        if pthTarget.is_dir():
            raise SiteError("There is a folder with that name.")
        check_room(self.pthRoot, intSize)
        return pthTarget

    def take_in(self, pthArrived: Path, strPlace: str, strName: str, strBy: str) -> bool:
        """Puts an upload in its place. A file that was there goes to the bin. Says if there was one."""
        with self._lckGuard:
            pthTarget = self.check_upload(strPlace, strName, pthArrived.stat().st_size)
            blnThere = pthTarget.exists()
            if blnThere:
                self._throw(pthTarget, strBy, blnReplaced=True)
            move_file(pthArrived, pthTarget)
        return blnThere

    def make_folder(self, strPlace: str, strName: str) -> None:
        """Makes a folder."""
        check_name(strName)
        pthFolder = self.place(f"{strPlace}/{strName}")
        try:
            pthFolder.mkdir()
        except FileExistsError as excError:
            raise SiteError("There is something with that name already.") from excError
        except OSError as excError:
            raise SiteError("The folder could not be made.") from excError

    def rename(self, strPlace: str, strName: str) -> None:
        """Gives a file or folder another name in the same folder."""
        check_name(strName)
        if is_secret(strName) or (is_program(strName) and not self._objOptions.blnPrograms):
            raise SiteError("That name cannot be used here.")
        with self._lckGuard:
            pthOld = self._existing(strPlace)
            pthNew = pthOld.with_name(strName)
            if pthNew.exists() and not (pthNew.samefile(pthOld)):
                raise SiteError("There is something with that name already.")
            try:
                pthOld.rename(pthNew)
            except OSError as excError:
                raise SiteError("It could not be renamed. The server may be using it.") from excError

    def _existing(self, strPlace: str) -> Path:
        """Something that is there and is not the folder itself."""
        pthItem = self.place(strPlace)
        if pthItem == self.pthRoot:
            raise SiteError("The folder itself stays.")
        if not pthItem.exists():
            raise SiteError("That is not there any more.")
        return pthItem

    # The bin

    @property
    def _list(self) -> Path:
        """The file that says what is in the bin."""
        return self._pthBin / "list.json"

    def thrown(self) -> list[Thrown]:
        """What is in the bin, the newest first."""
        varRaw = read_json(self._list)
        lstFound = []
        for varRow in varRaw if isinstance(varRaw, list) else []:
            try:
                objThrown = from_row(Thrown, varRow)
            except TypeError:
                continue
            if re.fullmatch(r"[0-9a-f]{24}", objThrown.strId) and (self._pthBin / objThrown.strId).exists():
                lstFound.append(objThrown)
        return sorted(lstFound, key=lambda objThrown: objThrown.dblAt, reverse=True)

    def _keep(self, lstThrown: list[Thrown]) -> None:
        """Writes down what is in the bin."""
        write_json(self._list, [to_row(objThrown) for objThrown in lstThrown], blnPrivate=True)

    def _throw(self, pthItem: Path, strBy: str, *, blnReplaced: bool = False) -> None:
        """Moves something to the bin."""
        blnFolder = pthItem.is_dir()
        objThrown = Thrown(
            secrets.token_hex(12),
            pthItem.relative_to(self.pthRoot).as_posix(),
            time.time(),
            strBy,
            0 if blnFolder else pthItem.stat().st_size,
            blnFolder,
            blnReplaced,
        )
        self._pthBin.mkdir(mode=PRIVATE, parents=True, exist_ok=True)
        try:
            move_file(pthItem, self._pthBin / objThrown.strId)
        except OSError as excError:
            raise SiteError("It could not be removed. The server may be using it.") from excError
        self._keep([objThrown, *self.thrown()])

    def remove(self, strPlace: str, strBy: str) -> None:
        """Moves a file or a folder to the bin."""
        with self._lckGuard:
            pthItem = self._existing(strPlace)
            if pthItem.is_dir():
                self._check_inside(pthItem)
            self._throw(pthItem, strBy)

    def _check_inside(self, pthFolder: Path) -> None:
        """A folder with a file that holds a password stays, because its new place would not hide it."""
        for _strFolder, _lstFolders, lstFiles in os.walk(pthFolder):
            if any(is_secret(strName) for strName in lstFiles):
                raise SiteError("There is a file with a password in that folder, so it can only be removed in the app.")

    def put_back(self, strId: str) -> str:
        """Takes something out of the bin again. Gives the place where it was."""
        with self._lckGuard:
            lstThrown = self.thrown()
            objThrown = next((objItem for objItem in lstThrown if objItem.strId == strId), None)
            if objThrown is None:
                raise SiteError("That is not in the bin any more.")
            pthTarget = self.place(objThrown.strPlace)
            if pthTarget.exists():
                raise SiteError("There is something with that name again. Rename or remove it first.")
            move_file(self._pthBin / objThrown.strId, pthTarget)
            self._keep([objItem for objItem in lstThrown if objItem is not objThrown])
        return objThrown.strPlace

    def empty(self, fncOld: Callable[[Thrown], bool] = lambda _objThrown: True) -> int:
        """Deletes what is in the bin for good, or only a part of it. Says how many things that were."""
        with self._lckGuard:
            lstThrown = self.thrown()
            lstGone = [objThrown for objThrown in lstThrown if fncOld(objThrown)]
            for objThrown in lstGone:
                pthItem = self._pthBin / objThrown.strId
                if pthItem.is_dir() and not pthItem.is_symlink():
                    remove_tree(pthItem)
                else:
                    pthItem.unlink(missing_ok=True)
            if lstGone:
                self._keep([objThrown for objThrown in lstThrown if objThrown not in lstGone])
        return len(lstGone)

    def tidy(self) -> int:
        """Deletes what was in the bin for longer than the user chose."""
        dblOldest = time.time() - self._objOptions.intBinDays * 86400
        return self.empty(lambda objThrown: objThrown.dblAt < dblOldest)
