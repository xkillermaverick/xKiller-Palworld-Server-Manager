"""Finds server mods and switches official Workshop mods on and off."""

from __future__ import annotations

import json
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from . import addons, ini
from .files import write_atomic
from .layout import ServerLayout
from .power import copy_file

SECTION = "[PalModSettings]"
_BASE_PAKS = ("pal-windows", "pal-linux", "pal-windowsserver", "pal-linuxserver", "global")


@dataclass(frozen=True, slots=True)
class Mod:
    """One mod that was found, and where it is."""

    strName: str
    strKind: str
    pthLocation: Path
    blnEnabled: bool = True
    strPackage: str = ""
    strVersion: str = ""
    strAuthor: str = ""
    blnServerReady: bool = True

    @property
    def can_switch(self) -> bool:
        """Says if the game itself can turn this mod on and off."""
        return bool(self.strPackage)


def settings_file(objLayout: ServerLayout) -> Path:
    """The file in which the game keeps the mods that are on."""
    return objLayout.mods / "PalModSettings.ini"


def _read_settings(objLayout: ServerLayout) -> tuple[list[str], bool, list[str], str]:
    """Reads that file: its lines, the main switch, the mods that are on and the folder."""
    try:
        strText, _ = ini.read_text(settings_file(objLayout))
    except OSError:
        return [], False, [], ""
    lstLines = strText.splitlines()
    blnMaster = False
    lstActive: list[str] = []
    strWorkshop = ""
    for strLine in lstLines:
        strName, strSeparator, strValue = strLine.partition("=")
        if not strSeparator or strLine.lstrip().startswith(("#", ";")):
            continue
        strName, strValue = strName.strip().lower(), strValue.strip()
        if strName == "bglobalenablemod":
            blnMaster = strValue.lower() == "true"
        elif strName == "activemodlist" and strValue:
            lstActive.append(strValue)
        elif strName == "workshoprootdir":
            strWorkshop = strValue
    return lstLines, blnMaster, lstActive, strWorkshop


def mods_allowed(objLayout: ServerLayout) -> bool:
    """Says if the game's main switch for mods is on."""
    return _read_settings(objLayout)[1]


