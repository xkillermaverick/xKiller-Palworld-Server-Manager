"""Finds the mods of a server and turns them on and off."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import ini
from .files import write_atomic
from .layout import ServerLayout
from .modstore.placing import OFF, PAK_ENDINGS, Home

SECTION = "[PalModSettings]"
_BASE_PAKS = ("pal-windows", "pal-linux", "pal-windowsserver", "pal-linuxserver", "global")


# The small mods that UE4SS brings along. Nobody chose them, so they are told apart.
OWN = "Part of UE4SS"
_LOADERS_OWN = {
    *("actordumpermod", "bpml_genericfunctions", "bpmodloadermod", "cheatmanagerenablermod", "consolecommandsmod"),
    *("consoleenablermod", "keybinds", "linetracemod", "splitscreenmod", "jsbluaprofilermod"),
}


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
        """Says if this mod can be turned on and off. Loaders and anti-cheats are add-ons, which are installed or not."""
        return self.strKind not in ("Mod loader", "Anti-cheat")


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
                    strKind=Home.WORKSHOP,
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
            lstFound += _schema(pthScript.parent / "Mods" / "PalSchema")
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
        strKind = "Mod loader" if pthEntry.name == "PalSchema" else Home.SCRIPT
        if pthEntry.name.lower() in _LOADERS_OWN:
            strKind = OWN
        lstFound.append(Mod(pthEntry.name, strKind, pthEntry, blnEnabled))
    return lstFound


def _schema(pthFolder: Path) -> list[Mod]:
    """Finds the mods of PalSchema. The ones that are off were moved to a folder beside the others."""
    return [
        Mod(pthEntry.name, Home.SCHEMA, pthEntry, blnOn)
        for strPlace, blnOn in (("mods", True), ("mods-off", False))
        for pthEntry in sorted((pthFolder / strPlace).glob("*"))
        if pthEntry.is_dir()
    ]


def _paks(objLayout: ServerLayout) -> list[Mod]:
    """Finds content mods and leaves the game's own files out."""
    lstFound = []
    for pthPak in sorted([*objLayout.paks.rglob("*.pak"), *objLayout.paks.rglob(f"*.pak{OFF}")]):
        if pthPak.parent == objLayout.paks and pthPak.stem.lower().startswith(_BASE_PAKS):
            continue
        if "~WorkshopMods" in pthPak.parts:
            continue
        strKind = Home.LOGIC if "LogicMods" in pthPak.parts else Home.CONTENT
        blnOn = not pthPak.name.endswith(OFF)
        lstFound.append(Mod(Path(pthPak.name.removesuffix(OFF)).stem, strKind, pthPak, blnOn))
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


def switch(objLayout: ServerLayout, objMod: Mod, blnEnabled: bool) -> None:
    """Turns one mod on or off, in the way its kind wants it. Nothing is deleted."""
    if objMod.strPackage:
        set_enabled(objLayout, objMod.strPackage, blnEnabled)
    elif objMod.strKind in (Home.SCRIPT, OWN):
        _switch_script(objMod.pthLocation, blnEnabled)
    elif objMod.strKind == Home.SCHEMA:
        pthTarget = objMod.pthLocation.parent.with_name("mods" if blnEnabled else "mods-off") / objMod.strName
        pthTarget.parent.mkdir(exist_ok=True)
        _rename(objMod.pthLocation, pthTarget)
    elif objMod.can_switch:
        strPak = objMod.pthLocation.name.removesuffix(OFF)
        for strEnding in PAK_ENDINGS:
            pthOn = objMod.pthLocation.with_name(Path(strPak).stem + strEnding)
            pthOff = pthOn.with_name(pthOn.name + OFF)
            pthFrom, pthTo = (pthOff, pthOn) if blnEnabled else (pthOn, pthOff)
            if pthFrom.exists():
                _rename(pthFrom, pthTo)
    else:
        raise ValueError("This one cannot be turned off here.")


def _rename(pthFrom: Path, pthTo: Path) -> None:
    """Moves a mod aside or back. On Windows that is not possible while the server uses it."""
    try:
        pthFrom.rename(pthTo)
    except PermissionError as excError:
        raise ValueError("The server is using this mod. Stop the server first.") from excError


def _switch_script(pthMod: Path, blnEnabled: bool) -> None:
    """Script mods are on when a file named enabled.txt is there, or when the list of UE4SS says so."""
    if blnEnabled:
        (pthMod / "enabled.txt").touch()
        return
    (pthMod / "enabled.txt").unlink(missing_ok=True)
    pthList = pthMod.parent / "mods.txt"
    try:
        strText = pthList.read_text(encoding="utf-8-sig")
    except OSError:
        return
    strFresh = re.sub(rf"(?im)^(\s*{re.escape(pthMod.name)}\s*:\s*)1\b", r"\g<1>0", strText)
    if strFresh != strText:
        write_atomic(pthList, strFresh.encode("utf-8"))


def remove(objLayout: ServerLayout, objMod: Mod) -> None:
    """Deletes a mod that somebody else put there, but never a loader or the game's own files."""
    if objMod.strKind in ("Mod loader", "Anti-cheat"):
        raise ValueError("Remove this one from the add-ons list.")
    if objMod.strPackage:
        set_enabled(objLayout, objMod.strPackage, False)
    if objMod.pthLocation.is_dir():
        shutil.rmtree(objMod.pthLocation)
        return
    pthPak = objMod.pthLocation.with_name(objMod.pthLocation.name.removesuffix(OFF))
    for strEnding in PAK_ENDINGS:
        for strEnd in ("", OFF):
            pthPak.with_name(pthPak.stem + strEnding + strEnd).unlink(missing_ok=True)
