"""The start line of a server: the words of its game, with what somebody chose in their places."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path

from ..layout import WINDOWS
from .catalog import MOST, PASSWORD, Field, Game

Choices = Mapping[str, str]

_PLACE = re.compile(r"\{\{(\$?[\w.\-]+)\}\}")
# A word whose value is empty says nothing, and some servers stop at it.
_NOTHING = re.compile(r'(?:^|(?<=\s))[-+?][\w.:]+(?:=|\s)""(?=\s|$)')
# The newer Forge has no .jar: its words are in a file, which Java wants with an @ and without "-jar".
_FORGE = re.compile(r'-jar "(@[\w./+-]+)"')


def now(objField: Field, dicChosen: Choices) -> str:
    """The value of a setting: what was chosen, or else the game's own."""
    return dicChosen.get(objField.strId, objField.strDefault)


def port(objGame: Game, strRef: str, dicChosen: Choices) -> int:
    """A port of a server: as chosen, as far above another one as the game wants it, or the game's own."""
    strChosen = dicChosen.get(f"${strRef}", "")
    if strChosen.isdecimal():
        return int(strChosen)
    objPort = next((objOne for objOne in objGame.ports if objOne.strRef == strRef), None)
    if objPort is None:
        return 0
    intOf = port(objGame, objPort.strOf, dicChosen) if objPort.strOf and objPort.strOf != strRef else 0
    return intOf + objPort.intOffset if intOf else objPort.intPort


def _value(strPlace: str, objGame: Game, pthRoot: Path, dicChosen: Choices, strPassword: str) -> str:
    """What a place in a text stands for."""
    strUnder = f"{pthRoot}{os.sep}"
    match strPlace:
        case "$FormattedArgs":
            strForm, strBetween = objGame.pattern
            lstWords = []
            for objField in objGame.fields:
                strIs = now(objField, dicChosen)
                if objField.blnStart and (strIs or not (objField.blnSkip or objField.blnBare)):
                    strWord = strForm.replace("{0}", objField.strWord).replace("{1}", strIs)
                    lstWords.append(strIs if objField.blnBare else strWord)
            return strBetween.join(lstWords)
        case "$FullBaseDir":
            return f"{strUnder}{objGame.text('top')}{os.sep}" if objGame.text("top") else strUnder
        case "$FullRootDir" | "$FullInstanceDir":
            return strUnder
        case "$ApplicationIPBinding":
            return "0.0.0.0"
        case "$Docs":
            return "."
    if strPlace == MOST:
        return dicChosen.get(MOST) or str(objGame.most)
    if strPlace == PASSWORD:
        return strPassword
    if strPlace.startswith("$"):
        return str(port(objGame, strPlace[1:], dicChosen) or "")
    objField = objGame.field(strPlace)
    return now(objField, dicChosen) if objField is not None else ""


def fill(strText: str, objGame: Game, pthRoot: Path, dicChosen: Choices, strPassword: str = "") -> str:
    """Puts what was chosen into the places of a text. A value may have a place in it again."""
    for _intDeep in range(4):
        if "{{" not in strText:
            break
        strText = _PLACE.sub(lambda mchOne: _value(mchOne[1], objGame, pthRoot, dicChosen, strPassword), strText)
    return strText


def split(strText: str) -> list[str]:
    """The words of a start line, the way Windows reads them: a space parts them, except between quotes."""
    lstWords: list[str] = []
    strNow, blnInside, blnAny, intAt = "", False, False, 0
    while intAt < len(strText):
        strOne = strText[intAt]
        if strOne == "\\":
            intEnd = intAt
            while intEnd < len(strText) and strText[intEnd] == "\\":
                intEnd += 1
            intMany, blnAny = intEnd - intAt, True
            if intEnd < len(strText) and strText[intEnd] == '"':
                strNow += "\\" * (intMany // 2)
                if intMany % 2:
                    strNow += '"'
                    intEnd += 1
            else:
                strNow += "\\" * intMany
            intAt = intEnd
            continue
        if strOne == '"':
            blnInside, blnAny = not blnInside, True
        elif strOne in " \t" and not blnInside:
            if blnAny:
                lstWords.append(strNow)
                strNow, blnAny = "", False
        else:
            strNow += strOne
            blnAny = True
        intAt += 1
    return [*lstWords, strNow] if blnAny else lstWords


def arguments(objGame: Game, pthRoot: Path, dicChosen: Choices, strPassword: str, strMore: str = "") -> list[str]:
    """The words behind the program, one by one."""
    strLine = _NOTHING.sub("", fill(objGame.line, objGame, pthRoot, dicChosen, strPassword))
    return [*split(_FORGE.sub(r"\1", strLine)), *split(strMore)]


def surroundings(objGame: Game, pthRoot: Path, dicChosen: Choices, strPassword: str) -> dict[str, str]:
    """What the program finds in its surroundings, beside what this app itself has."""
    dicAll = {}
    for strName, strText in objGame.surroundings.items():
        if WINDOWS and strName.startswith("LD_"):
            continue
        strFilled = fill(strText, objGame, pthRoot, dicChosen, strPassword)
        dicAll[strName] = re.sub(r"%([A-Za-z_]+)%", lambda mchOne: os.environ.get(mchOne[1], ""), strFilled)
    return dicAll
