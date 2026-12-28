"""Programs from the system's own store of packages, for tools this app can work with but does not bring along."""

from __future__ import annotations

import os
import platform
import shutil
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from .layout import LINUX, MAC, WINDOWS
from .programs import ProgramError, run_long
from .tasks import Task

_BREW_PLACES = ("/opt/homebrew/bin/brew", "/usr/local/bin/brew")
INTEL = MAC and platform.machine() == "x86_64"
# How each store is asked, by the program that asks it.
_LINUX_STORES = {
    "apt-get": ("apt-get", "install", "-y"),
    "dnf": ("dnf", "install", "-y"),
    "pacman": ("pacman", "-S", "--noconfirm"),
    "zypper": ("zypper", "--non-interactive", "install"),
    "apk": ("apk", "add"),
}


@dataclass(frozen=True, slots=True)
class Package:
    """One tool and what it is called in each store. An empty name means the store does not have it."""

    strName: str
    strPage: str
    strLinux: str = ""
    # Stores that call it something else, or need more than one package.
    dicLinux: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    strMac: str = ""
    strWindows: str = ""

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
        for strStore, tupAsk in _LINUX_STORES.items():
            if shutil.which(strStore):
                tupNames = self.dicLinux.get(strStore, (self.strLinux,) if self.strLinux else ())
                return (*tupAsk, *tupNames) if tupNames else ()
        return ()

    def allowed_command(self) -> tuple[tuple[str, ...], str]:
        """The command with a window that asks for the password, or what to type when there is no such window."""
        tupCommand = self.command()
        if not tupCommand:
            return (), f"This app does not know how to install {self.strName} here. Its own page explains it: {self.strPage}"
        if LINUX and os.geteuid():
            strHelper = shutil.which("pkexec")
            if strHelper is None or not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
                return (), f"Open a terminal and run: sudo {' '.join(tupCommand)}"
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
    dicLinux={"apt-get": ("docker.io",), "pacman": ("docker",), "zypper": ("docker",), "apk": ("docker",)},
    strMac="--cask docker-desktop",
    strWindows="Docker.DockerDesktop",
)
WINE = Package("Wine", "https://gitlab.winehq.org/wine/wine/-/wikis/Download", "wine")
BUBBLEWRAP = Package("Bubblewrap", "https://github.com/containers/bubblewrap", "bubblewrap")
