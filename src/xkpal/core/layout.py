"""Where things live inside a Palworld Dedicated Server folder."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

SERVER_APP = 2394010
WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
LINUX = not WINDOWS and not MAC
# Pocketpair makes the server for Windows and Linux only.
CAN_HOST = not MAC
SYSTEM = "Windows" if WINDOWS else "macOS" if MAC else "Linux"


def of_windows(strName: str) -> str:
    """The full path of a program that comes with Windows, so another one of the same name is never started instead."""
    if sys.platform != "win32":
        return strName
    import ctypes

    objFolder = ctypes.create_unicode_buffer(260)
    ctypes.windll.kernel32.GetSystemDirectoryW(objFolder, len(objFolder))
    return f"{objFolder.value}\\{strName}"


# A copy of the server that a test run makes, inside the server's own folder.
COPY_FOLDER = "test-run"


@dataclass(frozen=True, slots=True)
class ServerLayout:
    """Knows where everything is inside a server folder."""

    pthRoot: Path
    blnWindows: bool = WINDOWS

    @property
    def launcher(self) -> Path:
        """The program the server is started with."""
        return self.pthRoot / ("PalServer.exe" if self.blnWindows else "PalServer.sh")

    @property
    def binaries(self) -> Path:
        """The folder with the server's programs."""
        return self.pthRoot / "Pal" / "Binaries" / ("Win64" if self.blnWindows else "Linux")

    @property
    def console_binary(self) -> Path:
        """The server program itself, without the starter around it."""
        strName = "PalServer-Win64-Shipping-Cmd.exe" if self.blnWindows else "PalServer-Linux-Shipping"
        return self.binaries / strName

    @property
    def saved(self) -> Path:
        """The folder with everything the server writes."""
        return self.pthRoot / "Pal" / "Saved"

    @property
    def config(self) -> Path:
        """The folder with the settings files."""
        return self.saved / "Config" / ("WindowsServer" if self.blnWindows else "LinuxServer")

    @property
    def world_settings(self) -> Path:
        """The file with the world settings."""
        return self.config / "PalWorldSettings.ini"

    @property
    def default_world_settings(self) -> Path:
        """The example file that comes with the server."""
        return self.pthRoot / "DefaultPalWorldSettings.ini"

    @property
    def user_settings(self) -> Path:
        """The file that says which world is loaded."""
        return self.config / "GameUserSettings.ini"

    @property
    def worlds(self) -> Path:
        """The folder with all worlds."""
        return self.saved / "SaveGames" / "0"

    @property
    def ban_list(self) -> Path:
        """The server's list of banned players."""
        return self.saved / "SaveGames" / "banlist.txt"

    @property
    def paks(self) -> Path:
        """The folder for content mods."""
        return self.pthRoot / "Pal" / "Content" / "Paks"

    @property
    def mods(self) -> Path:
        """The folder for mods from the Steam Workshop."""
        return self.pthRoot / "Mods"

    @property
    def installed(self) -> bool:
        """Says if a complete server is in the folder."""
        return self.launcher.is_file() and self.console_binary.is_file()

    def manifest(self) -> Path | None:
        """Steam's record of the installed build, for SteamCMD or Steam installs."""
        strName = f"appmanifest_{SERVER_APP}.acf"
        for pthCandidate in (self.pthRoot / "steamapps" / strName, self.pthRoot.parent.parent / strName):
            if pthCandidate.is_file():
                return pthCandidate
        return None

    def installed_build(self) -> str:
        """The build number of the installed server, or nothing."""
        pthManifest = self.manifest()
        if pthManifest is None:
            return ""
        try:
            strText = pthManifest.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        mchFound = re.search(r'"buildid"\s+"(\d+)"', strText)
        return mchFound[1] if mchFound else ""


def carry_settings(objFrom: ServerLayout, objTo: ServerLayout) -> list[str]:
    """Copies the settings files between the server for Windows and the one for Linux, which keep them in two folders.

    A file that was there before is kept beside the new one, with ``.before`` behind its name.
    """
    lstDone = []
    for pthFrom in sorted(objFrom.config.glob("*.ini")):
        pthTo = objTo.config / pthFrom.name
        bytWords = pthFrom.read_bytes()
        if pthTo.is_file():
            if pthTo.read_bytes() == bytWords:
                continue
            pthTo.replace(pthTo.with_name(f"{pthTo.name}.before"))
        pthTo.parent.mkdir(parents=True, exist_ok=True)
        pthTo.write_bytes(bytWords)
        lstDone.append(pthFrom.name)
    return lstDone


def steam_libraries() -> list[Path]:
    """The folders where Steam may be installed."""
    lstRoots: list[Path] = []
    if WINDOWS:
        import winreg

        for intHive, strKey, strName in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        ):
            try:
                with winreg.OpenKey(intHive, strKey) as objHandle:
                    lstRoots.append(Path(str(winreg.QueryValueEx(objHandle, strName)[0])))
            except OSError:
                continue
        lstRoots.append(Path(r"C:\Program Files (x86)\Steam"))
    else:
        # From the system's own package, from Flatpak (as on many handhelds), and from Snap.
        lstRoots += [
            Path.home() / ".steam" / "steam",
            Path.home() / ".local" / "share" / "Steam",
            Path.home() / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
            Path.home() / "snap" / "steam" / "common" / ".local" / "share" / "Steam",
        ]
    lstLibraries: list[Path] = []
    for pthRoot in lstRoots:
        lstLibraries.append(pthRoot)
        try:
            strText = (pthRoot / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lstLibraries += [Path(mchFound.replace("\\\\", "\\")) for mchFound in re.findall(r'"path"\s+"([^"]+)"', strText)]
    return lstLibraries


def find_installed_servers() -> list[Path]:
    """Look in the usual places only. Searching whole drives would be slow and rude."""
    lstCandidates = [pthLibrary / "steamapps" / "common" / "PalServer" for pthLibrary in steam_libraries()]
    if WINDOWS:
        lstCandidates += [
            Path(r"C:\steamcmd\steamapps\common\PalServer"),
            Path(r"C:\PalServer"),
            Path(r"C:\palworld"),
        ]
    lstFound: list[Path] = []
    setSeen: set[str] = set()
    for pthCandidate in lstCandidates:
        try:
            strKey = str(pthCandidate.resolve()).lower()
            if strKey not in setSeen and ServerLayout(pthCandidate).installed:
                setSeen.add(strKey)
                lstFound.append(pthCandidate)
        except OSError:
            continue
    return lstFound
