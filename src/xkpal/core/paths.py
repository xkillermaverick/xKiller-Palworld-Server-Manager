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
    return bool(getattr(sys, "frozen", False))


def program_folder() -> Path:
    """Folder that holds the exe, or the package when run from source."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def asset(*parts: str) -> Path:
    return Path(__file__).resolve().parent.parent.joinpath("assets", *parts)


def default_data_folder() -> Path:
    override = os.environ.get("XKPAL_DATA")
    if override:
        return Path(override)
    if is_frozen() and (program_folder() / PORTABLE_MARKER).is_file():
        return program_folder() / "data"
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = str(Path.home() / "Library" / "Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / FOLDER_NAME


def clean_profile(name: str) -> str:
    """A safe folder name for an extra server, or nothing when it is unusable."""
    return re.sub(r"[^\w\- ]", "", name).strip()[:40]


def profiles() -> list[str]:
    try:
        return sorted(item.name for item in (default_data_folder() / "servers").iterdir() if item.is_dir())
    except OSError:
        return []


@dataclass(frozen=True, slots=True)
class AppPaths:
    root: Path
    profile: str = ""

    @classmethod
    def default(cls, profile: str = "") -> AppPaths:
        """Each extra server gets its own folder, so two windows never share settings."""
        root = default_data_folder()
        return cls(root / "servers" / profile, profile) if profile else cls(root)

    def ensure(self) -> AppPaths:
        self.root.mkdir(parents=True, exist_ok=True)
        self.logs.mkdir(exist_ok=True)
        return self

    @property
    def settings(self) -> Path:
        return self.root / "settings.json"

    @property
    def secrets(self) -> Path:
        return self.root / "secrets.json"

    @property
    def history(self) -> Path:
        return self.root / "history.jsonl"

    @property
    def players(self) -> Path:
        return self.root / "players.json"

    @property
    def state(self) -> Path:
        return self.root / "state.json"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def presets(self) -> Path:
        return self.root / "presets"

    @property
    def tools(self) -> Path:
        return self.root / "tools"

    @property
    def downloads(self) -> Path:
        return self.root / "downloads"

    @property
    def default_backups(self) -> Path:
        return self.root / "backups"

    @property
    def default_steamcmd(self) -> Path:
        return self.root / "steamcmd"
