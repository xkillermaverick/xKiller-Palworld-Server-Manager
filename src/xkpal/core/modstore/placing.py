"""Works out what kind of mod a package holds and which folder of the server each file belongs in.

It only looks at names, so it works on a package that was unpacked and also on the list of files that
a website shows before anything is downloaded.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path, PurePosixPath

from ..layout import ServerLayout

UE4SS, SCHEMA = "ue4ss", "palschema"
PAK_ENDINGS = (".pak", ".ucas", ".utoc")
OFF = ".off"  # Behind the name of a content mod that is turned off, so that the game does not load it.

# The folders inside a PalSchema mod. PalSchema only looks at these names.
SCHEMA_FOLDERS = frozenset(
    [
        "appearance",
        "blueprints",
        "buildings",
        "enums",
        "helpguide",
        "items",
        "npcs",
        "pals",
        "raw",
        "resources",
        "skins",
        "spawns",
        "translations",
    ]
)
# Folders that only say where something goes, so they are no name for a mod.
_NO_NAMES = frozenset(
    [
        "mods",
        "mod",
        "ue4ss",
        "win64",
        "wingdk",
        "binaries",
        "pal",
        "palworld",
        "content",
        "paks",
        "~mods",
        "logicmods",
        "scripts",
        "dlls",
        "palschema",
        "nativemods",
        "pak",
    ]
)


class Home(StrEnum):
    """The kind of a piece, which decides where it goes. The words are the ones people see."""

    SCRIPT = "UE4SS mod"
    SCHEMA = "PalSchema mod"
    LOGIC = "Logic mod"
    CONTENT = "Content mod"
    WORKSHOP = "Workshop mod"


# What has to be on the server before a piece of this kind does anything.
NEEDS: Mapping[Home, tuple[str, ...]] = {
    Home.SCRIPT: (UE4SS,),
    Home.SCHEMA: (UE4SS, SCHEMA),
    Home.LOGIC: (UE4SS,),
}


@dataclass(frozen=True, slots=True)
class Piece:
    """One mod inside a package. Some packages hold several."""

    enmHome: Home
    strName: str


@dataclass(slots=True)
class Plan:
    """What is in a package, and where each file goes."""

    # The name inside the package, with the kind of place and the name inside that place.
    dicMoves: dict[str, tuple[Home, str]] = field(default_factory=dict)
    lstPieces: list[Piece] = field(default_factory=list)
    lstLeft: list[str] = field(default_factory=list)

    def add(self, strFile: str, enmHome: Home, strInside: str, strName: str) -> None:
        """Gives one file its place."""
        self.dicMoves[strFile] = (enmHome, strInside)
        objPiece = Piece(enmHome, strName)
        if objPiece not in self.lstPieces:
            self.lstPieces.append(objPiece)

    @property
    def needs(self) -> tuple[str, ...]:
        """The loaders this package needs, in the order they have to be installed."""
        setWanted = {strNeed for objPiece in self.lstPieces for strNeed in NEEDS.get(objPiece.enmHome, ())}
        return tuple(strNeed for strNeed in (UE4SS, SCHEMA) if strNeed in setWanted)

    @property
    def kinds(self) -> str:
        """The kinds in words, such as "UE4SS mod and Logic mod"."""
        return " and ".join(dict.fromkeys(str(objPiece.enmHome) for objPiece in self.lstPieces))


def _plain(strName: str) -> str:
    """A folder name made only of letters every system takes."""
    return re.sub(r"[^\w.\- ()&+'\[\]!]", "", strName).strip(". ")[:100] or "Mod"


def _starts(strFile: str, strFolder: str) -> bool:
    """Says if a file is inside a folder. An empty folder is the whole package."""
    return not strFolder or strFile.startswith(f"{strFolder}/")


def _rest(strFile: str, strFolder: str) -> str:
    """The name of a file as seen from a folder."""
    return strFile[len(strFolder) + 1 :] if strFolder else strFile


def _named(strFolder: str, strFallback: str) -> str:
    """The name of a mod: that of its folder, or the name of the download when the folder has none of its own."""
    strOwn = PurePosixPath(strFolder).name if strFolder else ""
    return _plain(strFallback if not strOwn or strOwn.lower() in _NO_NAMES else strOwn)


def brings_loader(itrFiles: Iterable[str]) -> str:
    """The loader that a package brings along, or nothing. Those are installed on their own, to keep them up to date."""
    for strFile in itrFiles:
        if PurePosixPath(strFile).name.lower() == "ue4ss.dll":
            return "UE4SS"
        if strFile.lower().endswith("palschema/dlls/main.dll"):
            return "PalSchema"
    return ""


def loader_of(strName: str) -> str:
    """Which loader a mod page means when it asks for something with this name, or nothing."""
    if re.search(r"ue4ss|unreal engine 4/5 scripting|shimloader", strName, re.IGNORECASE):
        return UE4SS
    return SCHEMA if re.search(r"pal ?schema", strName, re.IGNORECASE) else ""


def refuse(itrFiles: Iterable[str]) -> str:
    """Why a package without a mod in it is of no use here, in words."""
    itrFiles = list(itrFiles)
    if not itrFiles:
        return "The website does not say what is in this file."
    setEndings = {PurePosixPath(strFile).suffix.lower() for strFile in itrFiles}
    if ".sav" in setEndings:
        return "This is a saved game, not a mod. World tools can move it into your server."
    if ".exe" in setEndings or ".bat" in setEndings:
        return "This is a program of its own, not a mod for the server."
    if ".ini" in setEndings:
        return "This only holds settings. Paste them on the page World settings instead."
    return "No Palworld mod was found in that file."


def sort_out(lstFiles: list[str], strName: str, fncPackage: Callable[[str], str] | None = None) -> Plan:
    """Gives every file of a package its place.

    strName is used for a mod whose folder has no name of its own. fncPackage reads the name of a Workshop
    mod out of its Info.json, which is only possible after unpacking.
    """
    objPlan = Plan()
    lstOpen = [strFile for strFile in lstFiles if strFile and not strFile.endswith("/")]
    for fncStep in (_workshop, _schema_by_place, _scripts, _schema_by_look, _paks):
        fncStep(objPlan, lstOpen, strName, fncPackage)
        lstOpen = [strFile for strFile in lstOpen if strFile not in objPlan.dicMoves]
    objPlan.lstLeft = lstOpen
    return objPlan


def _workshop(objPlan: Plan, lstOpen: list[str], strName: str, fncPackage: Callable[[str], str] | None) -> None:
    """Mods in the form of the Steam Workshop: a folder with an Info.json and its parts beside it."""
    for strInfo in [strFile for strFile in lstOpen if PurePosixPath(strFile).name == "Info.json"]:
        strFolder = strInfo.rpartition("/")[0]
        if PurePosixPath(strFolder).name.lower() in ("dlls", "scripts"):
            continue
        setBeside = {
            _rest(strFile, strFolder).partition("/")[0].lower() for strFile in lstOpen if _starts(strFile, strFolder)
        }
        if fncPackage is None:
            strPackage = _named(strFolder, strName) if setBeside & {"scripts", "paks", "logicmods", "palschema"} else ""
        else:
            strPackage = fncPackage(strInfo)
        if not re.fullmatch(r"[\w.\- ]{1,100}", strPackage) or not strPackage.strip(". "):
            continue
        for strFile in lstOpen:
            if _starts(strFile, strFolder) and strFile not in objPlan.dicMoves:
                objPlan.add(strFile, Home.WORKSHOP, f"{strPackage}/{_rest(strFile, strFolder)}", strPackage)


def _schema_by_place(objPlan: Plan, lstOpen: list[str], strName: str, _fncPackage: object) -> None:
    """PalSchema mods whose package already has the right folders."""
    for strFile in lstOpen:
        mchPlace = re.match(r"(?:.*/)?palschema/mods/([^/]+)/(.+)", strFile, re.IGNORECASE)
        if mchPlace is not None:
            objPlan.add(strFile, Home.SCHEMA, f"{_plain(mchPlace[1])}/{mchPlace[2]}", _plain(mchPlace[1]))


def _scripts(objPlan: Plan, lstOpen: list[str], strName: str, _fncPackage: object) -> None:
    """Script mods and program mods for UE4SS: a folder with Scripts/main.lua or dlls/main.dll."""
    dicFolders: dict[str, str] = {}
    for strFile in lstOpen:
        mchMain = re.match(r"(?:(.*)/)?(?:scripts/main\.lua|dlls/main\.dll)$", strFile, re.IGNORECASE)
        if mchMain is not None:
            dicFolders.setdefault(mchMain[1] or "", _named(mchMain[1] or "", strName))
    for strFolder, strMod in sorted(dicFolders.items(), key=lambda tupItem: -len(tupItem[0])):
        for strFile in lstOpen:
            blnPak = PurePosixPath(strFile).suffix.lower() in PAK_ENDINGS
            # A script at the top of a package must not take the content mods beside it along.
            if _starts(strFile, strFolder) and strFile not in objPlan.dicMoves and (strFolder or not blnPak):
                objPlan.add(strFile, Home.SCRIPT, f"{strMod}/{_rest(strFile, strFolder)}", strMod)
    if dicFolders:
        for strFile in lstOpen:
            mchShared = re.match(r"(?:.*/)?mods/(shared/.+)", strFile, re.IGNORECASE)
            if mchShared is not None and strFile not in objPlan.dicMoves:
                objPlan.dicMoves[strFile] = (Home.SCRIPT, mchShared[1])


def _schema_by_look(objPlan: Plan, lstOpen: list[str], strName: str, _fncPackage: object) -> None:
    """PalSchema mods that are told by the names of the folders inside them."""
    dicFolders: dict[str, str] = {}
    for strFile in lstOpen:
        if PurePosixPath(strFile).suffix.lower() not in (".json", ".jsonc"):
            continue
        lstParts = strFile.split("/")
        for intIndex, strPart in enumerate(lstParts[:-1]):
            if strPart.lower() in SCHEMA_FOLDERS:
                strFolder = "/".join(lstParts[:intIndex])
                dicFolders.setdefault(strFolder, _named(strFolder, strName))
                break
    for strFolder, strMod in sorted(dicFolders.items(), key=lambda tupItem: -len(tupItem[0])):
        for strFile in lstOpen:
            strRest = _rest(strFile, strFolder)
            blnPart = strRest.partition("/")[0].lower() in SCHEMA_FOLDERS or strRest.lower() == "metadata.json"
            if _starts(strFile, strFolder) and blnPart and strFile not in objPlan.dicMoves:
                objPlan.add(strFile, Home.SCHEMA, f"{strMod}/{strRest}", strMod)


def _paks(objPlan: Plan, lstOpen: list[str], strName: str, _fncPackage: object) -> None:
    """Content mods, which are files that the game reads by itself."""
    setLogic: set[tuple[str, str]] = set()
    for strFile in lstOpen:
        pthFile = PurePosixPath(strFile)
        if pthFile.suffix.lower() not in PAK_ENDINGS:
            continue
        lstFolders = [strPart.lower() for strPart in pthFile.parts[:-1]]
        # Thunderstore keeps logic mods in a folder that is only called "pak".
        blnLogic = "logicmods" in lstFolders or lstFolders[:1] == ["pak"]
        objPlan.add(strFile, Home.LOGIC if blnLogic else Home.CONTENT, pthFile.name, pthFile.stem)
        if blnLogic:
            setLogic.add((str(pthFile.parent), pthFile.stem))
    # The settings and the picture of a logic mod have the same name as the mod.
    for strFile in lstOpen:
        pthFile = PurePosixPath(strFile)
        if strFile not in objPlan.dicMoves and (str(pthFile.parent), pthFile.name.partition(".")[0]) in setLogic:
            objPlan.dicMoves[strFile] = (Home.LOGIC, pthFile.name)


# Where the places are


def script_folder(objLayout: ServerLayout) -> Path | None:
    """The folder for script mods, or nothing when UE4SS is missing."""
    for pthLoader in (
        objLayout.binaries / "ue4ss" / "UE4SS.dll",
        objLayout.binaries / "UE4SS.dll",
        objLayout.mods / "NativeMods" / "UE4SS" / "UE4SS.dll",
    ):
        if pthLoader.is_file():
            return pthLoader.parent / "Mods"
    return None


def schema_folder(objLayout: ServerLayout) -> Path | None:
    """The folder of PalSchema, or nothing when it is missing."""
    pthScripts = script_folder(objLayout)
    pthSchema = pthScripts / "PalSchema" if pthScripts is not None else None
    return pthSchema if pthSchema is not None and (pthSchema / "dlls" / "main.dll").is_file() else None


def missing(objLayout: ServerLayout, objPlan: Plan) -> tuple[str, ...]:
    """The loaders a package needs that are not on this server."""
    dicThere = {UE4SS: script_folder(objLayout), SCHEMA: schema_folder(objLayout)}
    return tuple(strNeed for strNeed in objPlan.needs if dicThere[strNeed] is None)


def folder(objLayout: ServerLayout, enmHome: Home) -> Path:
    """The folder that pieces of one kind belong in."""
    if enmHome is Home.WORKSHOP:
        return objLayout.mods / "Workshop"
    if enmHome is Home.CONTENT:
        return objLayout.paks / "~mods"
    if enmHome is Home.LOGIC:
        return objLayout.paks / "LogicMods"
    pthFound = script_folder(objLayout) if enmHome is Home.SCRIPT else schema_folder(objLayout)
    if pthFound is None:
        raise ValueError(f"This is a {enmHome}, which needs {'UE4SS' if enmHome is Home.SCRIPT else 'PalSchema'} first.")
    return pthFound / "mods" if enmHome is Home.SCHEMA else pthFound


def as_it_is(pthFile: Path) -> Path:
    """Where a file is now: at its place, or beside it while its mod is turned off."""
    if pthFile.exists():
        return pthFile
    pthBeside = pthFile.with_name(pthFile.name + OFF)
    if pthBeside.exists():
        return pthBeside
    lstParts = list(pthFile.parts)
    for intIndex in range(len(lstParts) - 1, 0, -1):
        if lstParts[intIndex] == "mods" and lstParts[intIndex - 1] == "PalSchema":
            lstParts[intIndex] = "mods-off"
            if Path(*lstParts[: intIndex + 2]).is_dir():
                return Path(*lstParts)
    return pthFile
