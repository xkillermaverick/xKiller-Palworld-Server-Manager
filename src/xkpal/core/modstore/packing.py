"""Packs a mod the way its maker would, so that another server can take it in like any other download."""

from __future__ import annotations

import zipfile
from pathlib import Path, PurePosixPath

from .. import mods
from ..layout import ServerLayout
from .placing import OFF, PAK_ENDINGS, Home, as_it_is
from .shown import Shown

# The folder a piece stands in inside the package. That is how the other side knows what kind it is.
_PLACES = {Home.SCRIPT: "Mods/", Home.SCHEMA: "PalSchema/mods/", Home.LOGIC: "LogicMods/"}
_SHARED = "/Mods/shared/"


def can_go(objShown: Shown) -> bool:
    """Says if this is a mod somebody chose. Loaders are add-ons, which each server installs and updates itself."""
    return all(objMod.can_switch and objMod.strKind != mods.OWN for objMod in objShown.tupMods)


def parts(objShown: Shown) -> list[str]:
    """What is in the package, in words that are the same on every server."""
    return sorted(f"{objMod.strKind}/{objMod.strPackage or objMod.strName}".casefold() for objMod in objShown.tupMods)


def files(objLayout: ServerLayout, objShown: Shown) -> dict[str, Path]:
    """Every file of a mod, by its name inside the package. Turned off or on makes no difference."""
    dicFiles: dict[str, Path] = {}
    for objMod in objShown.tupMods:
        pthMod, strPlace = objMod.pthLocation, _PLACES.get(Home(objMod.strKind), "")
        if pthMod.is_dir():
            for pthFile in sorted(pthMod.rglob("*")):
                strInside = pthFile.relative_to(pthMod).as_posix()
                if pthFile.is_file() and strInside != "enabled.txt":
                    dicFiles[f"{strPlace}{pthMod.name}/{strInside}"] = pthFile
            continue
        strStem = Path(pthMod.name.removesuffix(OFF)).stem
        for pthFile in sorted(pthMod.parent.iterdir()):
            strName = pthFile.name.removesuffix(OFF)
            # The settings and the picture of a logic mod have the same name as the mod.
            blnBeside = objMod.strKind == Home.LOGIC and strName.partition(".")[0] == strStem
            if pthFile.is_file() and (blnBeside or strName in {strStem + strEnding for strEnding in PAK_ENDINGS}):
                dicFiles[strPlace + strName] = pthFile
    for strFile in objShown.objKept.lstFiles if objShown.objKept is not None else ():
        if _SHARED in strFile and (pthFile := as_it_is(objLayout.pthRoot / strFile)).is_file():
            dicFiles[_SHARED[1:] + strFile.partition(_SHARED)[2]] = pthFile
    return dicFiles


def size(objLayout: ServerLayout, objShown: Shown) -> int:
    """How large it is. Without a version number that is how two of them are compared."""
    return sum(pthFile.stat().st_size for pthFile in files(objLayout, objShown).values())


def pack(objLayout: ServerLayout, objShown: Shown, pthTarget: Path) -> Path:
    """Writes the package. Mods are packed tightly already, so it only puts the files together."""
    dicFiles = files(objLayout, objShown)
    if not dicFiles:
        raise ValueError("That mod is not there any more.")
    pthTarget.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(pthTarget, "w", zipfile.ZIP_STORED, strict_timestamps=False) as filPackage:
        for strInside, pthFile in dicFiles.items():
            filPackage.write(pthFile, str(PurePosixPath(strInside)))
    return pthTarget
