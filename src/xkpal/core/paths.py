"""Where the app keeps its own files."""

from __future__ import annotations

import functools
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from . import ownwork

PROGRAM = "xKiller Outpost"
# The name until version 3.6. An app that only got the newer code still has the program with this name, and whoever had
# the app before keeps the folder with the settings.
BEFORE = "xKiller Palworld Server Manager"
PORTABLE_MARKER = "portable.txt"


@functools.cache
def finished_folder() -> Path | None:
    """The folder of the finished program, which brings its own Python. None when the app runs from its source."""
    # start.py writes the folder down when the app runs on another Python than the one in there.
    pthTop = Path(getattr(sys, "strProgramFolder", "") or Path(sys.base_prefix).parent)
    return pthTop if (pthTop / "app" / "src" / "start_app.py").is_file() else None


def is_finished() -> bool:
    """Says if this is the finished program and not a copy of the source."""
    return finished_folder() is not None


def appimage() -> Path | None:
    """The one file the program came in, when it is an AppImage. Its insides are somewhere else each time it is opened."""
    strFile, strInside = os.environ.get("APPIMAGE", ""), os.environ.get("APPDIR", "")
    pthTop = finished_folder()
    # Another program that is an AppImage passes these words on to everything it starts.
    if pthTop is None or not strFile or not strInside or Path(strInside).resolve() not in pthTop.resolve().parents:
        return None
    return Path(strFile)


def starter() -> Path:
    """The program that people open. Only the finished program has one."""
    pthTop = finished_folder()
    assert pthTop is not None
    if (pthFile := appimage()) is not None:
        return pthFile
    pthFolder = pthTop.parent / "MacOS" if sys.platform == "darwin" else pthTop
    pthNow, pthBefore = (
        pthFolder / (f"{strName}.exe" if sys.platform == "win32" else strName) for strName in (PROGRAM, BEFORE)
    )
    return pthBefore if pthBefore.is_file() and not pthNow.is_file() else pthNow


def builtin_python() -> Path:
    """The Python that came with the finished program. Without one it is the Python in use."""
    pthTop = finished_folder()
    if pthTop is None:
        return Path(sys.executable)
    return pthTop / "python" / ("pythonw.exe" if sys.platform == "win32" else "bin/python3")


def program_folder() -> Path:
    """The folder people see the program in, or the project folder when it runs from its source."""
    pthTop = finished_folder()
    if pthTop is None:
        return Path(__file__).resolve().parents[3]
    if (pthFile := appimage()) is not None:
        return pthFile.parent
    # On a Mac all of it is inside the app, so the folder around that counts.
    return pthTop.parents[2] if sys.platform == "darwin" else pthTop


def is_portable() -> bool:
    """Says if the app keeps its own files beside the program."""
    return is_finished() and (program_folder() / PORTABLE_MARKER).is_file() and os.access(program_folder(), os.W_OK)


def helper_command(*strWords: str) -> list[str]:
    """The command for a small job that a second copy of the app does without a window."""
    pthTop = finished_folder()
    if pthTop is None:
        return [sys.executable, "-m", "xkpal", *strWords]
    return [str(builtin_python()), str(pthTop / "app" / "src" / "start_app.py"), "--fixed", *strWords]


def asset(*strParts: str) -> Path:
    """The path of a file that comes with the app."""
    return Path(__file__).resolve().parent.parent.joinpath("assets", *strParts)


