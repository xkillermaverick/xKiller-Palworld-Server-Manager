"""Programs from the system's own store of packages, for tools this app can work with but does not bring along."""

from __future__ import annotations

import os
import platform
import re
import shlex
import shutil
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from .layout import LINUX, MAC, WINDOWS
from .programs import ProgramError, run_long
from .tasks import Task

_BREW_PLACES = ("/opt/homebrew/bin/brew", "/usr/local/bin/brew")
INTEL = MAC and platform.machine() == "x86_64"
_RELEASE = Path("/etc/os-release")
_PACMAN = Path("/etc/pacman.conf")
# How each store is asked, by the program that asks it. The first one that is there is used.
_LINUX_STORES = {
    # These two keep the system read-only. What they add is there after the next start.
    "rpm-ostree": ("rpm-ostree", "install", "-y", "--idempotent"),
    "transactional-update": ("transactional-update", "--non-interactive", "pkg", "install"),
    # With "--no-remove" it stops when something else would have to go.
    "apt-get": ("apt-get", "install", "-y", "--no-remove"),
    "dnf": ("dnf", "install", "-y"),
    "urpmi": ("urpmi", "--auto"),
    "pacman": ("pacman", "-S", "--noconfirm"),
    "zypper": ("zypper", "--non-interactive", "install"),
    "apk": ("apk", "add"),
    "xbps-install": ("xbps-install", "-Sy"),
    "eopkg": ("eopkg", "install", "-y"),
}
_AFTER_RESTART = ("rpm-ostree", "transactional-update")
# These call every package the same as the store they are built on.
_SAME_NAMES = {"rpm-ostree": "dnf", "transactional-update": "zypper"}


def store() -> str:
    """The program that installs packages on this Linux, or nothing."""
    # Steam's own system throws away what is added to it with every update.
    if shutil.which("steamos-readonly"):
        return ""
    # A normal Fedora or openSUSE can have the tools of the read-only ones too.
    dicFits = {
        "rpm-ostree": Path("/run/ostree-booted").exists(),
        "transactional-update": bool(os.statvfs("/").f_flag & os.ST_RDONLY),
    }
    return next((strStore for strStore in _LINUX_STORES if dicFits.get(strStore, True) and shutil.which(strStore)), "")


def has_multilib() -> bool:
    """Arch keeps its 32-bit packages in a source that is off in a fresh install. No other system has this question."""
    if store() != "pacman":
        return True
    try:
        strSources = _PACMAN.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return True
    return re.search(r"^\s*\[multilib\]", strSources, re.MULTILINE) is not None


def release() -> dict[str, str]:
    """What this Linux says about itself."""
    try:
        lstLines = _RELEASE.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return {}
    return {strName: strWords.strip("\"' ") for strName, _, strWords in (strLine.partition("=") for strLine in lstLines)}


@dataclass(frozen=True, slots=True)
class Package:
    """One tool and what it is called in each store. An empty name means the store does not have it."""

    strName: str
    strPage: str
    strLinux: str = ""
    # Stores that call it something else, or need more than one package.
    dicLinux: Mapping[str, tuple[str, ...]] = field(default_factory=dict, hash=False)
    strMac: str = ""
    strWindows: str = ""
    # Debian and its relatives start what they install at once. This one is turned off again, because the app starts it.
    strService: str = ""

    def command(self) -> tuple[str, ...]:
        """The command that installs it here, or nothing when there is none this app knows."""
        if WINDOWS:
            strStore = shutil.which("winget")
            if not strStore or not self.strWindows:
                return ()
            tupYes = ("--accept-package-agreements", "--accept-source-agreements", "--disable-interactivity")
            return (strStore, "install", "--exact", "--id", self.strWindows, *tupYes)
        if MAC:
            strBrew = shutil.which("brew") or next((strPath for strPath in _BREW_PLACES if Path(strPath).is_file()), "")
            # Homebrew has no ready programs for Intel Macs any more and would build them for hours. Casks are ready.
            if not strBrew or not self.strMac or (INTEL and not self.strMac.startswith("--cask")):
                return ()
            return (strBrew, "install", *self.strMac.split())
        strStore = store()
        tupNames = self.dicLinux.get(_SAME_NAMES.get(strStore, strStore), (self.strLinux,) if self.strLinux else ())
        if not strStore or not tupNames:
            return ()
        tupCommand = (*_LINUX_STORES[strStore], *tupNames)
        if strStore != "apt-get" or not self.strService:
            return tupCommand
        strOff = f"systemctl disable --now {self.strService}"
        return ("sh", "-c", f"{' '.join(tupCommand)} && {{ {strOff} || true; }}")

    def allowed_command(self) -> tuple[tuple[str, ...], str]:
        """The command with a window that asks for the password, or what to type when there is no such window."""
        tupCommand = self.command()
        if not tupCommand:
            return (), f"This app does not know how to install {self.strName} here. Its own page explains it: {self.strPage}"
        if LINUX and os.geteuid():
            strHelper = shutil.which("pkexec")
            if strHelper is None or not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
                return (), f"Open a terminal and run: sudo {shlex.join(tupCommand)}"
            return (strHelper, *tupCommand), ""
        return tupCommand, ""

    def install(self, objTask: Task) -> None:
        """Lets the system's own store install it."""
        tupCommand, strProblem = self.allowed_command()
        if strProblem:
            raise ProgramError(strProblem)
        objTask.update(f"Installing {self.strName}")
        intCode, strOutput = run_long(tupCommand, objTask, dblLimit=1800)
        if intCode:
            strLast = next((strLine for strLine in reversed(strOutput.splitlines()) if strLine.strip()), "")
            raise ProgramError(f"{self.strName} was not installed. {strLast.strip()[:200]}".strip())
        if LINUX and store() in _AFTER_RESTART:
            raise ProgramError(f"{self.strName} is installed. Restart the computer, then try again.")


CLAMAV = Package(
    "ClamAV",
    "https://www.clamav.net/downloads",
    "clamav",
    {"apt-get": ("clamav", "clamav-freshclam"), "dnf": ("clamav", "clamav-update")},
    strMac="clamav",
)
PODMAN = Package("Podman", "https://podman.io/docs/installation", "podman", strMac="podman", strWindows="RedHat.Podman")
DOCKER = Package(
    "Docker",
    "https://docs.docker.com/get-started/get-docker/",
    dicLinux={
        "apt-get": ("docker.io",),
        **dict.fromkeys(("pacman", "zypper", "apk", "urpmi", "xbps-install", "eopkg"), ("docker",)),
    },
    strMac="--cask docker-desktop",
    strWindows="Docker.DockerDesktop",
)
WINE = Package("Wine", "https://gitlab.winehq.org/wine/wine/-/wikis/Download", "wine")
BUBBLEWRAP = Package("Bubblewrap", "https://github.com/containers/bubblewrap", "bubblewrap")
# SteamCMD is a 32-bit program, which most Linux systems cannot start on their own.
STEAM_PARTS = Package(
    "32-bit support",
    "https://developer.valvesoftware.com/wiki/SteamCMD#Linux",
    dicLinux={
        "apt-get": ("lib32gcc-s1",),
        "dnf": ("glibc.i686", "libgcc.i686"),
        "zypper": ("glibc-32bit", "libgcc_s1-32bit"),
        "pacman": ("lib32-glibc", "lib32-gcc-libs"),
        "xbps-install": ("glibc-32bit", "libgcc-32bit"),
        "eopkg": ("glibc-32bit",),
    },
)
