"""Installs and updates the server with Valve's SteamCMD."""

from __future__ import annotations

import contextlib
import re
import shutil
import subprocess
import tarfile
import threading
import zipfile
from collections.abc import Callable
from pathlib import Path

from . import packages
from .download import download, with_proxy
from .files import open_zip
from .layout import CAN_HOST, LINUX, MAC, SERVER_APP, WINDOWS, ServerLayout
from .power import copy_file
from .programs import ProgramError
from .tasks import Cancelled, Task

WINDOWS_PACKAGE = "https://steamcdn-a.akamaihd.net/client/installer/steamcmd.zip"
LINUX_PACKAGE = "https://steamcdn-a.akamaihd.net/client/installer/steamcmd_linux.tar.gz"
MAC_PACKAGE = "https://steamcdn-a.akamaihd.net/client/installer/steamcmd_osx.tar.gz"
PACKAGE = WINDOWS_PACKAGE if WINDOWS else MAC_PACKAGE if MAC else LINUX_PACKAGE
MINIMUM_FREE = 8 * 1024**3

_PROGRESS = re.compile(r"Update state \(0x[0-9a-fA-F]+\) ([^,]+), progress: ([\d.]+)")
_WORDS = {
    "downloading": "Downloading the server",
    "verifying install": "Checking files",
    "verifying update": "Checking files",
    "preallocating": "Preparing disk space",
    "committing": "Finishing up",
    "reconfiguring": "Getting ready",
    "staging": "Moving files into place",
}

Line = Callable[[str], None]
# What SteamCMD says when nobody has signed in with an account on this computer.
_UNKNOWN_HERE = re.compile(
    r"cached credentials|password:|Invalid Password|Login Failure|FAILED \(|Two-factor", re.IGNORECASE
)

# What starts 32-bit programs on Linux. SteamCMD is one, on every computer that is not ARM.
_LOADER = Path("/lib/ld-linux.so.2")
_NOT_STARTED = 127
NEEDS_PARTS = "SteamCMD needs 32-bit support, which this Linux does not have yet."
NO_PARTS = 'SteamCMD needs 32-bit support, which this Linux no longer has. Choose "In a container" under Server setup.'
NO_SOURCE = "Turn on [multilib] in /etc/pacman.conf, then try again."


class SteamError(RuntimeError):
    """SteamCMD did not work, in words the user can read."""

    pass


class MissingParts(SteamError):
    """SteamCMD is there, but this Linux cannot start 32-bit programs."""

    pass


def runs_here() -> bool:
    """Says if this computer can start SteamCMD. Many Linux systems need another package first."""
    return not LINUX or _LOADER.exists()


def add_parts(objTask: Task) -> None:
    """Lets the system install what SteamCMD needs, after it asked for the password."""
    # Red Hat 10 and its relatives have no 32-bit packages at all any more.
    mchRedHat = re.fullmatch(r"platform:el(\d+)", packages.release().get("PLATFORM_ID", ""))
    if mchRedHat and int(mchRedHat[1]) >= 10:
        raise SteamError(NO_PARTS)
    if not packages.has_multilib():
        raise SteamError(f"{NEEDS_PARTS} {NO_SOURCE}")
    try:
        packages.STEAM_PARTS.install(objTask)
    except ProgramError as excError:
        raise SteamError(f"{NEEDS_PARTS} {excError}") from excError


def executable(pthFolder: Path) -> Path:
    """The program file of SteamCMD."""
    return pthFolder / ("steamcmd.exe" if WINDOWS else "steamcmd.sh")


