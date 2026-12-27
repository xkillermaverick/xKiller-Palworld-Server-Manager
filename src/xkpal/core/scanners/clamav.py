"""ClamAV, a free scanner for every system. Works with the installed one and with a portable one this app sets up."""

from __future__ import annotations

import contextlib
import getpass
import os
import platform
import re
import shutil
import tempfile
import zipfile
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import psutil

from ..download import download, fetch_json
from ..files import remove_tree, write_atomic
from ..layout import LINUX, MAC, WINDOWS
from ..tasks import Task
from .base import ScannerError, Threat, ask

RELEASES = "https://api.github.com/repos/Cisco-Talos/clamav/releases/latest"
PAGE = "https://www.clamav.net/downloads"
NEEDS_MEMORY = 1400 * 1024**2  # It reads its whole list of viruses into memory while it works.
LARGEST = "2000M"
_FOUND = re.compile(r"^(.*): (\S.*) FOUND$")
_TOO_LARGE = "Heuristics.Limits.Exceeded"
_VERSION = re.compile(r"ClamAV ([\d.]+)(?:/(\d+)/(.+))?")

# Where installers put it, in the order they are looked at.
_WINDOWS_PLACES = (r"%ProgramFiles%\ClamAV", r"%ProgramFiles(x86)%\ClamAV", r"%LOCALAPPDATA%\Programs\ClamAV")
_OTHER_PLACES = ("/usr/bin", "/usr/local/bin", "/opt/homebrew/bin", "/usr/local/clamav/bin", "/opt/local/bin", "/snap/bin")
_SIGN_PLACES = (
    "/var/lib/clamav",
    "/opt/homebrew/var/lib/clamav",
    "/usr/local/var/lib/clamav",
    "/usr/local/share/clamav",
    "/usr/local/clamav/share/clamav",
    "/opt/local/share/clamav",
)
# The names of the packages, for each kind of Linux.
_PACKAGES = (
    ("apt-get", ("apt-get", "install", "-y", "clamav", "clamav-freshclam")),
    ("dnf", ("dnf", "install", "-y", "clamav", "clamav-update")),
    ("pacman", ("pacman", "-S", "--noconfirm", "clamav")),
    ("zypper", ("zypper", "--non-interactive", "install", "clamav")),
    ("apk", ("apk", "add", "clamav")),
)


def _file(pthFolder: Path, strName: str) -> Path | None:
    """One of ClamAV's programs in a folder, if it is there."""
    pthProgram = pthFolder / (f"{strName}.exe" if WINDOWS else strName)
    return pthProgram if pthProgram.is_file() else None


def _has_signs(pthFolder: Path) -> bool:
    """Says if a folder holds a list of viruses that can be used."""
    return any((pthFolder / f"main.{strEnd}").is_file() for strEnd in ("cvd", "cld")) and any(
        (pthFolder / f"daily.{strEnd}").is_file() for strEnd in ("cvd", "cld")
    )


def read(strOutput: str) -> tuple[list[Threat], list[Path]]:
    """Finds the threats in what ClamAV says, and the files that were too large for it."""
    lstFound, lstLarge = [], []
    for strLine in strOutput.splitlines():
        objMatch = _FOUND.match(strLine.strip())
        if objMatch is None:
            continue
        if objMatch[2].startswith(_TOO_LARGE):
            lstLarge.append(Path(objMatch[1]))
        else:
            lstFound.append(Threat(Path(objMatch[1]), objMatch[2]))
    return lstFound, lstLarge


