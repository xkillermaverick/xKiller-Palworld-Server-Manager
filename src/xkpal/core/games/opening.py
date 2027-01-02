"""Opens what the makers of servers pack them in: archives, disc images and installers. None of them is started.

Python opens .zip and .tar itself. For everything else the app gets 7-Zip from its maker, once for all servers, and only
the files whose checksums stand here.
"""

from __future__ import annotations

import contextlib
import mmap
import platform
import re
import shutil
import struct
import subprocess
import tarfile
import threading
import zipfile
from pathlib import Path

from .. import files
from ..download import DownloadError, download
from ..layout import WINDOWS
from ..tasks import Task
from .catalog import SYSTEM

_MAKER = "https://www.7-zip.org/a/"
# Version 26.00. Windows for ARM runs the one for Intel.
_FILES = {
    "win": ("7z2600-x64.exe", "6fe18d5b3080e39678cabfa6cef12cfb25086377389b803a36a3c43236a8a82c"),
    "mac": ("7z2600-mac.tar.xz", "8a2ea734b52b2cb7d568f5f13e0a137bea3004b221bdbee53197728a9051c849"),
    "lin": ("7z2600-linux-x64.tar.xz", "c74dc4a48492cde43f5fec10d53fb2a66f520e4a62a69d630c44cb22c477edc6"),
    "arm": ("7z2600-linux-arm64.tar.xz", "aa8f3d0a19af9674d3af0ec788b4e261501071e626cd75ad149f1c2c176cc87d"),
}
# Its installer for Windows is a .7z itself. This small one from 2010 opens it, and comes as a .zip.
_SMALL = ("7za920.zip", "2a3afe19c180f8373fa02ff00254d5394fec0349f5804e0ad2f6067854ff28ac")
_BROKEN = "The archive could not be opened. Try again."
# Two servers may need 7-Zip at the same moment.
_LOCK = threading.Lock()
_NUMBERED = re.compile(r"(?P<name>.+\.\w+)_\d+")


def _plain(pthPacked: Path, pthTo: Path) -> bool:
    """Opens what Python knows. Says no to everything else."""
    with pthPacked.open("rb") as filPacked:
        blnZip = filPacked.read(2) == b"PK"
    if blnZip:
        with files.open_zip(pthPacked) as filZip:
            filZip.extractall(pthTo)  # noqa: S202 - Python keeps every name inside of the folder.
        return True
    with contextlib.suppress(tarfile.ReadError), tarfile.open(pthPacked) as filTar:
        # A disc image begins with nothing, which Python takes for an empty archive.
        if filTar.next() is not None:
            filTar.extractall(pthTo, filter=_inside)  # noqa: S202 - It asks Python's own filter.
            return True
    return False


def _inside(objMember: tarfile.TarInfo, strTo: str) -> tarfile.TarInfo | None:
    """Python's own filter, but a link that leads out of the folder is left out instead of ending everything."""
    try:
        return tarfile.data_filter(objMember, strTo)
    except (tarfile.AbsoluteLinkError, tarfile.LinkOutsideDestinationError):
        return None


def unpack(pthPacked: Path, pthTo: Path) -> None:
    """Opens a .zip or .tar into an empty folder."""
    if not _plain(pthPacked, pthTo):
        raise DownloadError(_BROKEN)


