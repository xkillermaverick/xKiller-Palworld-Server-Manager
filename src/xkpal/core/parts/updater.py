"""Finds new versions of this app. The xKiller website is asked first, then GitHub."""

from __future__ import annotations

import contextlib
import logging
import re
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ... import HOMEPAGE, REPOSITORY, __version__
from ...services import UPDATE_CHECK, UPDATE_FILES
from .. import logo, pieces, swap
from ..download import DownloadError, download, fetch_json
from ..engine import Engine
from ..events import Kind, Level
from ..features import BaseRuntime
from ..layout import WINDOWS
from ..paths import is_frozen
from ..tasks import Task

logApp = logging.getLogger(__name__)

DAY = 86400
GITHUB = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES = f"{HOMEPAGE}/releases/latest"
LARGEST = 512 * 1024**2


@dataclass(frozen=True, slots=True)
class Release:
    """A version of this app that can be downloaded."""

    strVersion: str
    strNotes: str = ""
    strUrl: str = ""
    intSize: int = 0
    strSha256: str = ""
    # Sent by the website. Kept, but not checked: the app has no key to check it with.
    strSign: str = ""


def version_key(strVersion: str) -> tuple[int, ...]:
    """Compares as numbers, so 1.10 is newer than 1.9."""
    mchNumbers = re.match(r"v?(\d+(?:\.\d+)*)", strVersion.strip())
    lstParts = [int(strPart) for strPart in mchNumbers[1].split(".")] if mchNumbers else [0]
    while len(lstParts) > 1 and lstParts[-1] == 0:
        lstParts.pop()
    return tuple(lstParts)


def is_newer(strCandidate: str, strCurrent: str = __version__) -> bool:
    """Says if one version comes after another."""
    return version_key(strCandidate) > version_key(strCurrent)


