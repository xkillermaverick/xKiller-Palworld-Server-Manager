"""Where things live inside a Palworld Dedicated Server folder."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path

SERVER_APP = 2394010
WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
# Pocketpair makes the server for Windows and Linux only.
CAN_HOST = not MAC
SYSTEM = "Windows" if WINDOWS else "macOS" if MAC else "Linux"


@dataclass(frozen=True, slots=True)
class ServerLayout:
    root: Path
    windows: bool = WINDOWS

    @property
    def launcher(self) -> Path:
        return self.root / ("PalServer.exe" if self.windows else "PalServer.sh")

    @property
    def binaries(self) -> Path:
        return self.root / "Pal" / "Binaries" / ("Win64" if self.windows else "Linux")

    @property
    def console_binary(self) -> Path:
        name = "PalServer-Win64-Shipping-Cmd.exe" if self.windows else "PalServer-Linux-Shipping"
        return self.binaries / name

    @property
    def saved(self) -> Path:
        return self.root / "Pal" / "Saved"

    @property
    def config(self) -> Path:
        return self.saved / "Config" / ("WindowsServer" if self.windows else "LinuxServer")

    @property
    def world_settings(self) -> Path:
        return self.config / "PalWorldSettings.ini"

    @property
    def default_world_settings(self) -> Path:
        return self.root / "DefaultPalWorldSettings.ini"

    @property
    def user_settings(self) -> Path:
        return self.config / "GameUserSettings.ini"

    @property
    def worlds(self) -> Path:
        return self.saved / "SaveGames" / "0"

    @property
    def ban_list(self) -> Path:
        return self.saved / "SaveGames" / "banlist.txt"

    @property
    def paks(self) -> Path:
        return self.root / "Pal" / "Content" / "Paks"

    @property
    def mods(self) -> Path:
        return self.root / "Mods"

    @property
    def installed(self) -> bool:
        return self.launcher.is_file() and self.console_binary.is_file()

    def manifest(self) -> Path | None:
        """Steam's record of the installed build, for SteamCMD or Steam installs."""
        name = f"appmanifest_{SERVER_APP}.acf"
        for candidate in (self.root / "steamapps" / name, self.root.parent.parent / name):
            if candidate.is_file():
                return candidate
        return None

    def installed_build(self) -> str:
        manifest = self.manifest()
        if manifest is None:
            return ""
        try:
            text = manifest.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        match = re.search(r'"buildid"\s+"(\d+)"', text)
        return match[1] if match else ""


def _steam_roots() -> list[Path]:
    roots: list[Path] = []
    if WINDOWS:
        import winreg

        for hive, key, name in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
        ):
            try:
                with winreg.OpenKey(hive, key) as handle:
                    roots.append(Path(str(winreg.QueryValueEx(handle, name)[0])))
            except OSError:
                continue
        roots.append(Path(r"C:\Program Files (x86)\Steam"))
    else:
        roots += [Path.home() / ".steam" / "steam", Path.home() / ".local" / "share" / "Steam"]
    libraries: list[Path] = []
    for root in roots:
        libraries.append(root)
        try:
            text = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        libraries += [Path(match.replace("\\\\", "\\")) for match in re.findall(r'"path"\s+"([^"]+)"', text)]
    return libraries


def find_installed_servers() -> list[Path]:
    """Look in the usual places only. Searching whole drives would be slow and rude."""
    candidates = [library / "steamapps" / "common" / "PalServer" for library in _steam_roots()]
    if WINDOWS:
        candidates += [
            Path(r"C:\steamcmd\steamapps\common\PalServer"),
            Path(r"C:\PalServer"),
            Path(r"C:\palworld"),
        ]
    found: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        try:
            key = str(candidate.resolve()).lower()
            if key not in seen and ServerLayout(candidate).installed:
                seen.add(key)
                found.append(candidate)
        except OSError:
            continue
    return found
