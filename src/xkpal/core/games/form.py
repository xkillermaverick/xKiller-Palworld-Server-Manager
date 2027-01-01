"""The settings of a game in the form that the app's own settings pages know.

The pages keep a value as a text of their own, so every one is carried over and back. The ports and the most players come
first. They belong to the server and not to the game, but people look for them in the same place.
"""

from __future__ import annotations

import contextlib
import json

from ..catalog import Setting, Type, to_python
from . import words
from .catalog import MOST, Field, Game

OWN = "$own"
_FAR = 2_000_000_000
# What is counted in these is no whole number, even when it usually is 1.
_RATES = frozenset(("x", "multiplier", "modifier"))


def _is_number(strIs: str) -> bool:
    """Says if a text is a number that fits into the field for one. That has four places behind the point."""
    with contextlib.suppress(ValueError):
        return abs(float(strIs)) < _FAR and len(strIs.partition(".")[2]) <= 4
    return False


def _whole(strIs: str) -> bool:
    """Says if a text is a whole number."""
    return strIs.strip().lstrip("-").isdecimal()


def kind_of(objField: Field, strNow: str) -> Type:
    """Which control fits a setting, with the value it has now."""
    match objField.strKind:
        case "yes":
            return Type.BOOL
        case "choice":
            return Type.CHOICE
        case "secret":
            return Type.SECRET
        case "number" if _is_number(objField.strDefault) and _is_number(strNow):
            blnWhole = _whole(objField.strDefault) and _whole(strNow) and objField.strUnit not in _RATES
            blnWhole = blnWhole and all(
                dblOne is None or dblOne.is_integer() for dblOne in (objField.dblLow, objField.dblHigh)
            )
            return Type.INT if blnWhole else Type.RATE
        case "list" | "long" if not strNow.lstrip().startswith(("[", "{")) and (
            objField.strKind == "list" or "\n" in f"{strNow}{objField.strDefault}"
        ):
            return Type.LINES
    return Type.ANY


def raw_of(objField: Field, enmKind: Type, strIs: str) -> str:
    """A value of the game as the page keeps it."""
    if enmKind is Type.BOOL:
        return str(objField.yes(strIs))
    if enmKind is Type.CHOICE:
        # The values of a game can have any sign in them, so the page only knows their place in the list.
        return next((str(intAt) for intAt, (strOne, _strName) in enumerate(objField.tupChoices) if strOne == strIs), "own")
    if enmKind is Type.LINES:
        return json.dumps([strLine for strLine in strIs.split("\n") if strLine.strip()], ensure_ascii=False)
    if enmKind is Type.ANY:
        return json.dumps(strIs, ensure_ascii=False)
    return f'"{strIs}"' if enmKind is Type.SECRET else strIs


def back(objField: Field, objSetting: Setting, strRaw: str) -> str:
    """What the page keeps, as a value of the game."""
    varIs = to_python(objSetting, strRaw)
    match objSetting.enmType:
        case Type.BOOL:
            return objField.on if varIs else objField.off
        case Type.CHOICE:
            strAt = str(varIs)
            return objField.tupChoices[int(strAt)][0] if strAt.isdecimal() else ""
        case Type.LINES:
            return "\n".join(varIs)  # type: ignore[arg-type]
        case Type.RATE:
            return f"{varIs:.6f}".rstrip("0").rstrip(".")
    return str(varIs)


def groups(objGame: Game) -> list[tuple[str, str]]:
    """The groups, in the order of the game. Its ports come first."""
    lstGroups = [objField.strGroup for objField in objGame.shown]
    return [(OWN, "Ports and players"), *((strGroup, strGroup) for strGroup in dict.fromkeys(lstGroups))]


def _one(objField: Field, strNow: str) -> Setting:
    """One setting of the game."""
    enmKind = kind_of(objField, strNow)
    blnNumber = enmKind in (Type.INT, Type.RATE)
    tupChoices: tuple[tuple[str, str], ...] = ()
    if enmKind is Type.CHOICE:
        tupChoices = tuple((str(intAt), strName or strIs) for intAt, (strIs, strName) in enumerate(objField.tupChoices))
        if strNow not in [strIs for strIs, _strName in objField.tupChoices]:
            tupChoices = (*tupChoices, ("own", strNow or "None"))
    return Setting(
        objField.strId,
        enmKind,
        raw_of(objField, enmKind, objField.strDefault),
        objField.strGroup,
        objField.strName,
        objField.strHelp,
        (objField.dblLow if objField.dblLow is not None else -_FAR) if blnNumber else None,
        (objField.dblHigh if objField.dblHigh is not None else _FAR) if blnNumber else None,
        tupChoices,
        objField.strUnit if blnNumber else "",
    )


def settings(objGame: Game, dicNow: dict[str, str], dicChosen: words.Choices) -> tuple[list[Setting], dict[str, str]]:
    """Every setting for the page, and what each of them is now."""
    lstAll, dicRaw = [], {}
    for objPort in objGame.ports:
        strKey = f"${objPort.strRef}"
        strUsual = str(words.port(objGame, objPort.strRef, {**dicChosen, strKey: ""}))
        lstAll.append(Setting(strKey, Type.INT, strUsual, OWN, objPort.strName or objPort.strRef, "", 1, 65535))
        dicRaw[strKey] = str(words.port(objGame, objPort.strRef, dicChosen))
    lstAll.append(Setting(MOST, Type.INT, str(objGame.most), OWN, "Most players", "", 1, 10000))
    dicRaw[MOST] = dicChosen.get(MOST) or str(objGame.most)
    for objField in objGame.shown:
        strNow = dicNow.get(objField.strId, objField.strDefault)
        objSetting = _one(objField, strNow)
        lstAll.append(objSetting)
        dicRaw[objField.strId] = raw_of(objField, objSetting.enmType, strNow)
    return lstAll, dicRaw


def changes(objGame: Game, lstAll: list[Setting], dicRaw: dict[str, str]) -> dict[str, str]:
    """What somebody changed on the page, as values of the game."""
    dicByKey = {objSetting.strKey: objSetting for objSetting in lstAll}
    dicNew = {}
    for strKey, strRaw in dicRaw.items():
        if (objField := objGame.field(strKey)) is None or objField.ours:
            dicNew[strKey] = str(to_python(dicByKey[strKey], strRaw))
        elif dicByKey[strKey].enmType is not Type.CHOICE or strRaw != "own":
            dicNew[strKey] = back(objField, dicByKey[strKey], strRaw)
    return dicNew
