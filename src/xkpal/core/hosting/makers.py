"""Where each program comes from. Every maker publishes a checksum, and without one nothing is installed."""

from __future__ import annotations

import platform
import re
from collections.abc import Callable
from dataclasses import dataclass

from ..download import DownloadError, fetch_json
from ..layout import MAC, WINDOWS

_ARM = platform.machine().lower() in ("arm64", "aarch64")


@dataclass(frozen=True, slots=True)
class Release:
    """The newest version of a program: its number, address, size and checksum."""

    strVersion: str
    strUrl: str
    strSha256: str
    intSize: int = 0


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

    @property
    def strFile(self) -> str:
        """The name of the file to start on this system."""
        return f"{self.strMain}.exe" if WINDOWS else self.strMain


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
            strVersion = str(varRaw.get("tag_name") or "").lstrip("v")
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
    "Gives your website a certificate that every browser trusts.",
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
ALL = (CLOUDFLARED, CADDY)


def latest(objProgram: Program) -> Release:
    """The newest version for this system."""
    objRelease = objProgram.fncLatest()
    if objRelease is None or not re.fullmatch(r"\d[\w.-]{0,40}", objRelease.strVersion):
        raise DownloadError(f"{objProgram.strName} has no download with a checksum for this system at the moment.")
    return objRelease


def order(strVersion: str) -> tuple[int, ...]:
    """The numbers of a version, to compare it with another one."""
    return tuple(int(strPart) for strPart in re.findall(r"\d+", strVersion))