def _package(strVersion: str, strNotes: Any, strUrl: str, intSize: Any, strSha256: Any, strSign: Any = "") -> Release:
    """Checks the size and checksum of an update before anything is downloaded."""
    strDigest = str(strSha256 or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", strDigest) or isinstance(intSize, bool) or not isinstance(intSize, int):
        raise DownloadError("The update has no usable size or checksum.")
    if not 0 < intSize <= LARGEST:
        raise DownloadError("The update has an unlikely size.")
    return Release(strVersion, str(strNotes or "")[:20000], strUrl, intSize, strDigest, str(strSign or ""))


def from_website(varRaw: Any) -> Release:
    """Reads the website's answer. The file name must be a plain one."""
    if not isinstance(varRaw, dict) or not re.fullmatch(r"v?\d+(\.\d+){0,3}", str(varRaw.get("version", ""))):
        raise DownloadError("The website's answer could not be read.")
    strFile = str(varRaw.get("file", ""))
    if not re.fullmatch(r"\w[\w. -]*\.zip", strFile, re.ASCII | re.IGNORECASE):
        raise DownloadError("The website named a file this app cannot use.")
    strVersion = str(varRaw["version"]).lstrip("v")
    return _package(
        strVersion,
        varRaw.get("notes"),
        UPDATE_FILES + quote(strFile),
        varRaw.get("size"),
        varRaw.get("sha256"),
        varRaw.get("sign"),
    )


def _fits(strFile: str) -> bool:
    """Says if a package is for this kind of copy: the finished Windows program, or the one that runs with Python."""
    return strFile.lower().endswith(".zip") and ("windows" in strFile.lower()) == is_frozen()


def from_github(varRaw: Any) -> Release | None:
    """Reads GitHub's answer. Only a zip from our own releases counts."""
    if not isinstance(varRaw, dict) or not varRaw.get("tag_name"):
        return None
    strVersion, strNotes = str(varRaw["tag_name"]).lstrip("v"), str(varRaw.get("body") or "")
    for varItem in varRaw.get("assets") or []:
        strName, strDigest, strUrl = (
            str(varItem.get(strKey) or "") for strKey in ("name", "digest", "browser_download_url")
        )
        if _fits(strName) and strDigest.startswith("sha256:") and strUrl.startswith(f"{HOMEPAGE}/releases/download/"):
            return _package(strVersion, strNotes, strUrl, varItem.get("size"), strDigest[7:])
    # Without a checked package it can still be announced, with a link to the download page.
    return Release(strVersion, strNotes)


def ask_website() -> Any:
    """The website's answer about the newest version, or nothing when it cannot be reached."""
    try:
        return fetch_json(UPDATE_CHECK, intLimit=256 * 1024, dblTimeout=10)
    except DownloadError as excError:
        logApp.info("The website did not answer: %s", excError)
        return None


def latest_release(varAnswer: Any) -> Release | None:
    """Uses the website's answer, and asks GitHub if there is none."""
    # The finished program exists for Windows only. The package that runs with Python is the same everywhere.
    if (WINDOWS or not is_frozen()) and varAnswer is not None:
        with contextlib.suppress(DownloadError):
            return from_website(varAnswer)
    return from_github(fetch_json(GITHUB, dicHeaders={"Accept": "application/vnd.github+json"}))


def can_self_install(objRelease: Release) -> bool:
    """Says if this update can be installed from inside the app."""
    return bool(objRelease.strUrl) and (swap.can_swap() if is_frozen() else pieces.can_replace_app())


def hand_over(pthNew: Path, strProfile: str = "") -> None:
    """Lets the new version take over. Close the app right after."""
    if is_frozen():
        swap.hand_over(pthNew, strProfile)
        return
    pieces.leave_update(pthNew)
    # New packages may have to be fetched first, so this shows what is happening.
    pieces.restart(strProfile, blnShow=True)


def fetch(objRelease: Release, pthDownloads: Path, objTask: Task) -> Path:
    """Download, check and unpack. Returns the folder with the new program."""
    if not objRelease.strUrl:
        raise DownloadError("This version has no package the app can check, so it was not installed.")
    pthPackage = pthDownloads / "update.zip"
    try:
        download(
            objRelease.strUrl,
            pthPackage,
            objTask,
            strSha256=objRelease.strSha256,
            intSize=objRelease.intSize,
            strName=f"This app, version {objRelease.strVersion}",
        )
        objTask.update("Unpacking")
        tupNeeds = (Path(sys.executable).name, swap.PARTS) if is_frozen() else (pieces.LAUNCHER, "src")
        return swap.unpack(pthPackage, pthDownloads / "update", tupNeeds)
    finally:
        pthPackage.unlink(missing_ok=True)


class AppUpdates(BaseRuntime):
    """Looks for a new version of this app once a day. It never installs by itself."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without knowing of a new version."""
        super().__init__(objEngine)
        self.objRelease: Release | None = None
        self.dblCheckedAt: float | None = None
        self.strProblem = ""
        self._dblNext = 0.0
        self._lckChecking = threading.Lock()

    def tick(self, dblNow: float) -> None:
        """Looks for a new version once a day."""
        if dblNow < self._dblNext:
            return
        self._dblNext = dblNow + DAY
        self.objEngine.background(self.check, "app-update-check")

    def check(self) -> Release | None:
        """Returns the newer version, if there is one."""
        import time

        with self._lckChecking:
            varAnswer = ask_website()
            self._refresh_logo(varAnswer)
            try:
                objRelease = latest_release(varAnswer)
            except DownloadError as excError:
                self.strProblem = str(excError)
                return self.objRelease
            self.strProblem, self.dblCheckedAt = "", time.time()
            if objRelease is None or not is_newer(objRelease.strVersion):
                self.objRelease = None
            elif objRelease != self.objRelease:
                self.objRelease = objRelease
                self.objEngine.announce_event(
                    Kind.APP_UPDATE, f"Version {objRelease.strVersion} of this app is out", "", Level.INFO
                )
            return self.objRelease

    def _refresh_logo(self, varAnswer: Any) -> None:
        """Takes over a new logo from the website. The old one stays when anything is wrong with it."""
        try:
            if logo.refresh(varAnswer, self.objEngine.objPaths.pthRoot):
                self.objEngine.objBus.publish(logo.LogoChanged())
        except (DownloadError, OSError) as excError:
            logApp.info("The logo was not changed: %s", excError)


def create(objEngine: Engine) -> AppUpdates:
    """Makes this feature for the engine."""
    return AppUpdates(objEngine)
