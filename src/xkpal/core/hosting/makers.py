"""Where each program comes from. Every download has a checksum from its maker, and without one it is not used."""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..download import DownloadError, fetch_bytes, fetch_json
from ..layout import MAC, WINDOWS
from ..packages import Package

_ARM = platform.machine().lower() in ("arm64", "aarch64")


@dataclass(frozen=True, slots=True)
class Release:
    """The newest version of a program: its number, address, size and checksum."""

    strVersion: str
    strUrl: str
    strSha256: str
    intSize: int = 0
    dicHeaders: dict[str, str] | None = None


@dataclass(frozen=True, slots=True)
class Program:
    """One program, what it is for, and how to find the newest version of it."""

    strId: str
    strName: str
    strHelp: str
    strLicense: str
    strPage: str
    # The file to start, without the ending that Windows wants.
    strMain: str
    # What to ask it so that it says its version. A program that cannot answer is not used.
    tupAsk: tuple[str, ...]
    fncLatest: Callable[[], Release | None]
    # On Linux and Mac some come from the system's own store. These are the names of the program there.
    objPackage: Package | None = None
    tupNames: tuple[str, ...] = ()
    # Made with Microsoft's Visual C++, so Windows needs that part too.
    blnVisual: bool = False

    @property
    def strFile(self) -> str:
        """The name of the file to start on this system."""
        return f"{self.strMain}.exe" if WINDOWS else self.strMain.rpartition("/")[2]

    def in_system(self) -> Path | None:
        """Where the system's own store put it, or nothing."""
        strPlaces = os.pathsep.join(
            (os.environ.get("PATH", ""), "/usr/sbin", "/sbin", "/usr/local/sbin", "/opt/homebrew/bin")
        )
        for strName in self.tupNames:
            if strFound := shutil.which(strName, path=strPlaces):
                return Path(strFound).resolve()
        return None


def _from_github(strRepository: str, dicFiles: dict[str, str]) -> Release | None:
    """The newest version on GitHub. ``dicFiles`` has the pattern of the file for each system."""
    strSystem = "windows" if WINDOWS else "mac" if MAC else "linux"
    strWanted = dicFiles.get(f"{strSystem}-arm" if _ARM else strSystem) or (dicFiles["windows"] if WINDOWS else "")
    varRaw = fetch_json(
        f"https://api.github.com/repos/{strRepository}/releases/latest",
        dicHeaders={"Accept": "application/vnd.github+json"},
    )
    lstAssets = varRaw.get("assets") if isinstance(varRaw, dict) else None
    for dicAsset in lstAssets if isinstance(lstAssets, list) and strWanted else []:
        strUrl, strDigest = str(dicAsset.get("browser_download_url") or ""), str(dicAsset.get("digest") or "")
        blnTheirs = strUrl.startswith(f"https://github.com/{strRepository}/releases/download/")
        if re.fullmatch(strWanted, str(dicAsset.get("name") or "")) and blnTheirs and strDigest.startswith("sha256:"):
            strVersion = re.sub(r"^(release-|v)", "", str(varRaw.get("tag_name") or ""))
            return Release(strVersion, strUrl, strDigest[7:], int(dicAsset.get("size") or 0))
    return None


