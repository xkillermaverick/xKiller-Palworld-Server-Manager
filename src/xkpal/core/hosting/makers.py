"""Where each program comes from. Every download has a checksum from its maker, and without one it is not used."""

from __future__ import annotations

import contextlib
import functools
import hashlib
import os
import platform
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from ..download import DownloadError, fetch_bytes, fetch_json
from ..layout import MAC, WINDOWS
from ..packages import Package

_GITHUB = {"Accept": "application/vnd.github+json"}
ARM = platform.machine().lower() in ("arm64", "aarch64")


@dataclass(frozen=True, slots=True)
class Release:
    """One version of a program: its number, address, size and checksum."""

    strVersion: str
    strUrl: str
    strSha256: str
    intSize: int = 0
    dicHeaders: dict[str, str] | None = None
    # What to stay on when somebody picks this one: "1.30" takes fixes for 1.30, and an empty one takes everything new.
    strLine: str = ""
    # Until when its maker closes security holes in it, such as "December 2030", and whether that is over.
    strUntil: str = ""
    blnEnded: bool = False
    # Which build it is. A system's own store closes holes without changing the number.
    strBuild: str = ""

    @property
    def folder(self) -> str:
        """The name of the folder this version gets."""
        return f"{self.strVersion}-{self.strBuild}" if self.strBuild else self.strVersion


class Gone(DownloadError):
    """The maker does not offer the version any more that somebody chose."""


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
    # The versions somebody can choose from, the newest first. Without it there is only the newest.
    fncOffered: Callable[[], list[Release]] | None = None
    # Runs from where the system's own store put it, so the store's updates count at once.
    blnInPlace: bool = False
    # Another program that answers to one of these names, and cannot be on the same system.
    strRival: str = ""

    @property
    def strFile(self) -> str:
        """The name of the file to start on this system."""
        return f"{self.strMain}.exe" if WINDOWS else self.strMain.rpartition("/")[2]

    def in_system(self) -> Path | None:
        """Where the system's own store put it, or nothing."""
        return next(
            (pthFound for pthFound in self._found() if not self.strRival or _is_really(pthFound, self.strName)), None
        )

    def rival(self) -> str:
        """The name of the other program when that one is here, so this one must not be installed."""
        return self.strRival if self.strRival and not WINDOWS and self.in_system() is None and self._found() else ""

    def _found(self) -> list[Path]:
        """Everything on this system that has one of its names."""
        strPlaces = os.pathsep.join(
            (os.environ.get("PATH", ""), "/usr/sbin", "/sbin", "/usr/local/sbin", "/opt/homebrew/bin")
        )
        return [Path(strFound).resolve() for strName in self.tupNames if (strFound := shutil.which(strName, path=strPlaces))]


def _is_really(pthProgram: Path, strName: str) -> bool:
    """Says if a program is the one its name promises. MariaDB can be called mysqld, just like MySQL."""
    if strName.casefold() in pthProgram.name.casefold():
        return True
    try:
        return strName.casefold() in _said(pthProgram, pthProgram.stat().st_mtime).casefold()
    except OSError:
        return False


