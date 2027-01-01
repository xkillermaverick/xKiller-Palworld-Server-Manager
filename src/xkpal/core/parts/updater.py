"""Finds new versions of this app. The xKiller website is asked first, then GitHub."""

from __future__ import annotations

import contextlib
import logging
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ... import HOMEPAGE, NAMES, REPOSITORY, __version__
from ...services import UPDATE_CHECK, UPDATE_FILES
from .. import account, bundle, pieces, proof
from ..download import DownloadError, download, fetch_json
from ..engine import Engine
from ..events import Kind, Level
from ..features import BaseRuntime
from ..paths import is_finished
from ..tasks import Task
from ..unpack import unpack

logApp = logging.getLogger(__name__)

DAY = 86400
GITHUB = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES = f"{HOMEPAGE}/releases/latest"
ABOUT = "palworld-manager.json"  # Comes with every release and describes it.
LARGEST = 512 * 1024**2
OURS = tuple(f"https://github.com/{strName}/releases/download/" for strName in NAMES)


@dataclass(frozen=True, slots=True)
class Release:
    """A version of this app that can be downloaded."""

    strVersion: str
    strNotes: str = ""
    strUrl: str = ""
    intSize: int = 0
    strSha256: str = ""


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


def _package(strVersion: str, strNotes: Any, strUrl: str, intSize: Any, strSha256: Any) -> Release:
    """Checks the size and checksum of an update before anything is downloaded."""
    strDigest = str(strSha256 or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", strDigest) or isinstance(intSize, bool) or not isinstance(intSize, int):
        raise DownloadError("The update has no usable size or checksum.")
    if not 0 < intSize <= LARGEST:
        raise DownloadError("The update has an unlikely size.")
    return Release(strVersion, str(strNotes or "")[:20000], strUrl, intSize, strDigest)


def from_website(varRaw: Any) -> Release:
    """Reads the website's answer. The file name must be a plain one, and the file one that the makers of this app signed."""
    if not isinstance(varRaw, dict) or not re.fullmatch(r"v?\d+(\.\d+){0,3}", str(varRaw.get("version", ""))):
        raise DownloadError("The website's answer could not be read.")
    strFile = str(varRaw.get("file", ""))
    if not re.fullmatch(r"\w[\w. -]*\.zip", strFile, re.ASCII | re.IGNORECASE):
        raise DownloadError("The website named a file this app cannot use.")
    if not proof.signed_update(varRaw):
        raise DownloadError("The update on the website was not signed by the makers of this app.")
    strVersion = str(varRaw["version"]).lstrip("v")
    return _package(
        strVersion,
        varRaw.get("notes"),
        UPDATE_FILES + quote(strFile),
        varRaw.get("size"),
        varRaw.get("sha256"),
    )


def false_update(varRaw: Any) -> bool:
    """Says if somebody put a package with a wrong signature on the website. One without any is only not used."""
    return isinstance(varRaw, dict) and bool(varRaw.get("sign")) and not proof.signed_update(varRaw)


def _fits(strFile: str) -> bool:
    """Says if a file is the package with the app itself. It is the same for every system and every kind of copy.

    The others bring their own Python and name a system: they are for people who install the app for the first time.
    """
    return bool(re.fullmatch(r"xKiller-Palworld-Manager-\d+(\.\d+)*\.zip", strFile, re.ASCII))


def from_github(varRaw: Any) -> Release | None:
    """Reads GitHub's answer. Only a zip from our own releases counts."""
    if not isinstance(varRaw, dict) or not varRaw.get("tag_name"):
        return None
    strVersion, strNotes = str(varRaw["tag_name"]).lstrip("v"), str(varRaw.get("body") or "")
    for varItem in varRaw.get("assets") or []:
        strName, strDigest, strUrl = (
            str(varItem.get(strKey) or "") for strKey in ("name", "digest", "browser_download_url")
        )
        if _fits(strName) and strDigest.startswith("sha256:") and strUrl.startswith(OURS):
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
    if varAnswer is not None:
        with contextlib.suppress(DownloadError):
            return from_website(varAnswer)
    return from_github(fetch_json(GITHUB, dicHeaders={"Accept": "application/vnd.github+json"}))


def can_self_install(objRelease: Release) -> bool:
    """Says if this update can be installed from inside the app."""
    return bool(objRelease.strUrl) and pieces.can_replace_app()


def hand_over(pthNew: Path, strProfile: str = "") -> None:
    """Lets the new version take over. Close the app right after."""
    pieces.use_update(pthNew, strProfile)


def unpacked(objRelease: Release, pthDownloads: Path, objTask: Task) -> Path:
    """Downloads a version, checks and unpacks it. Gives its folder."""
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
        return unpack(pthPackage, pthDownloads / "update", (pieces.LAUNCHER, "src"))
    finally:
        pthPackage.unlink(missing_ok=True)


def fetch(objRelease: Release, pthDownloads: Path, objTask: Task, *, blnRepair: bool = False) -> Path:
    """Gets a version ready to take over. Returns the folder with the new program."""
    pthNew = unpacked(objRelease, pthDownloads, objTask)
    return bundle.take_in(pthNew, objTask, blnRepair=blnRepair) if is_finished() else pthNew


def published_seal() -> str:
    """The fingerprint of all files of this version, as it stands on GitHub. Empty when GitHub does not say."""
    try:
        varAbout = fetch_json(f"{HOMEPAGE}/releases/download/v{__version__}/{ABOUT}", intLimit=256 * 1024)
        strSeal = str(varAbout["any"]["seal"])
    except (DownloadError, KeyError, TypeError):
        return ""
    return strSeal if re.fullmatch(r"[0-9a-f]{64}", strSeal) else ""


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
        # Two days without the website are also two days without looking for updates by itself. A click still asks GitHub.
        if dblNow < self._dblNext or self.objEngine.objWebsite.hacked:
            return
        self._dblNext = dblNow + DAY
        self.objEngine.background(self.check, "app-update-check")

    def check(self) -> Release | None:
        """Returns the newer version, if there is one."""
        import time

        with self._lckChecking:
            # A sign-in or a product key that counts for good is only asked about here, never in between.
            account.look(self.objEngine, blnAll=True)
            varAnswer = ask_website()
            if false_update(varAnswer):
                self.objEngine.objWebsite.go_dark("It offered an update that the makers of this app did not sign.")
                varAnswer = None
            try:
                objRelease = latest_release(varAnswer)
            except DownloadError as excError:
                self.strProblem = str(excError)
                return self.objRelease
            self.strProblem, self.dblCheckedAt = "", time.time()
            # GitHub knows how this version has to be, also when somebody changed the list that lies beside it.
            if self.objEngine.objWebsite.objOwn.blnPublished and not self.objEngine.objWebsite.strPublished:
                self.objEngine.objWebsite.strPublished = published_seal()
                self.objEngine.objWebsite.compare()
            if objRelease is None or not is_newer(objRelease.strVersion):
                self.objRelease = None
            elif objRelease != self.objRelease:
                self.objRelease = objRelease
                self.objEngine.announce_event(
                    Kind.APP_UPDATE, f"Version {objRelease.strVersion} of this app is out", "", Level.INFO
                )
            return self.objRelease


def create(objEngine: Engine) -> AppUpdates:
    """Makes this feature for the engine."""
    return AppUpdates(objEngine)