class Opener:
    """Opens archives for one server."""

    def __init__(self, pthTools: Path, objTask: Task) -> None:
        """Keeps where 7-Zip lives, or will."""
        self._pthTools, self._objTask = pthTools, objTask

    def unpack(self, pthPacked: Path, pthTo: Path) -> None:
        """Opens an archive into an empty folder. Nothing in it gets outside of that folder."""
        if shutil.disk_usage(pthTo).free < 2 * pthPacked.stat().st_size:
            raise DownloadError("The disk is nearly full. Make some room first.")
        if _plain(pthPacked, pthTo):
            return
        with pthPacked.open("rb") as filPacked:
            bytHead = filPacked.read(4096)
        if bytHead[:2] == b"#!":
            self._script(pthPacked, pthTo)
        elif bytHead[:4] == b"\x7fELF":
            self._app_image(pthPacked, pthTo, bytHead)
        elif b".wixburn" in bytHead:
            self._bundle(pthPacked, pthTo)
        else:
            self._run("x", str(pthPacked), pthTo=pthTo)
        for pthOne in list(pthTo.rglob("*")):
            if pthOne.is_symlink() and not pthOne.resolve().is_relative_to(pthTo.resolve()):
                pthOne.unlink()
        for pthOne in list(pthTo.glob("$*")):
            # What an installer only needs while it runs.
            shutil.rmtree(pthOne, ignore_errors=True)

    def _app_image(self, pthPacked: Path, pthTo: Path, bytHead: bytes) -> None:
        """A program of Linux in one file: a small program first, and its files as one image right behind it."""
        intTable = struct.unpack_from("<Q", bytHead, 40)[0]
        intSize, intCount = struct.unpack_from("<HH", bytHead, 58)
        pthImage = pthTo.with_name(f"{pthTo.name}.image")
        try:
            with pthPacked.open("rb") as filPacked, pthImage.open("wb") as filImage:
                filPacked.seek(intTable + intSize * intCount)
                shutil.copyfileobj(filPacked, filImage, 1024**2)
            self._run("x", str(pthImage), pthTo=pthTo)
        finally:
            pthImage.unlink(missing_ok=True)

    @staticmethod
    def _script(pthPacked: Path, pthTo: Path) -> None:
        """An installer of Linux: a script first, and a packed .tar right behind it. The script is not run."""
        with pthPacked.open("rb") as filPacked, mmap.mmap(filPacked.fileno(), 0, access=mmap.ACCESS_READ) as bytAll:
            intAt = bytAll.find(b"\x1f\x8b\x08")
            if intAt < 0:
                raise DownloadError(_BROKEN)
            filPacked.seek(intAt)
            with tarfile.open(fileobj=filPacked, mode="r|gz") as filTar:
                filTar.extractall(pthTo, filter=_inside)  # noqa: S202 - It asks Python's own filter.

    def _bundle(self, pthPacked: Path, pthTo: Path) -> None:
        """An installer with installers in it, as WiX makes them. Only the files in the inner ones come out."""
        pthOuter, pthInner = pthTo / "$1", pthTo / "$2"
        self._run("x", "-t#", str(pthPacked), "*.cab", pthTo=pthOuter)
        for pthCab in sorted(pthOuter.glob("*.cab")):
            self._run("x", str(pthCab), pthTo=pthInner)
        for pthOne in sorted(pthInner.iterdir()):
            with pthOne.open("rb") as filOne:
                blnSetup = filOne.read(4) == b"\xd0\xcf\x11\xe0"
            if blnSetup:
                self._run("x", str(pthOne), pthTo=pthTo)
        for pthOne in list(pthTo.iterdir()):
            if mchName := _NUMBERED.fullmatch(pthOne.name):
                files.replace_with_retry(pthOne, pthTo / mchName["name"])

    def _run(self, strDo: str, *tupWords: str, pthTo: Path) -> None:
        """One job for 7-Zip."""
        with _LOCK:
            strTool = self._tool()
        lstWords = [strTool, strDo, "-y", f"-o{pthTo}", *tupWords]
        # An installer that says more about itself than 7-Zip knows is a warning (1). Its files came out.
        if _call(lstWords) > 1:
            raise DownloadError(_BROKEN)

    def _tool(self) -> str:
        """Where 7-Zip is. It comes from its maker when it is not there yet."""
        pthTool = self._pthTools / ("7z.exe" if WINDOWS else "7zz")
        if pthTool.is_file():
            return str(pthTool)
        blnArm = SYSTEM == "lin" and platform.machine().lower() in ("arm64", "aarch64")
        try:
            self._pthTools.mkdir(parents=True, exist_ok=True)
            pthCame = self._load(*_FILES["arm" if blnArm else SYSTEM])
            if WINDOWS:
                with zipfile.ZipFile(self._load(*_SMALL)) as filZip:
                    strSmall = filZip.extract("7za.exe", self._pthTools)
                _call([strSmall, "x", "-y", f"-o{self._pthTools}", str(pthCame), "7z.exe", "7z.dll"])
            else:
                with tarfile.open(pthCame) as filTar:
                    filTar.extract("7zz", self._pthTools, filter="data")
        except (DownloadError, OSError, tarfile.TarError, zipfile.BadZipFile) as excError:
            if strThere := shutil.which("7zz") or shutil.which("7z"):
                return strThere
            raise DownloadError(f"7-Zip could not be fetched: {excError}") from excError
        finally:
            for strName in (_SMALL[0], "7za.exe", *(strOne for strOne, _ in _FILES.values())):
                (self._pthTools / strName).unlink(missing_ok=True)
        if not pthTool.is_file():
            raise DownloadError(_BROKEN)
        return str(pthTool)

    def _load(self, strName: str, strSum: str) -> Path:
        """Downloads one file of 7-Zip."""
        pthFile = self._pthTools / strName
        return download(_MAKER + strName, pthFile, self._objTask, strSha256=strSum, intLimit=16 * 1024**2, strName="7-Zip")


def _call(lstWords: list[str]) -> int:
    """Runs 7-Zip without a window, and gives back how it ended."""
    intFlags = subprocess.CREATE_NO_WINDOW if WINDOWS else 0
    return subprocess.run(lstWords, capture_output=True, timeout=3600, check=False, creationflags=intFlags).returncode
