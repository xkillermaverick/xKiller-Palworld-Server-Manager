"""Finds new versions of this app. The xKiller website is asked first, then GitHub."""

from __future__ import annotations

import re
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ... import HOMEPAGE, REPOSITORY, __version__
from ...services import UPDATE_CHECK, UPDATE_FILES
from .. import swap
from ..download import DownloadError, download, fetch_json
from ..engine import Engine
from ..events import Kind, Level
from ..features import BaseRuntime
from ..layout import WINDOWS
from ..tasks import Task

DAY = 86400
GITHUB = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES = f"{HOMEPAGE}/releases/latest"
LARGEST = 512 * 1024**2


@dataclass(frozen=True, slots=True)
class Release:
    version: str
    notes: str = ""
    url: str = ""
    size: int = 0
    sha256: str = ""
    # Sent by the website. Kept, but not checked: the app has no key to check it with.
    sign: str = ""


def version_key(version: str) -> tuple[int, ...]:
    """Compares as numbers, so 1.10 is newer than 1.9."""
    numbers = re.match(r"v?(\d+(?:\.\d+)*)", version.strip())
    parts = [int(part) for part in numbers[1].split(".")] if numbers else [0]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def is_newer(candidate: str, current: str = __version__) -> bool:
    return version_key(candidate) > version_key(current)


def _package(version: str, notes: Any, url: str, size: Any, sha256: Any, sign: Any = "") -> Release:
    digest = str(sha256 or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or isinstance(size, bool) or not isinstance(size, int):
        raise DownloadError("The update has no usable size or checksum.")
    if not 0 < size <= LARGEST:
        raise DownloadError("The update has an unlikely size.")
    return Release(version, str(notes or "")[:20000], url, size, digest, str(sign or ""))


def from_website(raw: Any) -> Release:
    if not isinstance(raw, dict) or not re.fullmatch(r"v?\d+(\.\d+){0,3}", str(raw.get("version", ""))):
        raise DownloadError("The website's answer could not be read.")
    file = str(raw.get("file", ""))
    if not re.fullmatch(r"\w[\w. -]*\.zip", file, re.ASCII | re.IGNORECASE):
        raise DownloadError("The website named a file this app cannot use.")
    version = str(raw["version"]).lstrip("v")
    return _package(
        version, raw.get("notes"), UPDATE_FILES + quote(file), raw.get("size"), raw.get("sha256"), raw.get("sign")
    )


def from_github(raw: Any) -> Release | None:
    if not isinstance(raw, dict) or not raw.get("tag_name"):
        return None
    version, notes = str(raw["tag_name"]).lstrip("v"), str(raw.get("body") or "")
    for item in raw.get("assets") or []:
        name, digest, url = (str(item.get(key) or "") for key in ("name", "digest", "browser_download_url"))
        if (
            name.lower().endswith(".zip")
            and digest.startswith("sha256:")
            and url.startswith(f"{HOMEPAGE}/releases/download/")
        ):
            return _package(version, notes, url, item.get("size"), digest[7:])
    # Without a checked package it can still be announced, with a link to the download page.
    return Release(version, notes)


def latest_release() -> Release | None:
    # The website offers the Windows package only.
    if not WINDOWS:
        return from_github(fetch_json(GITHUB, headers={"Accept": "application/vnd.github+json"}))
    try:
        return from_website(fetch_json(UPDATE_CHECK, limit=256 * 1024, timeout=10))
    except DownloadError:
        return from_github(fetch_json(GITHUB, headers={"Accept": "application/vnd.github+json"}))


def can_self_install(release: Release) -> bool:
    return bool(release.url) and swap.can_swap()


def fetch(release: Release, downloads: Path, task: Task) -> Path:
    """Download, check and unpack. Returns the folder with the new program."""
    if not release.url:
        raise DownloadError("This version has no package the app can check, so it was not installed.")
    package = downloads / "update.zip"
    try:
        download(release.url, package, task, sha256=release.sha256, size=release.size)
        task.update("Unpacking")
        return swap.unpack(package, downloads / "update", Path(sys.executable).name)
    finally:
        package.unlink(missing_ok=True)


class AppUpdates(BaseRuntime):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self.release: Release | None = None
        self.checked_at: float | None = None
        self.problem = ""
        self._next = 0.0
        self._checking = threading.Lock()

    def tick(self, now: float) -> None:
        if now < self._next:
            return
        self._next = now + DAY
        self.engine.background(self.check, "app-update-check")

    def check(self) -> Release | None:
        """Returns the newer version, if there is one."""
        import time

        with self._checking:
            try:
                release = latest_release()
            except DownloadError as error:
                self.problem = str(error)
                return self.release
            self.problem, self.checked_at = "", time.time()
            if release is None or not is_newer(release.version):
                self.release = None
            elif release != self.release:
                self.release = release
                self.engine.announce_event(Kind.APP_UPDATE, f"Version {release.version} of this app is out", "", Level.INFO)
            return self.release


def create(engine: Engine) -> AppUpdates:
    return AppUpdates(engine)