@functools.lru_cache(maxsize=16)
def _said(pthProgram: Path, _dblChanged: float) -> str:
    """What a program says about its version. It is only asked again after it changed."""
    try:
        objSaid = subprocess.run(
            [str(pthProgram), "--version"], capture_output=True, text=True, errors="replace", timeout=20, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return objSaid.stdout + objSaid.stderr


def _from_github(strRepository: str, dicFiles: dict[str, str], strWhich: str = "latest") -> Release | None:
    """The newest version on GitHub, or the one with a tag. ``dicFiles`` has the pattern of the file for each system."""
    strSystem = "windows" if WINDOWS else "mac" if MAC else "linux"
    strWanted = dicFiles.get(f"{strSystem}-arm" if ARM else strSystem) or (dicFiles["windows"] if WINDOWS else "")
    varRaw = fetch_json(
        f"https://api.github.com/repos/{strRepository}/releases/{strWhich}",
        dicHeaders=_GITHUB,
    )
    lstAssets = varRaw.get("assets") if isinstance(varRaw, dict) else None
    for dicAsset in lstAssets if isinstance(lstAssets, list) and strWanted else []:
        strUrl, strDigest = str(dicAsset.get("browser_download_url") or ""), str(dicAsset.get("digest") or "")
        blnTheirs = strUrl.startswith(f"https://github.com/{strRepository}/releases/download/")
        if re.fullmatch(strWanted, str(dicAsset.get("name") or "")) and blnTheirs and strDigest.startswith("sha256:"):
            strVersion = re.sub(r"^(release-|v)", "", str(varRaw.get("tag_name") or ""))
            return Release(strVersion, strUrl, strDigest[7:], int(dicAsset.get("size") or 0))
    return None


def _lines_from_github(
    strRepository: str, strTag: str, dicFiles: dict[str, str], intFixed: int, intMost: int = 4
) -> list[Release]:
    """The newest version of each line, such as 1.31 and 1.30. The first ``intFixed`` lines still get fixes."""
    varRaw = fetch_json(f"https://api.github.com/repos/{strRepository}/git/matching-refs/tags/{strTag}", dicHeaders=_GITHUB)
    dicLines: dict[str, tuple[int, ...]] = {}
    for dicTag in varRaw if isinstance(varRaw, list) else []:
        # Trial versions have a word behind the number and are left out.
        if objFound := re.fullmatch(rf"refs/tags/{strTag}((\d+\.\d+)\.\d+)", str(dicTag.get("ref") or "")):
            dicLines[objFound[2]] = max(dicLines.get(objFound[2], ()), order(objFound[1]))
    lstFound: list[Release] = []
    for strLine in sorted(dicLines, key=order, reverse=True)[:intMost]:
        strVersion = ".".join(str(intPart) for intPart in dicLines[strLine])
        # Old ones have no checksum, and then the ones before them have none either.
        with contextlib.suppress(DownloadError):
            if objRelease := _from_github(strRepository, dicFiles, f"tags/{strTag}{strVersion}"):
                lstFound.append(replace(objRelease, strLine=strLine, blnEnded=len(lstFound) >= intFixed))
                continue
        break
    return lstFound


_CADDY_FILES = {
    "windows": r"caddy_[\d.]+_windows_amd64\.zip",
    "windows-arm": r"caddy_[\d.]+_windows_arm64\.zip",
    "linux": r"caddy_[\d.]+_linux_amd64\.tar\.gz",
    "linux-arm": r"caddy_[\d.]+_linux_arm64\.tar\.gz",
    "mac": r"caddy_[\d.]+_mac_amd64\.tar\.gz",
    "mac-arm": r"caddy_[\d.]+_mac_arm64\.tar\.gz",
}
_NGINX_FILES = {"windows": r"nginx-[\d.]+\.zip"}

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
    lambda: _from_github("caddyserver/caddy", _CADDY_FILES),
    # Its makers close holes in the newest line only.
    fncOffered=lambda: _lines_from_github("caddyserver/caddy", "v", _CADDY_FILES, 1),
)
NGINX = Program(
    "nginx",
    "nginx",
    "Small and fast.",
    "BSD-2-Clause",
    "https://nginx.org",
    "nginx",
    ("-v",),
    lambda: _from_github("nginx/nginx", _NGINX_FILES) if WINDOWS else from_system(NGINX),
    Package("nginx", "https://nginx.org/en/docs/install.html", "nginx", strMac="nginx", strService="nginx"),
    ("nginx",),
    # Two lines get fixes: the one with everything new, and the one that only gets fixes.
    fncOffered=(lambda: _lines_from_github("nginx/nginx", "release-", _NGINX_FILES, 2)) if WINDOWS else None,
)
APACHE = Program(
    "apache",
    "Apache",
    "The one most guides are written for.",
    "Apache-2.0",
    "https://httpd.apache.org",
    "Apache24/bin/httpd",
    ("-v",),
    lambda: _from_apache_lounge() if WINDOWS else from_system(APACHE),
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
    fncOffered=(lambda: _all_from_apache_lounge()) if WINDOWS else None,
)
DOORS = (CADDY, NGINX, APACHE, CLOUDFLARED)