def default_data_folder() -> Path:
    """The folder for the app's own files: chosen, beside the program, or the usual place."""
    strOverride = os.environ.get("XKPAL_DATA")
    if strOverride:
        return Path(strOverride).expanduser().absolute()
    if is_portable():
        return program_folder() / "data"
    if sys.platform == "win32":
        strBase = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        strBase = str(Path.home() / "Library" / "Application Support")
    else:
        strBase = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    pthBefore = Path(strBase) / BEFORE
    return pthBefore if pthBefore.is_dir() else Path(strBase) / PROGRAM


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
        ownwork.keep_for(self.pthRoot)
        return self

    @property
    def settings(self) -> Path:
        """The user's settings."""
        return self.pthRoot / "settings.json"

    @property
    def license(self) -> Path:
        """The product key. There is one for all servers on this computer."""
        pthTop = self.pthRoot.parents[1] if self.strProfile else self.pthRoot
        return pthTop / "license.txt"

    @property
    def install(self) -> Path:
        """The random ID of this install, by which the website knows it. Also one for all servers."""
        return self.license.with_name("install-id.txt")

    @property
    def agreement(self) -> Path:
        """Which user agreement was accepted here, and when. One for all servers too."""
        return self.license.with_name("agreement.json")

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
    def rewards(self) -> Path:
        """The points of the players, and what they got for them."""
        return self.pthRoot / "rewards.json"

    @property
    def busy_hours(self) -> Path:
        """How many players there usually are at each hour of the week."""
        return self.pthRoot / "busy-hours.json"

    @property
    def linked_players(self) -> Path:
        """Players with more than one account. Only there when somebody is linked."""
        return self.pthRoot / "linked-players.json"

    @property
    def crashes(self) -> Path:
        """What the crash detective found out."""
        return self.pthRoot / "crashes.json"

    @property
    def questions(self) -> Path:
        """What people asked on the page Help of the control panel."""
        return self.pthRoot / "questions.json"

    @property
    def watched(self) -> Path:
        """The fingerprints of the server's program files, for the protection watch."""
        return self.pthRoot / "watched.json"

    @property
    def watched_app(self) -> Path:
        """The fingerprints of this app's own program files."""
        return self.pthRoot / "watched-app.json"

    @property
    def belongings(self) -> Path:
        """What the settings, the world, the backups and the app's own files looked like at the last look."""
        return self.pthRoot / "belongings.json"

    @property
    def last_good(self) -> Path:
        """What the server consisted of when it last ran well."""
        return self.pthRoot / "last-good.json"

    @property
    def graph(self) -> Path:
        """The server's numbers of the last seven days."""
        return self.pthRoot / "graph.json"

    @property
    def server_up(self) -> Path:
        """Here as long as the server runs, and touched every minute. Shows after a restart that it was running."""
        return self.pthRoot / "server-up.json"

    @property
    def state(self) -> Path:
        """Small things to remember between two starts."""
        return self.pthRoot / "state.json"

    @property
    def logs(self) -> Path:
        """The folder with the logs."""
        return self.pthRoot / "logs"

    @property
    def event_files(self) -> Path:
        """The folder with the event log as text, one file for each month."""
        return self.logs / "events"

    @property
    def event_designs(self) -> Path:
        """Designs for that text which the user brought."""
        return self.pthRoot / "log-designs.json"

    @property
    def presets(self) -> Path:
        """The folder with the user's own presets."""
        return self.pthRoot / "presets"

    @property
    def languages(self) -> Path:
        """Translations somebody put right by hand. They are used before the ones that come with the app."""
        return self.pthRoot / "languages"

    @property
    def looks(self) -> Path:
        """How the app looked before the last changes."""
        return self.pthRoot / "looks.json"

    @property
    def map_picture(self) -> Path:
        """The folder with the clean copy of the picture behind the map."""
        return self.pthRoot / "map-picture"

    @property
    def themes(self) -> Path:
        """The folder with theme files that were added or made by hand."""
        return self.pthRoot / "themes"

    @property
    def backgrounds(self) -> Path:
        """The folder with the user's own picture or video for the background, checked and cleaned."""
        return self.pthRoot / "backgrounds"

    @property
    def tools(self) -> Path:
        """The folder with extra tools."""
        return self.pthRoot / "tools"

    @property
    def programs(self) -> Path:
        """The folder for the programs a website needs."""
        return self.pthRoot / "web-programs"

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