class SteamCmd:
    """Valve's own download tool, which installs and updates the server."""

    def __init__(self, pthFolder: Path) -> None:
        """Uses the SteamCMD in this folder."""
        self.pthFolder = pthFolder

    @property
    def installed(self) -> bool:
        """Says if SteamCMD is there."""
        return executable(self.pthFolder).is_file()

    def ensure(self, objTask: Task) -> None:
        """Downloads SteamCMD from Valve if it is not there yet."""
        if self.installed:
            return
        objTask.update("Downloading SteamCMD from Valve")
        self.pthFolder.mkdir(parents=True, exist_ok=True)
        pthPackage = self.pthFolder / PACKAGE.rpartition("/")[2]
        download(PACKAGE, pthPackage, objTask, intLimit=64 * 1024**2, strName="SteamCMD")
        try:
            if WINDOWS:
                with open_zip(pthPackage) as filArchive:
                    filArchive.extractall(self.pthFolder)  # noqa: S202
            else:
                with tarfile.open(pthPackage) as filArchive:
                    filArchive.extractall(self.pthFolder, filter="data")
        except (OSError, zipfile.BadZipFile, tarfile.TarError) as excError:
            raise SteamError("SteamCMD downloaded but could not be unpacked.") from excError
        finally:
            with contextlib.suppress(OSError):
                pthPackage.unlink()
        if not self.installed:
            raise SteamError("SteamCMD could not be set up.")

    def _command(self, lstArguments: list[str]) -> list[str]:
        """The full command that starts SteamCMD."""
        return [str(executable(self.pthFolder)), *lstArguments]

    def _end(self, prcSteam: subprocess.Popen[bytes]) -> None:
        """Ends SteamCMD and everything it started."""
        _end_tree(prcSteam)

    def _run(
        self,
        lstArguments: list[str],
        objTask: Task,
        fncLine: Line,
        dblIdleTimeout: float = 900,
        *,
        lstCommand: list[str] | None = None,
        fncMoved: Callable[[], bool] | None = None,
    ) -> tuple[int, list[str]]:
        """Runs SteamCMD, or another command, and passes on what it says. Ends it when it has been silent too long.

        fncMoved is asked every few seconds if something happened that SteamCMD does not mention.
        """
        lstCommand = lstCommand or self._command(lstArguments)
        intFlags = subprocess.CREATE_NO_WINDOW if WINDOWS else 0
        try:
            prcSteam = subprocess.Popen(
                lstCommand,
                cwd=self.pthFolder if self.pthFolder.is_dir() else None,
                env=with_proxy(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                creationflags=intFlags,
                start_new_session=not WINDOWS,
            )
        except OSError as excError:
            raise SteamError(f"SteamCMD could not be started: {excError.strerror or excError}") from excError
        lstLines: list[str] = []
        objActivity = threading.Event()

        def read() -> None:
            """Reads what SteamCMD says until it ends."""
            assert prcSteam.stdout is not None
            for varRaw in prcSteam.stdout:
                objActivity.set()
                strText = re.sub(r"\x1b\[[0-9;]*m", "", varRaw.decode("utf-8", errors="replace")).strip()
                if strText:
                    lstLines.append(strText)
                    fncLine(strText)

        thrReader = threading.Thread(target=read, name="steamcmd-output", daemon=True)
        thrReader.start()
        dblIdle = 0.0
        try:
            while thrReader.is_alive():
                thrReader.join(0.25)
                objTask.check()
                if objActivity.is_set():
                    objActivity.clear()
                    dblIdle = 0.0
                else:
                    dblIdle += 0.25
                    if fncMoved is not None and dblIdle % 3 == 0 and fncMoved():
                        dblIdle = 0.0
                if dblIdle > dblIdleTimeout:
                    raise SteamError("SteamCMD stopped responding, so it was closed. Try again.")
            intCode = prcSteam.wait(timeout=30)
            if LINUX and intCode == _NOT_STARTED:
                raise MissingParts(NEEDS_PARTS)
            return intCode, lstLines
        except (Cancelled, SteamError, subprocess.TimeoutExpired):
            self._end(prcSteam)
            raise
        finally:
            if prcSteam.stdout is not None and not thrReader.is_alive():
                prcSteam.stdout.close()

    def install(self, objLayout: ServerLayout, objTask: Task, fncLine: Line, *, blnValidate: bool = True) -> None:
        """Install or update. Existing worlds and settings are left alone by SteamCMD.

        The layout says if the server for Windows or the one for Linux is wanted. Wine and containers can need the one
        that is not made for this computer.
        """
        self.ensure(objTask)
        check_space(objLayout)
        blnShare = LINUX and not objLayout.blnWindows
        lstFirst = [] if objLayout.blnWindows == WINDOWS and CAN_HOST else other_system(objLayout.blnWindows)
        lstLast = ["validate"] if blnValidate else []
        self._install(SERVER_APP, objLayout.pthRoot, lambda: objLayout.installed, objTask, fncLine, lstFirst, lstLast)
        if blnShare:
            self._share_steam_library()

    def install_game(
        self,
        intApp: int,
        pthRoot: Path,
        fncThere: Callable[[], bool],
        objTask: Task,
        fncLine: Line,
        strAccount: str = "",
        tupItems: tuple[int, list[str]] = (0, []),
        *,
        blnWindows: bool = False,
        strBranch: str = "",
    ) -> None:
        """Installs or updates the server of another game, with items of its Workshop. ``fncThere`` says if it is there.

        ``blnWindows`` asks for the files for Windows on every system: maps and sounds are the same for all.

        Steam gives some of them only to an account that owns the game. Somebody has signed in with it here before.
        ``strBranch`` is another version than the usual one, such as public-test, with its password behind a space.
        """
        lstBranch = branch_words(strBranch, installed(pthRoot, intApp)[1])
        self.ensure(objTask)
        pthRoot.mkdir(parents=True, exist_ok=True)
        intShop, lstItems = tupItems
        lstLast = [strWord for strItem in lstItems for strWord in ("+workshop_download_item", str(intShop), strItem)]
        strName = tidy_account(strAccount) if strAccount else "anonymous"
        lstFirst = other_system(True) if blnWindows and not WINDOWS else []
        self._install(intApp, pthRoot, fncThere, objTask, fncLine, lstFirst, [*lstBranch, *lstLast], strName)
        if LINUX:
            self._share_steam_library()

    def _install(
        self,
        intApp: int,
        pthServer: Path,
        fncThere: Callable[[], bool],
        objTask: Task,
        fncLine: Line,
        lstFirst: list[str],
        lstLast: list[str],
        strName: str = "anonymous",
    ) -> None:
        """Lets SteamCMD bring one app into a folder, and tries again when it stumbles."""
        lstArguments = list(lstFirst)
        # SteamCMD reads a short path from its own folder, so it always gets the whole one.
        lstArguments += [
            "+force_install_dir",
            str(pthServer.absolute()),
            "+login",
            strName,
            "+app_update",
            str(intApp),
            *lstLast,
            "+quit",
        ]

        def follow(strText: str) -> None:
            """Turns SteamCMD's progress lines into a percentage."""
            if mchFound := _PROGRESS.search(strText):
                strWords = mchFound[1].strip()
                if strWords.lower() == "unknown":
                    return  # Steam says this for a moment between two steps.
                strStage = _WORDS.get(strWords.lower(), strWords.capitalize())
                objTask.update(strStage, min(float(mchFound[2]), 100.0))
            else:
                fncLine(strText)

        objTask.update("Starting SteamCMD")
        # A new SteamCMD updates itself first and can fail once while doing so.
        strProblem = ""
        for _ in range(3):
            try:
                intCode, lstLines = self._run(lstArguments, objTask, follow)
            except MissingParts:
                add_parts(objTask)
                intCode, lstLines = self._run(lstArguments, objTask, follow)
            blnFinished = any("Success! App" in strItem for strItem in lstLines)
            if blnFinished and fncThere():
                return
            strAll = "\n".join(lstLines)
            if "No subscription" in strAll and intApp != SERVER_APP:
                raise SteamError("Steam gives this server only to people who own the game.")
            if strName != "anonymous" and _UNKNOWN_HERE.search(strAll):
                raise SteamError("Steam does not know this computer yet. Sign in first, then try again.")
            strProblem = next(
                (strItem for strItem in reversed(lstLines) if "error" in strItem.lower()),
                f"files of the server are missing in {pthServer}" if blnFinished else f"exit code {intCode}",
            )
            objTask.update("Trying again")
            objTask.sleep(3)
        if "needs to be online" in strProblem:
            # Docker 29.4.2 forbids 32-bit programs every connection. 29.4.3 took that back.
            raise SteamError("SteamCMD cannot reach the internet. If the app runs in Docker 29.4.2, update Docker.")
        raise SteamError(f"SteamCMD did not finish the install: {strProblem}")

    def sign_in_command(self, strAccount: str) -> list[str]:
        """What opens SteamCMD so that somebody can sign in there. Steam then remembers this computer."""
        return self._command(["+login", tidy_account(strAccount), "+quit"])

    def fetch_older(self, strAccount: str, intDepot: int, strManifest: str, objTask: Task, fncLine: Line) -> Path:
        """Downloads an older server with an account that signed in before, and says where it is."""
        if not strManifest.isdecimal():
            raise SteamError("The number of a version has digits only.")
        self.ensure(objTask)
        lstArguments = ["+login", tidy_account(strAccount), "+download_depot", str(SERVER_APP), str(intDepot)]
        intTotal = intHere = 0

        def follow(strText: str) -> None:
            """Learns how large the download is."""
            nonlocal intTotal
            if mchSize := re.search(r"Downloading depot \d+ \((?:\d+ files, )?([\d.]+) MB", strText):
                intTotal = int(float(mchSize[1]) * 1024**2)
                objTask.update("Downloading the older version", 0.0)
            fncLine(strText)

        def moved() -> bool:
            """SteamCMD says nothing while it downloads, so the files are measured."""
            nonlocal intHere
            intNow = 0
            for pthPart in self.pthFolder.rglob(f"depot_{intDepot}*"):
                intNow += sum(pthOne.stat().st_size for pthOne in pthPart.rglob("*") if pthOne.is_file())
            if intTotal:
                objTask.update("Downloading the older version", min(intNow * 100 / intTotal, 100.0))
            blnGrown, intHere = intNow != intHere, intNow
            return blnGrown

        objTask.update("Signing in to Steam")
        _, lstLines = self._run([*lstArguments, strManifest, "+quit"], objTask, follow, fncMoved=moved)
        strAll = "\n".join(lstLines)
        if mchDone := re.search(r'Depot download complete\s*:\s*"([^"]+)"', strAll):
            return Path(mchDone[1])
        if "missing license" in strAll or "No subscription" in strAll:
            raise SteamError("This Steam account does not own Palworld, so Steam does not give it older servers.")
        if _UNKNOWN_HERE.search(strAll):
            raise SteamError("Steam does not know this computer yet. Sign in first, then try again.")
        strProblem = next((strLine for strLine in reversed(lstLines) if "fail" in strLine.lower()), "it said nothing useful")
        raise SteamError(f"Steam did not send that version: {strProblem}")

    def _share_steam_library(self) -> None:
        """On Linux the server looks for Steam's library in the home folder, and does not bring its own."""
        pthSource, pthTarget = (
            self.pthFolder / "linux64" / "steamclient.so",
            Path.home() / ".steam" / "sdk64" / "steamclient.so",
        )
        if pthSource.is_file() and not pthTarget.exists():
            with contextlib.suppress(OSError):
                pthTarget.parent.mkdir(parents=True, exist_ok=True)
                copy_file(pthSource, pthTarget)

    def _told(self, objTask: Task, intApp: int) -> str:
        """What Steam tells everybody about one app, or nothing."""
        self.ensure(objTask)
        lstArguments = ["+login", "anonymous", "+app_info_update", "1", "+app_info_print", str(intApp), "+quit"]
        for _ in range(2):
            _, lstLines = self._run(lstArguments, objTask, lambda _strText: None, dblIdleTimeout=120)
            if public_build(strAll := "\n".join(lstLines)):
                return strAll
        return ""

    def latest_build(self, objTask: Task, intApp: int = SERVER_APP, strBranch: str = "") -> str:
        """Ask Steam for the newest build number, of the usual version or of another one."""
        return public_build(self._told(objTask, intApp), strBranch.partition(" ")[0] or "public")

    def versions(self, objTask: Task, intApp: int) -> list[str]:
        """Every version of an app that Steam names beside the usual one, such as public-test or v2.6."""
        strBranches = self._told(objTask, intApp).partition('"branches"')[2]
        lstNames = re.findall(r'"([^"\n]+)"\s*\{\s*"buildid"', strBranches)
        return [strName for strName in lstNames if strName != "public"]


def tidy_account(strAccount: str) -> str:
    """The name of a Steam account, or an error in words. It becomes part of a command, so nothing else passes."""
    strAccount = strAccount.strip()
    if not re.fullmatch(r"[A-Za-z0-9_]{2,64}", strAccount) or strAccount.lower() == "anonymous":
        raise SteamError("Write the name you sign in to Steam with. It has letters, digits and underscores only.")
    return strAccount


def check_space(objLayout: ServerLayout, *, blnMore: bool = False) -> None:
    """Makes the server's folder, and stops when a new server, or one more of them, would not fit on the disk."""
    pthServer = objLayout.pthRoot
    pthServer.mkdir(parents=True, exist_ok=True)
    if (blnMore or not objLayout.installed) and shutil.disk_usage(pthServer).free < MINIMUM_FREE:
        raise SteamError(f"The server needs about 8 GB of free space, and {pthServer.anchor or pthServer} has less.")


def other_system(blnWindows: bool) -> list[str]:
    """Tells SteamCMD to fetch the files for one system, whatever it runs on itself."""
    return ["+@sSteamCmdForcePlatformType", "windows" if blnWindows else "linux"]


def public_build(strText: str, strBranch: str = "public") -> str:
    """Finds the newest build number in SteamCMD's answer."""
    strBranches = strText.partition('"branches"')[2]
    mchFound = re.search(rf'"{re.escape(strBranch)}"\s*\{{[^{{}}]*?"buildid"\s+"(\d+)"', strBranches)
    return mchFound[1] if mchFound else ""


def installed(pthRoot: Path, intApp: int) -> tuple[str, str]:
    """The build number in a folder that SteamCMD filled, and which version that is when it is not the usual one."""
    try:
        strText = (pthRoot / "steamapps" / f"appmanifest_{intApp}.acf").read_text("utf-8", "replace")
    except OSError:
        return "", ""
    mchBuild, mchBranch = re.search(r'"buildid"\s+"(\d+)"', strText), re.search(r'"BetaKey"\s+"([^"]*)"', strText)
    return mchBuild[1] if mchBuild else "", mchBranch[1] if mchBranch else ""


def branch_words(strBranch: str, strBefore: str) -> list[str]:
    """The words for another version at Steam. Whoever goes back to the usual one has to say so."""
    strName, _, strKey = strBranch.strip().partition(" ")
    if not strName and strBefore in ("", "public"):
        return []
    if not all(re.fullmatch(r"[\w.][\w.!@#$%&*-]{0,63}|", strOne) for strOne in (strName, strKey.strip())):
        raise SteamError("Write the version as Steam calls it, such as public-test, and its password behind a space.")
    return ["-beta", strName or "public", *(["-betapassword", strKey.strip()] if strKey.strip() else [])]


def _end_tree(prcSteam: subprocess.Popen[bytes]) -> None:
    """Ends a program and everything it started."""
    import psutil

    with contextlib.suppress(psutil.Error):
        prcParent = psutil.Process(prcSteam.pid)
        for prcChild in prcParent.children(recursive=True):
            with contextlib.suppress(psutil.Error):
                prcChild.kill()
    with contextlib.suppress(OSError):
        prcSteam.kill()
    with contextlib.suppress(subprocess.TimeoutExpired):
        prcSteam.wait(timeout=10)
