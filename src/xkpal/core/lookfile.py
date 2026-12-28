"""The whole look in one file: colors, shapes, background, and what is where.

Such a file ends in .xktheme and is a packed folder with `theme.json` and, when there is one, the picture or video of the
background. It can be kept as a backup or given to somebody else. Files from others go through the airlock first, and
the user decides which parts of one to use. The look from before is kept, so one step leads back.
"""

from __future__ import annotations

import json
import shutil
import zipfile
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import arrangement, colors, skin, themefile
from .airlock import AirlockError, gate, parcels
from .files import PRIVATE, read_json, replace_with_retry, write_json
from .themefile import MAIN, MEDIA, MEDIA_ENDINGS, ThemeError, ThemeFile

if TYPE_CHECKING:
    from .colors import Palette
    from .settings.app import InterfaceSettings

ENDING = ".xktheme"
MOST_BYTES = 512 * 1024 * 1024
LIMITS = parcels.Limits(4, MOST_BYTES)

# The parts of a look that can be taken over on their own, with the groups of the file each one stands for.
COLORS, SHAPES, BACKGROUND, ARRANGEMENT = "colors", "shapes", "background", "arrangement"
PARTS = {
    COLORS: ("Colors", ("light", "dark")),
    SHAPES: ("Shapes", (skin.SHAPE, skin.SEE)),
    BACKGROUND: ("Background", (skin.BACK,)),
    ARRANGEMENT: ("Pages and cards", (ARRANGEMENT,)),
}
# What belongs to the look in the settings. All of it goes back when the user undoes a change.
LOOK = (
    *("strTheme", "strThemeFile", "strAccent", "strLandscape", "strPicture", "dicLook"),
    *("lstPages", "lstPagesAway", "dicPageNames", "lstCards", "lstCardsAway"),
)


@dataclass(slots=True)
class Incoming:
    """A look that waits in the closed folder until the user says what to do with it."""

    objTheme: ThemeFile
    pthFolder: Path
    # What the file says, with only what is known in it.
    dicRow: dict[str, Any]
    lstDone: list[str] = field(default_factory=list)

    @property
    def parts(self) -> list[str]:
        """Which parts of a look are in it."""
        return [
            strPart
            for strPart, (_strName, tupGroups) in PARTS.items()
            if any(self.dicRow.get(strOne) for strOne in tupGroups)
        ]


def _known(strName: str) -> bool:
    """Says if a file belongs to a look."""
    return strName == MAIN or strName in {MEDIA + strEnding for strEnding in MEDIA_ENDINGS}


def open_look(
    pthSource: Path, pthFolder: Path, *, blnRedraw: bool = True, fncInspect: Callable[[Path], None] | None = None
) -> Incoming:
    """Checks a look or a single theme file in the closed folder. Nothing of the app has changed after this.

    `fncInspect` shows the file to the user's virus scanners, and does not come back when one of them warns.
    """
    pthCopy = gate.bring(pthSource, pthFolder, MOST_BYTES)
    if fncInspect is not None:
        fncInspect(pthCopy)
    pthInside, lstDone = pthFolder / "look", []
    pthInside.mkdir(PRIVATE)
    pthMedia: Path | None = None
    if zipfile.is_zipfile(pthCopy):
        pthMedia = _unpack(pthCopy, pthInside)
        varRow = gate.words((pthInside / MAIN).read_bytes(), themefile.MOST_BYTES)
    else:
        # Read by the theme file itself, which names the line with a mistake.
        themefile.parse(pthCopy.read_bytes()[: themefile.MOST_BYTES + 1], pthSource.stem)
        varRow = gate.words(pthCopy.read_bytes(), themefile.MOST_BYTES)
    themefile.parse(json.dumps(varRow).encode(), pthSource.stem)
    tupKnown = ("format", "name", "by", *(strGroup for _strName, tupGroups in PARTS.values() for strGroup in tupGroups))
    dicRow = {strKey: varRow[strKey] for strKey in tupKnown if strKey in varRow}
    if skin.BACK in dicRow:
        dicRow[skin.BACK].pop("file", None)
    if pthMedia is not None:
        objChecked = gate.picture_or_film(pthMedia, blnRedraw=blnRedraw)
        lstDone = objChecked.lstDone
        # The first bytes decided what it is, so its name follows them.
        pthMedia.rename(pthInside / (MEDIA + objChecked.strEnding))
        dicRow.setdefault(skin.BACK, {})["file"] = MEDIA + objChecked.strEnding
    if ARRANGEMENT in dicRow:
        dicRow[ARRANGEMENT] = arrangement.checked(dicRow[ARRANGEMENT])
    write_json(pthInside / MAIN, dicRow)
    # The name of the closed folder means nothing, so the file lends its own.
    objTheme = themefile.parse((pthInside / MAIN).read_bytes(), pthSource.stem, pthFolder=pthInside)
    return Incoming(objTheme, pthInside, dicRow, lstDone)


