"""Theme files: colors for the app and its site that anybody can write in a text editor.

A theme file is a small JSON file. It can only hold colors such as #1E2230 and the words that name it, never a font, a
picture, an address or a piece of a style sheet. That way a file from a stranger can look odd, but do nothing.
How to write one is explained in docs/themes.md.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import colors
from .colors import DARK, LIGHT, Palette
from .files import write_atomic, write_json
from .language import Name
from .paths import asset

FORMAT = 1
ENDING = ".json"
# A theme has a few dozen short lines. Anything much larger is something else.
MOST_BYTES = 64 * 1024
LONGEST_NAME = 40
# How the site says that it wants the standard colors although the app uses a theme file.
NONE = "none"


class ThemeError(ValueError):
    """A theme file that cannot be used. The words say what to change in it."""


@dataclass(frozen=True, slots=True)
class ThemeFile:
    """One theme with a look for light, for dark, or for both."""

    # The name of the file without its ending, which is what the settings remember.
    strId: str
    strName: str
    strBy: str
    objLight: Palette | None
    objDark: Palette | None
    # Came with the app, so it cannot be removed.
    blnOurs: bool = False

    @property
    def only(self) -> str:
        """ "dark" or "light" when the theme has nothing but that. Empty when it has both."""
        return "" if self.objLight and self.objDark else "dark" if self.objDark else "light"

    def look(self, blnDark: bool) -> Palette:
        """The colors for dark or light. A theme with one look uses that for both."""
        objFirst, objSecond = (self.objDark, self.objLight) if blnDark else (self.objLight, self.objDark)
        return objFirst or objSecond or (DARK if blnDark else LIGHT)


def _look(varRow: Any, strWhich: str) -> Palette:
    """Checks one look of a theme file, and fills in what it leaves out."""
    if not isinstance(varRow, dict):
        raise ThemeError(f"The group {strWhich} has to hold colors.")
    dicGiven, dicPictures = dict(varRow), varRow.get("pictures", {})
    dicGiven.pop("pictures", None)
    if not isinstance(dicPictures, dict):
        raise ThemeError("The group pictures has to hold colors.")
    for dicRow, tupKnown in ((dicGiven, colors.NAMES), (dicPictures, tuple(colors.SYSTEM))):
        for strName, varColor in dicRow.items():
            if strName not in tupKnown:
                raise ThemeError(f"There is no color called {Name(strName[:40])}.")
            if not colors.is_color(varColor):
                raise ThemeError(f"The color {strName} has to look like #1E2230.")
    for strName in colors.NEEDED:
        if strName not in dicGiven:
            raise ThemeError(f"The color {strName} is missing under {strWhich}.")
    objLook = colors.completed(dicGiven, dicPictures)
    if objLook.dark != (strWhich == "dark"):
        raise ThemeError(
            "Under dark the text has to be lighter than the window."
            if strWhich == "dark"
            else "Under light the text has to be darker than the window."
        )
    return objLook


def _words(varText: Any) -> str:
    """A name from a file, short and on one line."""
    return Name(" ".join("".join(filter(str.isprintable, str(varText or ""))).split())[:LONGEST_NAME])


def parse(bytData: bytes, strId: str, *, blnOurs: bool = False) -> ThemeFile:
    """Reads a theme. Raises ThemeError with words that help to put it right."""
    if len(bytData) > MOST_BYTES:
        raise ThemeError("This file is too large for a theme.")
    try:
        varRow = json.loads(bytData.decode("utf-8-sig"))
    except json.JSONDecodeError as excError:
        raise ThemeError(f"There is a mistake in line {excError.lineno} of the theme file.") from excError
    except (ValueError, RecursionError) as excError:
        raise ThemeError("This is not a theme file.") from excError
    if not isinstance(varRow, dict) or not ("light" in varRow or "dark" in varRow):
        raise ThemeError("This is not a theme file. It needs colors under light, under dark or under both.")
    if varRow.get("format", FORMAT) != FORMAT:
        raise ThemeError("This theme file was made for a newer version of the app.")
    strName = _words(varRow.get("name")) or Name(strId)
    return ThemeFile(
        strId=strId,
        # The names of the app's own themes are ordinary words, so they are translated.
        strName=str.__str__(strName) if blnOurs else strName,
        strBy=_words(varRow.get("by")),
        objLight=_look(varRow["light"], "light") if "light" in varRow else None,
        objDark=_look(varRow["dark"], "dark") if "dark" in varRow else None,
        blnOurs=blnOurs,
    )


def read(pthFile: Path, *, blnOurs: bool = False) -> ThemeFile:
    """Reads a theme from a file."""
    try:
        with pthFile.open("rb") as filTheme:
            bytData = filTheme.read(MOST_BYTES + 1)
    except OSError as excError:
        raise ThemeError(f"The theme file could not be read: {excError.strerror or excError}") from excError
    return parse(bytData, pthFile.stem, blnOurs=blnOurs)


def available(pthOwn: Path) -> tuple[list[ThemeFile], dict[str, str]]:
    """Every theme that can be used, those of the app first, and what is wrong with the files that cannot.

    An own file with the name of one of the app's takes its place, so a ready theme can be changed by copying it.
    """
    dicThemes: dict[str, ThemeFile] = {}
    dicWrong: dict[str, str] = {}
    for pthFolder, blnOurs in ((asset("themes"), True), (pthOwn, False)):
        for pthFile in sorted(pthFolder.glob("*" + ENDING), key=lambda pthOne: pthOne.name.casefold()):
            try:
                dicThemes[pthFile.stem] = read(pthFile, blnOurs=blnOurs)
            except ThemeError as excError:
                dicWrong[Name(pthFile.name)] = str(excError)
    return list(dicThemes.values()), dicWrong


def find(strId: str, pthOwn: Path) -> ThemeFile | None:
    """The theme with this name. None for the standard colors, and also when the file is gone or damaged."""
    if not strId or strId == NONE or strId != Path(strId).name:
        return None
    for pthFolder, blnOurs in ((pthOwn, False), (asset("themes"), True)):
        try:
            return read(pthFolder / (strId + ENDING), blnOurs=blnOurs)
        except ThemeError:
            continue
    return None


def add(pthSource: Path, pthOwn: Path) -> ThemeFile:
    """Checks a theme file and copies it to the others. One with the same name is replaced."""
    objTheme = read(pthSource)
    strId = _file_name(objTheme.strName)
    write_atomic(pthOwn / (strId + ENDING), pthSource.read_bytes()[:MOST_BYTES])
    return read(pthOwn / (strId + ENDING))


def make(strName: str, objLight: Palette, objDark: Palette, pthOwn: Path) -> Path:
    """Writes a new theme file with every color in it, ready to be changed by hand."""
    strFile = strNew = _file_name(strName)
    intCount = 1
    while (pthOwn / (strNew + ENDING)).exists():
        intCount += 1
        strNew = f"{strFile} {intCount}"
    pthFile = pthOwn / (strNew + ENDING)
    dicRow = {"format": FORMAT, "name": strNew, "by": "", "light": _row(objLight), "dark": _row(objDark)}
    write_json(pthFile, dicRow)
    return pthFile


def remove(strId: str, pthOwn: Path) -> None:
    """Deletes a theme file that was added. The ones of the app stay."""
    if strId == Path(strId).name:
        (pthOwn / (strId + ENDING)).unlink(missing_ok=True)


def _row(objLook: Palette) -> dict[str, Any]:
    """The colors of one look as they stand in a file."""
    dicRow: dict[str, Any] = {strName: getattr(objLook, strName) for strName in colors.NAMES}
    dicRow["pictures"] = {strName: colors.picture_color(objLook, strName) for strName in colors.SYSTEM}
    return dicRow


def _file_name(strName: str) -> str:
    """A name for the file that every system takes."""
    strPlain = re.sub(r"[^\w\- ]", "", strName).strip()[:LONGEST_NAME]
    # Windows keeps a few short names for itself, and the site has a word of its own.
    return f"{strPlain or 'theme'} colors" if re.fullmatch(r"(?i)|con|prn|aux|nul|com\d|lpt\d|none", strPlain) else strPlain


def style_sheet(objLight: Palette, objDark: Palette, strOnly: str = "") -> str:
    """The colors as the variables of the site's style sheet, for a device in light and in dark."""

    def block(objLook: Palette) -> str:
        """The variables for one look."""
        dicValues = {strName.replace("_", "-"): getattr(objLook, strName) for strName in colors.NAMES}
        # The site writes real words in this color, not just what cannot be used.
        dicValues["faint"] = colors.readable(objLook.faint, objLook.panel, 3.4)
        dicValues |= {strName: colors.picture_color(objLook, strName) for strName in colors.SYSTEM}
        return " ".join(f"--{strName}: {strColor};" for strName, strColor in dicValues.items())

    if strOnly:
        return f":root {{ color-scheme: {strOnly}; {block(objDark if strOnly == 'dark' else objLight)} }}\n"
    strDark = block(objDark)
    return (
        f":root {{ color-scheme: light dark; {block(objLight)} }}\n"
        f"@media (prefers-color-scheme: dark) {{ :root:not([data-look=light]) {{ {strDark} }} }}\n"
        # A visitor who chose light or dark by hand gets that, whatever the device says.
        f":root[data-look=light] {{ color-scheme: light; }}\n:root[data-look=dark] {{ color-scheme: dark; {strDark} }}\n"
    )
