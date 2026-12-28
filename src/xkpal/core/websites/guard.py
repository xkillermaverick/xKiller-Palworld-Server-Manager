"""Looks through a website for what attackers look for: left-over tools, passwords in the open, and hidden back doors.

It only tells. Nothing is changed or deleted, because only the owner knows what belongs there.
"""

from __future__ import annotations

import contextlib
import re
from dataclasses import dataclass
from pathlib import Path

from ..download import DownloadError, fetch_json
from ..hosting import backends
from ..settings import WebsiteSettings
from ..versions import newer
from . import kinds, rights
from .webserver import UPLOADS

_WORDPRESS = "https://api.wordpress.org/core/version-check/1.7/"
_LARGEST = 512 * 1024  # A back door is small. Larger files are libraries.
_MOST = 200  # Findings. More than that nobody reads.
_TOOLS = re.compile(
    r"/(adminer[^/]*\.php|phpmyadmin/index\.php|pma/index\.php|phpminiadmin\.php|filemanager\.php)$", re.IGNORECASE
)
_OPEN = re.compile(r"/(\.env(\.[^/]+)?|[^/]+\.(sql|bak|old)(\.gz|\.zip)?|wp-config\.php[^/]+|\.git/config)$", re.IGNORECASE)
# What hidden doors have in common: they run what a visitor sends, or a text that was made unreadable.
_BACK_DOORS = re.compile(
    rb"(eval|assert)\s*\(\s*(@?(base64_decode|gzinflate|gzuncompress|str_rot13|hex2bin)\s*\(|@?\$_(GET|POST|REQUEST|COOKIE)\b)"
    rb"|(system|exec|shell_exec|passthru|popen|proc_open)\s*\(\s*@?\$_(GET|POST|REQUEST|COOKIE)\b"
    rb"|\$_(GET|POST|REQUEST|COOKIE)\s*\[[^\]]{1,40}\]\s*\(\s*\$_(GET|POST|REQUEST|COOKIE)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class Finding:
    """One thing somebody should look at."""

    strTitle: str
    strText: str
    strPath: str = ""
    # "bad" has to be looked at now, "warn" can wait.
    strLevel: str = "warn"


def _in_file(pthFile: Path, strName: str) -> Finding | None:
    """What is wrong with one PHP file, or nothing."""
    with contextlib.suppress(OSError):
        if pthFile.stat().st_size > _LARGEST:
            return None
        bytText = pthFile.read_bytes()
        if _BACK_DOORS.search(bytText):
            return Finding(
                "Looks like a back door", "It runs what a visitor sends. Many break-ins leave one.", strName, "bad"
            )
        if len(bytText) < 2000 and re.search(rb"\bphpinfo\s*\(", bytText, re.IGNORECASE):
            return Finding("Shows everything about this PHP", "Anyone can open it. Delete it.", strName, "bad")
    return None


def _wordpress(pthFolder: Path) -> Finding | None:
    """Says if WordPress is older than the newest one. Without an answer from there it says nothing."""
    with contextlib.suppress(OSError, DownloadError, LookupError, TypeError, AttributeError):
        strText = (pthFolder / "wp-includes" / "version.php").read_text("utf-8", "replace")
        objFound = re.search(r"\$wp_version\s*=\s*'([\d.]+)", strText)
        strNewest = str(fetch_json(_WORDPRESS)["offers"][0]["version"])
        if objFound is not None and newer(strNewest, objFound[1]):
            return Finding(f"WordPress {objFound[1]} is old", f"Update to {strNewest} in WordPress.", "", "bad")
    return None


def look(objSite: WebsiteSettings) -> list[Finding]:
    """Everything worth a look, the worst first."""
    pthFolder = Path(objSite.strFolder)
    lstFound: list[Finding] = []
    objProgram = backends.php(objSite.strPhp)
    if objProgram is not None and backends.ended(objProgram):
        lstFound.append(Finding(f"{objProgram.strName} is too old", "Nobody closes its security holes any more.", "", "bad"))
    objKind = kinds.look(pthFolder)
    if objKind.pthFolder != pthFolder:
        strText = "Visitors could open its settings. Choose the folder inside of it that is called public."
        lstFound.append(Finding(f"Wrong folder for {objKind.strName}", strText, "", "bad"))
    if objKind.strName == "WordPress" and (objOld := _wordpress(pthFolder)) is not None:
        lstFound.append(objOld)
    for pthOne in rights.walk(pthFolder):
        strName = pthOne.relative_to(pthFolder).as_posix()
        strPath = f"/{strName}"
        if len(lstFound) >= _MOST:
            break
        if _OPEN.search(strPath):
            strText = (
                "It has passwords or data in it. Visitors do not get it here, but another web server may give it to them."
            )
            lstFound.append(Finding("Does not belong here", strText, strName))
        elif _TOOLS.search(strPath):
            strText = "Everyone can try passwords there. Delete it when you do not need it."
            lstFound.append(Finding("A tool for databases or files", strText, strName))
        elif pthOne.suffix.lower() in (".php", ".phtml", ".phar", ".inc") and not pthOne.is_symlink():
            if (objWrong := _in_file(pthOne, strName)) is not None:
                lstFound.append(objWrong)
            elif re.search(UPLOADS, strPath, re.IGNORECASE) and pthOne.stat().st_size > 100:
                # The usual empty "index.php" that keeps lists of files away is no finding.
                lstFound.append(Finding("PHP in an upload folder", "Visitors may have put it there.", strName))
    if objKind.strName == "Joomla" and (pthFolder / "installation").is_dir():
        lstFound.append(
            Finding("The installer is still there", "Anyone could start it again. Delete it.", "installation", "bad")
        )
    return sorted(lstFound, key=lambda objOne: objOne.strLevel != "bad")