def _workshop(objLayout: ServerLayout) -> list[Mod]:
    """Finds mods from the Steam Workshop."""
    _, _, lstActive, strCustom = _read_settings(objLayout)
    lstFolders = [objLayout.mods / "Workshop"]
    if strCustom:
        lstFolders.append(Path(strCustom))
    dicFound: dict[str, Mod] = {}
    for pthFolder in lstFolders:
        for pthInfo in sorted(pthFolder.glob("*/Info.json")):
            try:
                varRaw = json.loads(pthInfo.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            if not isinstance(varRaw, dict) or not (strPackage := str(varRaw.get("PackageName") or "")):
                continue
            lstRules = varRaw.get("InstallRule") or varRaw.get("InstallRules") or []
            blnReady = any(isinstance(strRule, dict) and strRule.get("IsServer") is True for strRule in lstRules)
            dicFound.setdefault(
                strPackage,
                Mod(
                    strName=str(varRaw.get("ModName") or strPackage),
                    strKind="Workshop mod",
                    pthLocation=pthInfo.parent,
                    blnEnabled=strPackage in lstActive,
                    strPackage=strPackage,
                    strVersion=str(varRaw.get("Version") or ""),
                    strAuthor=str(varRaw.get("Author") or ""),
                    blnServerReady=blnReady,
                ),
            )
    return list(dicFound.values())


def _loaders(objLayout: ServerLayout) -> list[Mod]:
    """Finds mod loaders and anti-cheats, with the script mods inside them."""
    lstFound = []
    for pthScript in (
        objLayout.binaries / "ue4ss" / "UE4SS.dll",
        objLayout.binaries / "UE4SS.dll",
        objLayout.mods / "NativeMods" / "UE4SS" / "UE4SS.dll",
    ):
        if pthScript.is_file():
            lstFound.append(Mod("UE4SS", "Mod loader", pthScript.parent))
            lstFound += _lua(pthScript.parent / "Mods")
            break
    pthGuard = objLayout.binaries / ("PalDefender.dll" if objLayout.blnWindows else "PalDefender.so")
    if pthGuard.is_file():
        lstFound.append(Mod("PalDefender", "Anti-cheat", pthGuard))
    pthOldGuard = objLayout.binaries / "PalGuard.dll"
    if pthOldGuard.is_file():
        lstFound.append(Mod("PalGuard (replaced by PalDefender)", "Anti-cheat", pthOldGuard))
    return lstFound


def _lua(pthFolder: Path) -> list[Mod]:
    """Finds script mods and whether each is on."""
    dicSwitched: dict[str, bool] = {}
    try:
        for strLine in (pthFolder / "mods.txt").read_text(encoding="utf-8-sig").splitlines():
            strName, strSeparator, strValue = strLine.partition(":")
            if strSeparator and not strName.lstrip().startswith(";"):
                dicSwitched[strName.strip().lower()] = strValue.strip() == "1"
    except OSError:
        pass
    lstFound = []
    try:
        lstEntries = sorted(pthEntry for pthEntry in pthFolder.iterdir() if pthEntry.is_dir())
    except OSError:
        return []
    for pthEntry in lstEntries:
        if pthEntry.name.lower() == "shared" or not ((pthEntry / "Scripts").is_dir() or (pthEntry / "dlls").is_dir()):
            continue
        blnEnabled = (pthEntry / "enabled.txt").is_file() or dicSwitched.get(pthEntry.name.lower(), False)
        lstFound.append(Mod(pthEntry.name, "UE4SS mod", pthEntry, blnEnabled))
    return lstFound


def _paks(objLayout: ServerLayout) -> list[Mod]:
    """Finds content mods and leaves the game's own files out."""
    lstFound = []
    for pthPak in sorted(objLayout.paks.rglob("*.pak")):
        if pthPak.parent == objLayout.paks and pthPak.stem.lower().startswith(_BASE_PAKS):
            continue
        if "~WorkshopMods" in pthPak.parts:
            continue
        strKind = "Logic mod" if "LogicMods" in pthPak.parts else "Content mod"
        lstFound.append(Mod(pthPak.stem, strKind, pthPak))
    return lstFound


def list_mods(objLayout: ServerLayout) -> list[Mod]:
    """Every mod that is installed, of all kinds."""
    return [*_loaders(objLayout), *_workshop(objLayout), *_paks(objLayout)]


def set_enabled(objLayout: ServerLayout, strPackage: str, blnEnabled: bool) -> None:
    """Turns one Workshop mod on or off."""
    lstLines, _, lstActive, _ = _read_settings(objLayout)
    lstWanted = [strName for strName in lstActive if strName != strPackage]
    if blnEnabled:
        lstWanted.append(strPackage)
    _write(objLayout, lstLines, lstWanted, None)


def set_mods_allowed(objLayout: ServerLayout, blnAllowed: bool) -> None:
    """Turns the game's main switch for mods on or off."""
    lstLines, _, lstActive, _ = _read_settings(objLayout)
    _write(objLayout, lstLines, lstActive, blnAllowed)


def _write(objLayout: ServerLayout, lstLines: list[str], lstActive: list[str], blnAllowed: bool | None) -> None:
    """Writes the mod settings and keeps the lines this app does not know."""

    def named(strLine: str, strName: str) -> bool:
        """Says if a line sets this name."""
        return strLine.partition("=")[0].strip().lower() == strName

    if blnAllowed is None:
        blnAllowed = any(named(strLine, "bglobalenablemod") and "true" in strLine.lower() for strLine in lstLines)
        blnAllowed = blnAllowed or bool(lstActive)
    lstKept = [
        strLine for strLine in lstLines if not named(strLine, "activemodlist") and not named(strLine, "bglobalenablemod")
    ]
    try:
        intIndex = next(intLine for intLine, strLine in enumerate(lstKept) if strLine.strip().lower() == SECTION.lower())
    except StopIteration:
        lstKept.append(SECTION)
        intIndex = len(lstKept) - 1
    lstKept[intIndex + 1 : intIndex + 1] = [
        f"bGlobalEnableMod={'true' if blnAllowed else 'false'}",
        *(f"ActiveModList={strName}" for strName in lstActive),
    ]
    write_atomic(settings_file(objLayout), ("\r\n".join(lstKept) + "\r\n").encode("utf-8"))


def lua_folder(objLayout: ServerLayout) -> Path | None:
    """Where script mods go, or nothing when UE4SS is missing."""
    for objMod in _loaders(objLayout):
        if objMod.strName == "UE4SS":
            return objMod.pthLocation / "Mods"
    return None


def add_file(objLayout: ServerLayout, pthSource: Path) -> list[str]:
    """Put a mod from a zip or a .pak where the server looks for it. Returns what was added."""
    if pthSource.suffix.lower() == ".pak":
        pthTarget = objLayout.paks / "~mods" / pthSource.name
        _new(pthTarget)
        pthTarget.parent.mkdir(parents=True, exist_ok=True)
        copy_file(pthSource, pthTarget)
        return [pthSource.stem]
    with tempfile.TemporaryDirectory(prefix="xkpal-") as strTemporary:
        pthRoot = Path(strTemporary)
        addons.unpack(pthSource, pthRoot)
        lstMoves = [*_workshop_moves(objLayout, pthRoot), *_lua_moves(objLayout, pthRoot)]
        lstMoves += _pak_moves(objLayout, pthRoot, [pthFolder for pthFolder, _ in lstMoves])
        if not lstMoves:
            raise ValueError("No Palworld mod was found in that file.")
        for _, pthTarget in lstMoves:
            _new(pthTarget)
        for pthOrigin, pthTarget in lstMoves:
            pthTarget.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(pthOrigin, pthTarget)
            if (pthTarget / "Scripts").is_dir() and not (pthTarget / "Info.json").exists():
                (pthTarget / "enabled.txt").touch()
        return [
            pthTarget.stem if pthTarget.suffix else pthTarget.name
            for _, pthTarget in lstMoves
            if pthTarget.suffix not in (".ucas", ".utoc")
        ]


def _new(pthTarget: Path) -> None:
    """Refuses to write over a mod that is already there."""
    if pthTarget.exists():
        raise ValueError(f"{pthTarget.stem} is already installed. Remove the old copy first.")


def _workshop_moves(objLayout: ServerLayout, pthRoot: Path) -> list[tuple[Path, Path]]:
    """Works out where Workshop mods from a zip belong."""
    lstMoves = []
    for pthInfo in list(pthRoot.rglob("Info.json")):
        try:
            strPackage = str(json.loads(pthInfo.read_text(encoding="utf-8-sig")).get("PackageName") or "")
        except (OSError, ValueError, AttributeError):
            continue
        if re.fullmatch(r"[\w.\- ]{1,100}", strPackage) and strPackage.strip(". "):
            pthFolder = pthInfo.parent
            if pthFolder == pthRoot:
                pthFolder = pthRoot / "~package"
                lstItems = list(pthRoot.iterdir())
                pthFolder.mkdir()
                for pthItem in lstItems:
                    shutil.move(pthItem, pthFolder / pthItem.name)
            lstMoves.append((pthFolder, objLayout.mods / "Workshop" / strPackage))
    return lstMoves


def _lua_moves(objLayout: ServerLayout, pthRoot: Path) -> list[tuple[Path, Path]]:
    """Works out where script mods from a zip belong."""
    lstMoves = []
    for pthScript in pthRoot.rglob("main.lua"):
        pthFolder = pthScript.parent.parent
        if (
            pthScript.parent.name.lower() != "scripts"
            or pthFolder == pthRoot
            or any((pthUp / "Info.json").exists() for pthUp in pthScript.parents)
        ):
            continue
        pthTarget = lua_folder(objLayout)
        if pthTarget is None:
            raise ValueError("This is a script mod, which needs UE4SS. Install UE4SS first.")
        lstMoves.append((pthFolder, pthTarget / pthFolder.name))
    return lstMoves


def _pak_moves(objLayout: ServerLayout, pthRoot: Path, lstTaken: list[Path]) -> list[tuple[Path, Path]]:
    """Works out where content mods from a zip belong."""
    lstMoves = []
    for pthItem in pthRoot.rglob("*"):
        if pthItem.suffix.lower() not in (".pak", ".ucas", ".utoc") or any(
            pthFolder in pthItem.parents for pthFolder in lstTaken
        ):
            continue
        blnLogic = any(strPart.lower() == "logicmods" for strPart in pthItem.relative_to(pthRoot).parts)
        lstMoves.append((pthItem, objLayout.paks / ("LogicMods" if blnLogic else "~mods") / pthItem.name))
    return lstMoves


def remove(objLayout: ServerLayout, objMod: Mod) -> None:
    """Only mods this page can recognize, and never the loader or the game's own files."""
    if objMod.strKind in ("Mod loader", "Anti-cheat"):
        raise ValueError("Remove this one from the add-ons list.")
    if objMod.strPackage:
        set_enabled(objLayout, objMod.strPackage, False)
    if objMod.pthLocation.is_dir():
        shutil.rmtree(objMod.pthLocation)
        return
    for strEnding in (".pak", ".ucas", ".utoc"):
        objMod.pthLocation.with_suffix(strEnding).unlink(missing_ok=True)
