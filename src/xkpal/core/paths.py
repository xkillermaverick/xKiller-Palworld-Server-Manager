"""Where the app keeps its own files."""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

FOLDER_NAME = "xKiller Palworld Server Manager"
PORTABLE_MARKER = "portable.txt"


def is_frozen() -> bool:
    """Says if the app runs as a finished program instead of from its source."""
    return bool(getattr(sys, "frozen", False))


def program_folder() -> Path:
    """Folder that holds the exe, or the package when run from source."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def asset(*strParts: str) -> Path:
    """The path of a file that comes with the app."""
    return Path(__file__).resolve().parent.parent.joinpath("assets", *strParts)


def default_data_folder() -> Path:
    """The folder for the app's own files: chosen, beside the program, or the usual place."""
    strOverride = os.environ.get("XKPAL_DATA")
    if strOverride:
        return Path(strOverride).expanduser().absolute()
    if is_frozen() and (program_folder() / PORTABLE_MARKER).is_file():
        return program_folder() / "data"
    if sys.platform == "win32":
        strBase = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        strBase = str(Path.home() / "Library" / "Application Support")
    else:
        strBase = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(strBase) / FOLDER_NAME


def clean_profile(strName: str) -> str:
    """A safe folder name for an extra server, or nothing when it is unusable."""
    return re.sub(r"[^\w\- ]", "", strName).strip()[:40]


def profiles() -> list[str]:
    """The names of the extra servers that have their own settings."""
    try:
        return sorted(pthItem.name for pthItem in (default_data_folder() / "servers").iterdir() if pthItem.is_dir())
    except OSError:
        return []


@dataclass(frozen=True, slots=True)
class AppPaths:
    """Knows where the app keeps its files for one server."""

    pthRoot: Path
    strProfile: str = ""

    @classmethod
    def default(cls, strProfile: str = "") -> AppPaths:
        """Each extra server gets its own folder, so two windows never share settings."""
        pthRoot = default_data_folder()
        return cls(pthRoot / "servers" / strProfile, strProfile) if strProfile else cls(pthRoot)

    def ensure(self) -> AppPaths:
        """Makes the folders that are always needed."""
        # Only for this user: it holds keys, players and backups.
        self.pthRoot.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.logs.mkdir(exist_ok=True)
        return self

    @property
    def settings(self) -> Path:
        """The user's settings."""
        return self.pthRoot / "settings.json"

    @property
    def secrets(self) -> Path:
        """The passwords, encrypted."""
        return self.pthRoot / "secrets.json"

    @property
    def history(self) -> Path:
        """The events of the last days."""
        return self.pthRoot / "history.jsonl"

    @property
    def players(self) -> Path:
        """The players who were here."""
        return self.pthRoot / "players.json"

    @property
    def state(self) -> Path:
        """Small things to remember between two starts."""
        return self.pthRoot / "state.json"

    @property
    def logs(self) -> Path:
        """The folder with the logs."""
        return self.pthRoot / "logs"

    @property
    def presets(self) -> Path:
        """The folder with the user's own presets."""
        return self.pthRoot / "presets"

    @property
    def tools(self) -> Path:
        """The folder with extra tools."""
        return self.pthRoot / "tools"

    @property
    def downloads(self) -> Path:
        """The folder for downloads."""
        return self.pthRoot / "downloads"

    @property
    def default_backups(self) -> Path:
        """The folder for backups, unless the user chose another."""
        return self.pthRoot / "backups"

    @property
    def default_steamcmd(self) -> Path:
        """The folder for SteamCMD, unless the user chose another."""
        return self.pthRoot / "steamcmd"
