"""Downloads community tools from their own GitHub releases, checks them, and can take them out again."""

from __future__ import annotations

import re
import shutil
import tempfile
import zipfile
from collections.abc import Iterable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .download import DownloadError, download, fetch_json
from .files import read_json, replace_with_retry, write_json
from .layout import WINDOWS, ServerLayout
from .tasks import Task

MAX_UNPACKED = 4 * 1024**3


@dataclass(frozen=True, slots=True)
class Addon:
    """One add-on this app can install, and where to get it."""

    strId: str
    strName: str
    strHelp: str
    strRepository: str
    strAsset: str
    strLicense: str
    strPage: str
    # The file that proves it is there. On Linux it has another name, or it does not exist at all.
    strMain: str
    strLinuxAsset: str = ""
    strLinuxMain: str = ""

    def fits(self, blnWindows: bool = WINDOWS) -> bool:
        """Says if there is a version for this system."""
        return blnWindows or bool(self.strLinuxAsset)

    def main(self, blnWindows: bool) -> str:
        """The file that proves it is there, on this system."""
        return self.strMain if blnWindows else self.strLinuxMain

    @property
    def releases(self) -> str:
        """The address that lists the newest version."""
        return f"https://api.github.com/repos/{self.strRepository}/releases/latest"


PALDEFENDER = Addon(
    "paldefender",
    "PalDefender",
    "Anti-cheat and extra admin commands, by Zvendson.",
    "Zvendson/PalDefender",
    r"PalDefender_Windows\.zip",
    "MIT",
    "https://zvendson.github.io/PalDefender/",
    "PalDefender.dll",
    r"PalDefender_Linux\.zip",
    "PalDefender.so",
)
UE4SS = Addon(
    "ue4ss",
    "UE4SS",
    "The loader that script mods need, in Okaetsu's build for Palworld.",
    "Okaetsu/RE-UE4SS",
    r"UE4SS-Palworld(-g[0-9a-f]+)?\.zip",
    "MIT",
    "https://github.com/Okaetsu/RE-UE4SS",
    "UE4SS.dll",
)
SAVE_TOOLS = Addon(
    "savetools",
    "PalworldSaveTools",
    "Edits players, Pals, guilds, bases and items in a saved world, by Pylar and contributors.",
    "deafdudecomputers/PalworldSaveTools",
    r"PST_standalone_v[\d.]+\.zip",
    "MIT, with GPL-3.0 parts",
    "https://github.com/deafdudecomputers/PalworldSaveTools",
    "PalworldSaveTools.exe",
)
ALL = (PALDEFENDER, UE4SS, SAVE_TOOLS)


@dataclass(frozen=True, slots=True)
class AddonRelease:
    """The newest version of an add-on: its number, address, size and checksum."""

    strVersion: str
    strUrl: str
    intSize: int
    strSha256: str


def latest(objAddon: Addon, blnWindows: bool = WINDOWS) -> AddonRelease:
    """Looks up the newest version. A download without a checksum is refused."""
    varRaw = fetch_json(objAddon.releases, dicHeaders={"Accept": "application/vnd.github+json"})
    strWanted = objAddon.strAsset if blnWindows else objAddon.strLinuxAsset
    lstAssets = varRaw.get("assets") if isinstance(varRaw, dict) else None
    for dicAsset in lstAssets if isinstance(lstAssets, list) else []:
        strName, strUrl = str(dicAsset.get("name") or ""), str(dicAsset.get("browser_download_url") or "")
        strDigest = str(dicAsset.get("digest") or "")
        blnOurs = strUrl.startswith(f"https://github.com/{objAddon.strRepository}/releases/download/")
        if strWanted and re.fullmatch(strWanted, strName) and blnOurs:
            if not strDigest.startswith("sha256:"):
                raise DownloadError(f"{objAddon.strName} was published without a checksum, so it was not installed.")
            return AddonRelease(
                str(varRaw.get("tag_name") or "").lstrip("v"), strUrl, int(dicAsset.get("size") or 0), strDigest[7:]
            )
    raise DownloadError(f"{objAddon.strName} has no {'Windows' if blnWindows else 'Linux'} download at the moment.")