class ClamAv:
    """Finds ClamAV, sets it up when it is missing, keeps its list of viruses fresh, and asks it about files."""

    strId = "clamav"
    strName = "ClamAV"

    def __init__(self, pthTools: Path) -> None:
        """Keeps the portable one, and a list of viruses of its own, in the app's folder for tools."""
        self.pthOwn = pthTools / "clamav"
        self.pthSigns = pthTools / "clamav-signs"

    # Finding it

    def folder(self) -> Path | None:
        """Where ClamAV is. The portable one goes first, because this app keeps it up to date."""
        lstPlaces = [self.pthOwn]
        if WINDOWS:
            lstPlaces += [Path(os.path.expandvars(strPlace)) for strPlace in _WINDOWS_PLACES]
        else:
            lstPlaces += [Path(strPlace) for strPlace in _OTHER_PLACES]
        if strFound := shutil.which("clamscan"):
            lstPlaces.append(Path(strFound).parent)
        return next((pthPlace for pthPlace in lstPlaces if _file(pthPlace, "clamscan")), None)

    @property
    def portable(self) -> bool:
        """Says if the one in use was set up by this app."""
        return self.folder() == self.pthOwn

    def signs(self) -> Path | None:
        """The folder with the list of viruses: this app's own, or the one the system keeps fresh."""
        lstPlaces = [self.pthSigns]
        if pthFolder := self.folder():
            lstPlaces.append(pthFolder / "database")
        if not WINDOWS:
            lstPlaces += [Path(strPlace) for strPlace in _SIGN_PLACES]
        return next((pthPlace for pthPlace in lstPlaces if _has_signs(pthPlace)), None)

    def signs_from(self) -> float:
        """When the list of viruses was last renewed, as a time, or 0 when there is none."""
        pthFolder = self.signs()
        if pthFolder is None:
            return 0.0
        with contextlib.suppress(OSError):
            return max(pthItem.stat().st_mtime for pthItem in pthFolder.iterdir() if pthItem.name.startswith("daily."))
        return 0.0

    def problem(self) -> str:
        """Why it cannot be used yet."""
        if self.folder() is None:
            return "It is not on this computer."
        return "" if self.signs() else "It still needs its list of viruses."

    def about(self, objTask: Task) -> str:
        """Its version, in words."""
        pthFolder = self.folder()
        if pthFolder is None:
            return ""
        _, strOutput = ask([str(_file(pthFolder, "clamscan")), "--version"], objTask, dblLimit=60)
        objMatch = _VERSION.search(strOutput)
        return objMatch[1] if objMatch else ""

    # Asking it

    def _service_ready(self, pthFolder: Path, objTask: Task) -> bool:
        """Says if ClamAV already runs in the background, which is much faster because its list is in memory."""
        pthClient = _file(pthFolder, "clamdscan")
        if pthClient is None or self.portable:
            return False
        try:
            return ask([str(pthClient), "--ping", "1"], objTask, dblLimit=5)[0] == 0
        except ScannerError:
            return False

    def scan(self, lstPlaces: Sequence[Path], objTask: Task) -> list[Threat]:
        """Looks at files and folders, also inside zip files."""
        pthFolder, pthSigns = self.folder(), self.signs()
        if pthFolder is None or pthSigns is None:
            raise ScannerError(self.problem())
        if self._service_ready(pthFolder, objTask):
            lstCommand = [str(_file(pthFolder, "clamdscan")), "--no-summary", "--infected", "--stdout"]
            if not WINDOWS:
                lstCommand.append("--fdpass")  # The service may not be allowed to open our files itself.
        else:
            intFree = psutil.virtual_memory().available
            if intFree < NEEDS_MEMORY:
                raise ScannerError("It needs 1.4 GB of free memory for a moment, and this computer has less right now.")
            lstCommand = [
                str(_file(pthFolder, "clamscan")),
                f"--database={pthSigns}",
                "--no-summary",
                "--infected",
                "--stdout",
                "--recursive",
                f"--max-filesize={LARGEST}",
                f"--max-scansize={LARGEST}",
                "--max-scantime=1800000",
                "--alert-exceeds-max=yes",
            ]
        with tempfile.TemporaryDirectory(prefix="xkpal-") as strFolder:
            # A list in a file, because a long command line does not fit everywhere.
            pthList = Path(strFolder) / "places.txt"
            pthList.write_text("\n".join(map(str, lstPlaces)) + "\n", encoding="utf-8")
            intCode, strOutput = ask([*lstCommand, f"--file-list={pthList}"], objTask)
        lstFound, lstLarge = read(strOutput)
        if lstFound:
            return lstFound
        if lstLarge:
            raise ScannerError(f"{lstLarge[0].name} is too large for it to look at.")
        if intCode:
            strLast = next((strLine.strip() for strLine in reversed(strOutput.splitlines()) if strLine.strip()), "")
            raise ScannerError(f"It could not finish: {strLast[:200] or f'error {intCode}'}")
        return []

    # Setting it up

    @staticmethod
    def install_command() -> tuple[str, ...]:
        """The command that installs it on this computer, or nothing when there is none this app knows."""
        if MAC:
            strBrew = shutil.which("brew") or next(
                (strPath for strPath in ("/opt/homebrew/bin/brew", "/usr/local/bin/brew") if Path(strPath).is_file()), ""
            )
            return (strBrew, "install", "clamav") if strBrew else ()
        if LINUX:
            for strProgram, tupCommand in _PACKAGES:
                if shutil.which(strProgram):
                    return tupCommand
        return ()

    def install(self, objTask: Task) -> None:
        """Puts ClamAV on this computer: the portable one on Windows, and the system's own package elsewhere."""
        if WINDOWS:
            self._install_portable(objTask)
        else:
            tupCommand = self.install_command()
            if not tupCommand:
                raise ScannerError("This app does not know how to install it here. Get it from the ClamAV page.")
            if LINUX and os.geteuid():
                strHelper = shutil.which("pkexec")
                if strHelper is None:
                    raise ScannerError(f"Open a terminal and run: sudo {' '.join(tupCommand)}")
                tupCommand = (strHelper, *tupCommand)
            objTask.update("Installing ClamAV")
            intCode, strOutput = ask(tupCommand, objTask, dblLimit=1800)
            if intCode:
                strLast = next((strLine for strLine in reversed(strOutput.splitlines()) if strLine.strip()), "")
                raise ScannerError(f"It was not installed. {strLast[:200]}".strip())
        self.renew(objTask)

    def _install_portable(self, objTask: Task) -> None:
        """Downloads the portable one from its makers, checks it, and puts it in the app's folder for tools."""
        strKind = {"ARM64": "arm64", "AMD64": "x64"}.get(platform.machine().upper(), "win32")
        objTask.update("Looking for the newest ClamAV")
        varRelease = fetch_json(RELEASES)
        try:
            dicFile = next(dicAsset for dicAsset in varRelease["assets"] if dicAsset["name"].endswith(f".win.{strKind}.zip"))
            strUrl, strDigest, intSize = dicFile["browser_download_url"], str(dicFile["digest"]), int(dicFile["size"])
        except (KeyError, TypeError, ValueError, StopIteration) as excError:
            raise ScannerError("The newest ClamAV could not be found.") from excError
        if not strDigest.startswith("sha256:"):
            raise ScannerError("The newest ClamAV has no checksum yet. Try again later.")
        pthPackage = self.pthOwn.with_name("clamav.zip")
        objTask.update("Downloading ClamAV")
        strSha256 = strDigest.removeprefix("sha256:")
        download(strUrl, pthPackage, objTask, strSha256=strSha256, intSize=intSize, strName="ClamAV")
        pthNew = self.pthOwn.with_name("clamav.new")
        try:
            objTask.update("Unpacking ClamAV")
            remove_tree(pthNew)
            with zipfile.ZipFile(pthPackage) as filArchive:
                filArchive.extractall(pthNew)
            pthInside = next((pthItem.parent for pthItem in pthNew.rglob("clamscan.exe")), None)
            if pthInside is None:
                raise ScannerError("The package does not hold ClamAV.")
            remove_tree(self.pthOwn)
            pthInside.replace(self.pthOwn)
        except (OSError, zipfile.BadZipFile) as excError:
            raise ScannerError("ClamAV was downloaded but could not be unpacked.") from excError
        finally:
            remove_tree(pthNew)
            with contextlib.suppress(OSError):
                pthPackage.unlink()

    def remove(self) -> None:
        """Deletes the portable one and the list of viruses this app downloaded."""
        remove_tree(self.pthOwn)
        remove_tree(self.pthSigns)

    @property
    def renews_itself(self) -> bool:
        """Says if the system keeps the list of viruses fresh, so that this app has no work with it."""
        pthSigns = self.signs()
        return pthSigns is not None and pthSigns != self.pthSigns and not WINDOWS

    def renew(self, objTask: Task) -> None:
        """Gets the newest list of viruses, unless the system does that by itself."""
        pthFolder = self.folder()
        if pthFolder is None:
            raise ScannerError(self.problem())
        if self.renews_itself:
            return
        pthProgram = _file(pthFolder, "freshclam") or _file(pthFolder.parent / "bin", "freshclam")
        if pthProgram is None:
            raise ScannerError("The part of ClamAV that downloads the list of viruses is missing.")
        objTask.update("Downloading the list of viruses")
        self.pthSigns.mkdir(parents=True, exist_ok=True)
        # Its own settings file, so that nothing on the system has to be changed.
        pthConfig = self.pthSigns / "freshclam.conf"
        lstLines = ["DatabaseMirror database.clamav.net", f'DatabaseDirectory "{self.pthSigns}"']
        if not WINDOWS:
            lstLines.append(f"DatabaseOwner {getpass.getuser()}")
        write_atomic(pthConfig, ("\n".join(lstLines) + "\n").encode())
        intCode, strOutput = ask([str(pthProgram), f"--config-file={pthConfig}", "--stdout"], objTask, dblLimit=1800)
        if intCode or not _has_signs(self.pthSigns):
            lstWrong = [strLine for strLine in strOutput.splitlines() if strLine.startswith("ERROR")]
            strWrong = lstWrong[0].removeprefix("ERROR:").strip() if lstWrong else f"error {intCode}"
            raise ScannerError(f"The list of viruses could not be downloaded: {strWrong}")

    def signs_day(self) -> str:
        """The day of the list of viruses, in words."""
        dblFrom = self.signs_from()
        return f"{datetime.fromtimestamp(dblFrom):%B} {datetime.fromtimestamp(dblFrom).day}" if dblFrom else ""