def _unpack(pthPacked: Path, pthInside: Path) -> Path | None:
    """Unpacks a look, and gives the place of its picture or video."""
    try:
        with zipfile.ZipFile(pthPacked) as filAll:
            dicInside = parcels.contents(filAll, LIMITS, _known)
            if MAIN not in dicInside or dicInside[MAIN].file_size > themefile.MOST_BYTES:
                raise ThemeError("This is not a theme file.")
            for strName, objOne in dicInside.items():
                parcels.take_out(filAll, objOne, pthInside / strName)
    except (zipfile.BadZipFile, NotImplementedError, EOFError, RuntimeError) as excError:
        raise AirlockError("This file is damaged.") from excError
    lstMedia = [strName for strName in dicInside if strName != MAIN]
    if len(lstMedia) > 1:
        raise AirlockError("There are too many files in this one.")
    return pthInside / lstMedia[0] if lstMedia else None


def keep(objIncoming: Incoming, setWanted: Collection[str], pthThemes: Path) -> ThemeFile:
    """Puts the wanted parts of a look to the other themes. One with the same name is replaced."""
    dicRow = dict(objIncoming.dicRow)
    for strPart, (_strName, tupGroups) in PARTS.items():
        if strPart not in setWanted:
            for strGroup in tupGroups:
                dicRow.pop(strGroup, None)
    strId = themefile.file_name(objIncoming.objTheme.strName)
    pthHome, pthNew = pthThemes / strId, pthThemes / f".{strId}-new"
    shutil.rmtree(pthNew, ignore_errors=True)
    pthNew.mkdir(PRIVATE, parents=True)
    write_json(pthNew / MAIN, {**dicRow, "format": themefile.FORMAT})
    if (strFile := dicRow.get(skin.BACK, {}).get("file")) is not None:
        shutil.copyfile(objIncoming.pthFolder / strFile, pthNew / strFile)
    themefile.remove(strId, pthThemes)
    replace_with_retry(pthNew, pthHome)
    return themefile.read(pthHome / MAIN)


# Using one


def use(objInterface: InterfaceSettings, objTheme: ThemeFile | None, setWanted: Collection[str]) -> None:
    """Wears a theme. What the user changed by hand before gives way where the theme has something to say."""
    objInterface.strThemeFile = objTheme.strId if objTheme is not None else ""
    if objTheme is None or COLORS in setWanted:
        objInterface.strAccent = colors.THEME if objTheme is not None else "blue"
    dicSaid = objTheme.dicSkin if objTheme is not None else {}
    objInterface.dicLook = {strKey: varOne for strKey, varOne in objInterface.dicLook.items() if strKey not in dicSaid}
    if BACKGROUND in setWanted and objTheme is not None and (objTheme.pthMedia or "background.scene" in dicSaid):
        objInterface.strLandscape = skin.FROM_THEME
    elif objInterface.strLandscape == skin.FROM_THEME:
        objInterface.strLandscape = "hills"
    if ARRANGEMENT in setWanted and objTheme is not None and objTheme.dicArrangement:
        arrangement.use(objInterface, objTheme.dicArrangement)


def remember(objInterface: InterfaceSettings, pthFile: Path) -> None:
    """Writes the look of now down, before it changes."""
    write_json(pthFile, {strName: getattr(objInterface, strName) for strName in LOOK})