def from_system(objProgram: Program) -> Release | None:
    """The version that the system's own store installed. The system keeps it up to date."""
    if (pthProgram := objProgram.in_system()) is None:
        return None
    try:
        objSaid = subprocess.run(
            [str(pthProgram), *objProgram.tupAsk], capture_output=True, text=True, errors="replace", timeout=20, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    objFound = re.search(r"(?:/|PHP |Ver )(\d+(\.\d+)+)", objSaid.stdout + objSaid.stderr)
    return Release(objFound[1], "", "", strBuild=_build(pthProgram)) if objFound else None


def _build(pthProgram: Path) -> str:
    """A short mark of a file, which is another one as soon as anything in it changed."""
    with pthProgram.open("rb") as filProgram:
        return hashlib.file_digest(filProgram, "sha256").hexdigest()[:10]


def _from_apache_lounge(strFolder: str = "") -> Release | None:
    """Apache itself has no programs for Windows, and sends people to Apache Lounge. It names the checksum in a file."""
    strPlace = "https://www.apachelounge.com"
    # It turns away programs that do not say who they are like a browser does.
    dicHeaders = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    strPage = fetch_bytes(f"{strPlace}/download/{strFolder}", intLimit=2 * 1024**2, dicHeaders=dicHeaders).decode(
        "utf-8", "replace"
    )
    objFound = re.search(
        r'href="(/download/VS\d+/binaries/httpd-(\d+(?:\.\d+)+)-\d+-Win64-VS\d+\.zip)"', strPage, re.IGNORECASE
    )
    if objFound is None:
        return None
    strSums = fetch_bytes(f"{strPlace}{objFound[1]}.txt", intLimit=65536, dicHeaders=dicHeaders).decode("utf-8", "replace")
    objSum = re.search(r"SHA256-Checksum[^\n]*\s+([0-9A-Fa-f]{64})\b", strSums)
    return Release(objFound[2], strPlace + objFound[1], objSum[1].lower(), 0, dicHeaders) if objSum else None


def _all_from_apache_lounge() -> list[Release]:
    """The newest one, and the last one that was made with an older Visual C++."""
    lstFound = [objOne for strFolder in ("", "VS17/") if (objOne := _from_apache_lounge(strFolder)) is not None]
    return [replace(objOne, strLine=objOne.strVersion, blnEnded=intAt > 0) for intAt, objOne in enumerate(lstFound)]


def offered(objProgram: Program) -> list[Release]:
    """The versions somebody can choose from, the newest first."""
    if objProgram.fncOffered is None:
        return [latest(objProgram)]
    # The first one stands for "always the newest", so it does not hold anybody back.
    lstFound = objProgram.fncOffered()
    return [replace(lstFound[0], strLine=""), *lstFound[1:]] if lstFound else [latest(objProgram)]


def latest(objProgram: Program, strLine: str = "") -> Release:
    """The newest version for this system, or the newest one of a line that somebody chose."""
    if strLine and objProgram.fncOffered is not None:
        for objRelease in objProgram.fncOffered():
            if f"{objRelease.strVersion}.".startswith(f"{strLine}."):
                return replace(objRelease, strLine=strLine)
        raise Gone(f"{objProgram.strName} {strLine} is not offered any more.")
    objRelease = objProgram.fncLatest()
    if objRelease is None or not re.fullmatch(r"\d[\w.-]{0,40}", objRelease.strVersion):
        raise DownloadError(f"{objProgram.strName} has no download with a checksum for this system at the moment.")
    return objRelease


def order(strVersion: str) -> tuple[int, ...]:
    """The numbers of a version, to compare it with another one."""
    return tuple(int(strPart) for strPart in re.findall(r"\d+", strVersion))