CLOUDFLARED = Program(
    "cloudflared",
    "Cloudflare Tunnel",
    "Brings visitors to your website without opening a port.",
    "Apache-2.0",
    "https://github.com/cloudflare/cloudflared",
    "cloudflared",
    ("--version",),
    lambda: _from_github(
        "cloudflare/cloudflared",
        {
            "windows": r"cloudflared-windows-amd64\.exe",
            "linux": r"cloudflared-linux-amd64",
            "linux-arm": r"cloudflared-linux-arm64",
            "mac": r"cloudflared-darwin-amd64\.tgz",
            "mac-arm": r"cloudflared-darwin-arm64\.tgz",
        },
    ),
)
CADDY = Program(
    "caddy",
    "Caddy",
    "Recommended. It needs the least and has everything in it.",
    "Apache-2.0",
    "https://caddyserver.com",
    "caddy",
    ("version",),
    lambda: _from_github(
        "caddyserver/caddy",
        {
            "windows": r"caddy_[\d.]+_windows_amd64\.zip",
            "windows-arm": r"caddy_[\d.]+_windows_arm64\.zip",
            "linux": r"caddy_[\d.]+_linux_amd64\.tar\.gz",
            "linux-arm": r"caddy_[\d.]+_linux_arm64\.tar\.gz",
            "mac": r"caddy_[\d.]+_mac_amd64\.tar\.gz",
            "mac-arm": r"caddy_[\d.]+_mac_arm64\.tar\.gz",
        },
    ),
)
NGINX = Program(
    "nginx",
    "nginx",
    "Small and fast.",
    "BSD-2-Clause",
    "https://nginx.org",
    "nginx",
    ("-v",),
    lambda: _from_github("nginx/nginx", {"windows": r"nginx-[\d.]+\.zip"}) if WINDOWS else _from_system(NGINX),
    Package("nginx", "https://nginx.org/en/docs/install.html", "nginx", strMac="nginx", strService="nginx"),
    ("nginx",),
)
APACHE = Program(
    "apache",
    "Apache",
    "The one most guides are written for.",
    "Apache-2.0",
    "https://httpd.apache.org",
    "Apache24/bin/httpd",
    ("-v",),
    lambda: _from_apache_lounge() if WINDOWS else _from_system(APACHE),
    Package(
        "Apache",
        "https://httpd.apache.org/docs/2.4/install.html",
        "apache2",
        {"dnf": ("httpd", "mod_ssl"), "pacman": ("apache",), "apk": ("apache2", "apache2-ssl", "apache2-proxy")},
        strMac="httpd",
        strService="apache2",
    ),
    ("apache2", "httpd", "httpd2"),
    blnVisual=True,
)
ALL = (CADDY, NGINX, APACHE, CLOUDFLARED)


def _from_system(objProgram: Program) -> Release | None:
    """The version that the system's own store installed. The system keeps it up to date."""
    if (pthProgram := objProgram.in_system()) is None:
        return None
    try:
        objSaid = subprocess.run(
            [str(pthProgram), *objProgram.tupAsk], capture_output=True, text=True, errors="replace", timeout=20, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    objFound = re.search(r"/(\d+(\.\d+)+)", objSaid.stdout + objSaid.stderr)
    return Release(objFound[1], "", "") if objFound else None


def _from_apache_lounge() -> Release | None:
    """Apache itself has no programs for Windows, and sends people to Apache Lounge. It names the checksum in a file."""
    strPlace = "https://www.apachelounge.com"
    # It turns away programs that do not say who they are like a browser does.
    dicHeaders = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    strPage = fetch_bytes(f"{strPlace}/download/", intLimit=2 * 1024**2, dicHeaders=dicHeaders).decode("utf-8", "replace")
    objFound = re.search(
        r'href="(/download/VS\d+/binaries/httpd-(\d+(?:\.\d+)+)-\d+-Win64-VS\d+\.zip)"', strPage, re.IGNORECASE
    )
    if objFound is None:
        return None
    strSums = fetch_bytes(f"{strPlace}{objFound[1]}.txt", intLimit=65536, dicHeaders=dicHeaders).decode("utf-8", "replace")
    objSum = re.search(r"SHA256-Checksum[^\n]*\s+([0-9A-Fa-f]{64})\b", strSums)
    return Release(objFound[2], strPlace + objFound[1], objSum[1].lower(), 0, dicHeaders) if objSum else None


def latest(objProgram: Program) -> Release:
    """The newest version for this system."""
    objRelease = objProgram.fncLatest()
    if objRelease is None or not re.fullmatch(r"\d[\w.-]{0,40}", objRelease.strVersion):
        raise DownloadError(f"{objProgram.strName} has no download with a checksum for this system at the moment.")
    return objRelease


def order(strVersion: str) -> tuple[int, ...]:
    """The numbers of a version, to compare it with another one."""
    return tuple(int(strPart) for strPart in re.findall(r"\d+", strVersion))