def back(objInterface: InterfaceSettings, pthFile: Path) -> bool:
    """Goes back to the look that was written down. What is there now is written down instead, so this can be undone."""
    varBefore = read_json(pthFile)
    dicNow = {strName: getattr(objInterface, strName) for strName in LOOK}
    if not isinstance(varBefore, dict) or any(
        type(varBefore.get(strName)) is not type(varNow) for strName, varNow in dicNow.items()
    ):
        return False
    for strName in LOOK:
        setattr(objInterface, strName, varBefore[strName])
    objInterface.dicLook = skin.checked(objInterface.dicLook)
    write_json(pthFile, dicNow)
    return True


# Saving one


def palettes(objInterface: InterfaceSettings, objFile: ThemeFile | None) -> tuple[Palette, Palette]:
    """The colors for light and for dark the way the user has them now."""
    strAccent = objInterface.strAccent
    objLight, objDark = (colors.look(blnDark, strAccent, objFile) for blnDark in (False, True))
    if objFile is not None and objFile.only:
        # The look it does not have comes from the standard colors.
        objLight = objLight if objFile.objLight else colors.look(False, objDark.accent)
        objDark = objDark if objFile.objDark else colors.look(True, objLight.accent)
    return objLight, objDark


def row(objInterface: InterfaceSettings, objFile: ThemeFile | None, strName: str, strBy: str) -> dict[str, Any]:
    """The look of now as it stands in a file."""
    objLight, objDark = palettes(objInterface, objFile)
    objSkin = skin.worn(objInterface, objFile)
    dicSkin = (objFile.dicSkin if objFile is not None else {}) | skin.checked(objInterface.dicLook)
    dicSkin |= {"background.kind": objSkin.strKind, "background.scene": objSkin.strScene}
    dicRow: dict[str, Any] = {"format": themefile.FORMAT, "name": strName, "by": strBy}
    dicRow |= {"light": themefile.color_row(objLight), "dark": themefile.color_row(objDark)}
    for strKey, varValue in dicSkin.items():
        strGroup, _, strOne = strKey.partition(".")
        dicRow.setdefault(strGroup, {})[strOne] = varValue
    return dicRow | {ARRANGEMENT: arrangement.row(objInterface)}


def save(objInterface: InterfaceSettings, pthThemes: Path, pthTarget: Path, strName: str, strBy: str, pthWork: Path) -> Path:
    """Writes the whole look of now into one file.

    The picture or video goes through the airlock on the way out as well, so nobody gives away where it was taken.
    """
    objFile = themefile.find(objInterface.strThemeFile, pthThemes)
    dicRow = row(objInterface, objFile, strName, strBy)
    pthMedia = skin.worn(objInterface, objFile).pthFile
    with gate.closed(pthWork) as pthFolder:
        pthPacked = pthFolder / "packed"
        with zipfile.ZipFile(pthPacked, "w", zipfile.ZIP_STORED) as filAll:
            if pthMedia is not None and dicRow[skin.BACK]["kind"] == "file":
                objChecked = gate.picture_or_film(gate.bring(pthMedia, pthFolder, MOST_BYTES), blnRedraw=False)
                dicRow[skin.BACK]["file"] = MEDIA + objChecked.strEnding
                filAll.write(objChecked.pthFile, MEDIA + objChecked.strEnding)
            strWords = json.dumps(dicRow, ensure_ascii=False, indent=2)
            filAll.writestr(MAIN, strWords, zipfile.ZIP_DEFLATED)
        shutil.copyfile(pthPacked, pthTarget)
    return pthTarget


def take_background(pthSource: Path, pthOwn: Path, *, blnRedraw: bool = True) -> Path:
    """Checks the user's own picture or video, and keeps the clean copy. The one from before is deleted."""
    pthOwn.mkdir(PRIVATE, parents=True, exist_ok=True)
    with gate.closed(pthOwn) as pthFolder:
        objChecked = gate.picture_or_film(gate.bring(pthSource, pthFolder, gate.MOST_FILM), blnRedraw=blnRedraw)
        # A name of its own each time, so nothing shows the one from before by mistake.
        pthNew = pthOwn / f"{objChecked.pthFile.name}{objChecked.strEnding}"
        objChecked.pthFile.replace(pthNew)
    for pthOld in pthOwn.iterdir():
        if pthOld.is_file() and pthOld != pthNew:
            pthOld.unlink(missing_ok=True)
    return pthNew
