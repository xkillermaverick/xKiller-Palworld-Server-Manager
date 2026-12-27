"""Downloads community tools from their own GitHub releases, checks them, and can take them out again."""

from __future__ import annotations

import re
import shutil
import tempfile
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .download import DownloadError, download, fetch_json
from .files import read_json, replace_with_retry, write_json
from .layout import ServerLayout
from .tasks import Task

MAX_UNPACKED = 4 * 1024**3


@dataclass(frozen=True, slots=True)
class Addon:
    id: str
    name: str
    help: str
    repository: str
    asset: str
    license: str
    page: str

    @property
    def releases(self) -> str:
        return f"https://api.github.com/repos/{self.repository}/releases/latest"


PALDEFENDER = Addon(
    "paldefender",
    "PalDefender",
    "Anti-cheat and extra admin commands, by Zvendson.",
    "Zvendson/PalDefender",
    r"PalDefender_Windows\.zip",
    "MIT",
    "https://zvendson.github.io/PalDefender/",
)
UE4SS = Addon(
    "ue4ss",
    "UE4SS",
    "The loader that script mods need, in Okaetsu's build for Palworld.",
    "Okaetsu/RE-UE4SS",
    r"UE4SS-Palworld(-g[0-9a-f]+)?\.zip",
    "MIT",
    "https://github.com/Okaetsu/RE-UE4SS",
)
SAVE_TOOLS = Addon(
    "savetools",
    "PalworldSaveTools",
    "Edits players, Pals, guilds, bases and items in a saved world, by Pylar and contributors.",
    "deafdudecomputers/PalworldSaveTools",
    r"PST_standalone_v[\d.]+\.zip",
    "MIT, with GPL-3.0 parts",
    "https://github.com/deafdudecomputers/PalworldSaveTools",
)
ALL = (PALDEFENDER, UE4SS, SAVE_TOOLS)


@dataclass(frozen=True, slots=True)
class AddonRelease:
    version: str
    url: str
    size: int
    sha256: str


def latest(addon: Addon) -> AddonRelease:
    raw = fetch_json(addon.releases, headers={"Accept": "application/vnd.github+json"})
    assets = raw.get("assets") if isinstance(raw, dict) else None
    for asset in assets if isinstance(assets, list) else []:
        name, url = str(asset.get("name") or ""), str(asset.get("browser_download_url") or "")
        digest = str(asset.get("digest") or "")
        ours = url.startswith(f"https://github.com/{addon.repository}/releases/download/")
        if re.fullmatch(addon.asset, name) and ours:
            if not digest.startswith("sha256:"):
                raise DownloadError(f"{addon.name} was published without a checksum, so it was not installed.")
            return AddonRelease(str(raw.get("tag_name") or "").lstrip("v"), url, int(asset.get("size") or 0), digest[7:])
    raise DownloadError(f"{addon.name} has no Windows download at the moment.")


class Addons:
    """Remembers what was installed for one server, so removing it takes out exactly those files."""

    def __init__(self, records: Path, tools: Path) -> None:
        self._records = records
        self.tools = tools

    def _all(self) -> dict[str, dict]:
        raw = read_json(self._records)
        return raw if isinstance(raw, dict) else {}

    def target(self, addon: Addon, layout: ServerLayout | None) -> Path:
        if addon is SAVE_TOOLS:
            return self.tools / addon.id
        if layout is None:
            raise ValueError("Choose or install a server first.")
        return layout.binaries

    def version(self, addon: Addon, layout: ServerLayout | None) -> str:
        """The version this app installed, or nothing."""
        record = self._all().get(addon.id) or {}
        try:
            folder = self.target(addon, layout)
        except ValueError:
            return ""
        files = record.get("files") or []
        if record.get("folder") != str(folder) or not files or not (folder / files[0]).is_file():
            return ""
        return str(record.get("version") or "?")

    def install(self, addon: Addon, layout: ServerLayout | None, task: Task) -> str:
        """Files the owner may have edited are kept: only files from the new download are replaced."""
        folder = self.target(addon, layout)
        task.update(f"Looking for {addon.name}")
        release = latest(addon)
        with tempfile.TemporaryDirectory(prefix="xkpal-") as temporary:
            archive = download(
                release.url,
                Path(temporary) / "addon.zip",
                task,
                sha256=release.sha256,
                size=release.size,
                limit=500 * 1024**2,
            )
            task.update(f"Installing {addon.name}", can_cancel=False)
            unpacked = Path(temporary) / "files"
            names = unpack(archive, unpacked)
            keep = _settings_files(addon)
            for name in names:
                target = folder / name
                if target.exists() and name.lower() in keep:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                spare = target.with_name(target.name + ".new")
                shutil.copy2(unpacked / name, spare)
                replace_with_retry(spare, target)
        records = self._all()
        main = _main_file(addon)
        names = sorted(names, key=lambda name: Path(name).name.lower() != main)
        records[addon.id] = {"version": release.version, "folder": str(folder), "files": names}
        write_json(self._records, records)
        return release.version

    def remove(self, addon: Addon, layout: ServerLayout | None) -> None:
        records = self._all()
        folder = self.target(addon, layout)
        record = records.get(addon.id)
        if record is None or record.get("folder") != str(folder):
            raise ValueError(f"{addon.name} was not installed by this app, so it was left alone.")
        if addon is SAVE_TOOLS:
            shutil.rmtree(folder)
        else:
            _take_out(folder, record["files"])
        del records[addon.id]
        write_json(self._records, records)


def _main_file(addon: Addon) -> str:
    return {"paldefender": "paldefender.dll", "ue4ss": "ue4ss.dll", "savetools": "palworldsavetools.exe"}[addon.id]


def _settings_files(addon: Addon) -> set[str]:
    return {"ue4ss/ue4ss-settings.ini", "ue4ss/mods/mods.txt", "ue4ss/mods/mods.json"} if addon is UE4SS else set()


def _take_out(folder: Path, names: Iterable[str]) -> None:
    """Remove the files, then any folder that is left empty."""
    parents: set[Path] = set()
    for name in names:
        path = folder / _safe(name)
        path.unlink(missing_ok=True)
        parent = path.parent
        while parent != folder and folder in parent.parents:
            parents.add(parent)
            parent = parent.parent
    for parent in sorted(parents, key=lambda item: len(item.parts), reverse=True):
        try:
            parent.rmdir()
        except OSError:
            continue


def _safe(name: str) -> Path:
    path = PurePosixPath(name.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or ":" in name:
        raise ValueError("That zip contains an unsafe path, so it was not used.")
    return Path(*path.parts)


def unpack(archive: Path, folder: Path) -> list[str]:
    """Unpack a zip, refusing anything that points outside the folder. Returns the file names."""
    names = []
    try:
        with zipfile.ZipFile(archive) as opened:
            members = [item for item in opened.infolist() if not item.is_dir()]
            if sum(item.file_size for item in members) > MAX_UNPACKED:
                raise ValueError("That zip is too large.")
            for item in members:
                path = _safe(item.filename)
                target = folder / path
                target.parent.mkdir(parents=True, exist_ok=True)
                with opened.open(item) as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output, 1024 * 1024)
                names.append(path.as_posix())
    except zipfile.BadZipFile as error:
        raise ValueError("That file is not a usable zip.") from error
    if not names:
        raise ValueError("That zip is empty.")
    return names