class Addons:
    """Remembers what was installed for one server, so removing it takes out exactly those files."""

    def __init__(self, pthRecords: Path, pthTools: Path) -> None:
        """Keeps the list of installed files in pthRecords, and the save tools in pthTools."""
        self._pthRecords = pthRecords
        self.pthTools = pthTools

    def _all(self) -> dict[str, dict]:
        """The list of what this app installed, by add-on."""
        varRaw = read_json(self._pthRecords)
        return varRaw if isinstance(varRaw, dict) else {}

    def target(self, objAddon: Addon, objLayout: ServerLayout | None) -> Path:
        """The folder an add-on belongs in."""
        if objAddon is SAVE_TOOLS:
            return self.pthTools / objAddon.strId
        if objLayout is None:
            raise ValueError("Choose or install a server first.")
        return objLayout.binaries

    def version(self, objAddon: Addon, objLayout: ServerLayout | None) -> str:
        """The version this app installed, or nothing."""
        dicRecord = self._all().get(objAddon.strId) or {}
        try:
            pthFolder = self.target(objAddon, objLayout)
        except ValueError:
            return ""
        lstFiles = dicRecord.get("files") or []
        if dicRecord.get("folder") != str(pthFolder) or not lstFiles or not (pthFolder / lstFiles[0]).is_file():
            return ""
        return str(dicRecord.get("version") or "?")

    def install(
        self,
        objAddon: Addon,
        objLayout: ServerLayout | None,
        objTask: Task,
        objPause: AbstractContextManager[None] | None = None,
    ) -> str:
        """Files the owner may have edited are kept: only files from the new download are replaced.

        The server only has to be down while files are replaced, which is what objPause takes
        care of. The download comes first, so players are never sent away for a failed one.
        """
        pthFolder = self.target(objAddon, objLayout)
        blnWindows = objLayout.blnWindows if objLayout is not None else WINDOWS
        objTask.update(f"Looking for {objAddon.strName}")
        objRelease = latest(objAddon, blnWindows)
        with tempfile.TemporaryDirectory(prefix="xkpal-") as strTemporary:
            pthArchive = download(
                objRelease.strUrl,
                Path(strTemporary) / "addon.zip",
                objTask,
                strSha256=objRelease.strSha256,
                intSize=objRelease.intSize,
                intLimit=500 * 1024**2,
            )
            objTask.update(f"Installing {objAddon.strName}", blnCanCancel=False)
            pthUnpacked = Path(strTemporary) / "files"
            lstNames = unpack(pthArchive, pthUnpacked)
            setKeep = _settings_files(objAddon)
            with objPause or nullcontext():
                for strName in lstNames:
                    pthTarget = pthFolder / strName
                    if pthTarget.exists() and strName.lower() in setKeep:
                        continue
                    pthTarget.parent.mkdir(parents=True, exist_ok=True)
                    pthSpare = pthTarget.with_name(pthTarget.name + ".new")
                    shutil.copy2(pthUnpacked / strName, pthSpare)
                    replace_with_retry(pthSpare, pthTarget)
        dicRecords = self._all()
        strMain = objAddon.main(blnWindows).lower()
        lstNames = sorted(lstNames, key=lambda strName: Path(strName).name.lower() != strMain)
        dicRecords[objAddon.strId] = {"version": objRelease.strVersion, "folder": str(pthFolder), "files": lstNames}
        write_json(self._pthRecords, dicRecords)
        return objRelease.strVersion

    def remove(self, objAddon: Addon, objLayout: ServerLayout | None) -> None:
        """Takes an add-on out again, but only the files this app put there."""
        dicRecords = self._all()
        pthFolder = self.target(objAddon, objLayout)
        dicRecord = dicRecords.get(objAddon.strId)
        if dicRecord is None or dicRecord.get("folder") != str(pthFolder):
            raise ValueError(f"{objAddon.strName} was not installed by this app, so it was left alone.")
        if objAddon is SAVE_TOOLS:
            shutil.rmtree(pthFolder)
        else:
            _take_out(pthFolder, dicRecord["files"])
        del dicRecords[objAddon.strId]
        write_json(self._pthRecords, dicRecords)


def _settings_files(objAddon: Addon) -> set[str]:
    """The files people change by hand, which an update must not overwrite."""
    return {"ue4ss/ue4ss-settings.ini", "ue4ss/mods/mods.txt", "ue4ss/mods/mods.json"} if objAddon is UE4SS else set()


def _take_out(pthFolder: Path, itrNames: Iterable[str]) -> None:
    """Remove the files, then any folder that is left empty."""
    setParents: set[Path] = set()
    for strName in itrNames:
        pthLocation = pthFolder / _safe(strName)
        pthLocation.unlink(missing_ok=True)
        pthParent = pthLocation.parent
        while pthParent != pthFolder and pthFolder in pthParent.parents:
            setParents.add(pthParent)
            pthParent = pthParent.parent
    for pthParent in sorted(setParents, key=lambda pthItem: len(pthItem.parts), reverse=True):
        try:
            pthParent.rmdir()
        except OSError:
            continue


def _safe(strName: str) -> Path:
    """Turns a name from a zip into a path, and refuses one that points outside the folder."""
    pthLocation = PurePosixPath(strName.replace("\\", "/"))
    if pthLocation.is_absolute() or ".." in pthLocation.parts or ":" in strName:
        raise ValueError("That zip contains an unsafe path, so it was not used.")
    return Path(*pthLocation.parts)


def unpack(pthArchive: Path, pthFolder: Path) -> list[str]:
    """Unpack a zip, refusing anything that points outside the folder. Returns the file names."""
    lstNames = []
    try:
        with zipfile.ZipFile(pthArchive) as filOpened:
            lstMembers = [objItem for objItem in filOpened.infolist() if not objItem.is_dir()]
            if sum(objItem.file_size for objItem in lstMembers) > MAX_UNPACKED:
                raise ValueError("That zip is too large.")
            for objItem in lstMembers:
                pthInside = _safe(objItem.filename)
                pthTarget = pthFolder / pthInside
                pthTarget.parent.mkdir(parents=True, exist_ok=True)
                with filOpened.open(objItem) as filSource, pthTarget.open("wb") as filOutput:
                    shutil.copyfileobj(filSource, filOutput, 1024 * 1024)
                lstNames.append(pthInside.as_posix())
    except zipfile.BadZipFile as objError:
        raise ValueError("That file is not a usable zip.") from objError
    if not lstNames:
        raise ValueError("That zip is empty.")
    return lstNames
