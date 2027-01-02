"""The files with the settings of a game: reading them, and changing only what was changed.

What a file says counts. Everything else in it stays as it is, with its order, its line ends and its letters. A file the
game has not written yet is only made here when the game completes it by itself. Otherwise the server has to run once.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.dom import Node, minidom
from xml.parsers.expat import ExpatError

from ..files import write_atomic
from ..layout import WINDOWS
from . import toml, words
from .catalog import MOST, PASSWORD, Field, Game, Sheet

logApp = logging.getLogger(__name__)

_LARGEST = 8_000_000
# What a file that is not as expected can lead to.
TROUBLE = (OSError, ValueError, LookupError, TypeError, AttributeError, ExpatError, RecursionError)


@dataclass(slots=True)
class Read:
    """Every setting as it is now."""

    dicValues: dict[str, str] = field(default_factory=dict)
    # Settings whose file the game has not written yet.
    setLater: set[str] = field(default_factory=set)
    # A file that cannot be read, and why.
    strTrouble: str = ""


@dataclass(slots=True)
class _Text:
    """A file with its letters and its line ends."""

    strIs: str
    strEncoding: str
    strEnds: str


def place(objGame: Game, objSheet: Sheet, pthRoot: Path, dicChosen: words.Choices) -> Path | None:
    """Where a file is. Nothing when its name leads out of the folder of the game."""
    pthFile = Path(os.path.normpath(pthRoot / words.fill(objSheet.strPath, objGame, Path(), dicChosen)))
    if not WINDOWS and not pthFile.exists():
        # The game writes one folder for each system.
        strHere = str(pthFile).replace("/WindowsServer/", "/LinuxServer/").replace("/WindowsNoEditor/", "/LinuxNoEditor/")
        if Path(strHere).parent.is_dir():
            pthFile = Path(strHere)
    return pthFile if pthFile.is_relative_to(os.path.normpath(pthRoot)) else None


def _load(pthFile: Path) -> _Text:
    """Reads a file with the letters it is written in."""
    if pthFile.stat().st_size > _LARGEST:
        raise ValueError(pthFile.name)
    bytAll = pthFile.read_bytes()
    strEncoding = (
        "utf-8-sig"
        if bytAll.startswith(b"\xef\xbb\xbf")
        else "utf-16"
        if bytAll[:2] in (b"\xff\xfe", b"\xfe\xff")
        else "utf-8"
    )
    try:
        strAll = bytAll.decode(strEncoding)
    except UnicodeDecodeError:
        strEncoding, strAll = "cp1252", bytAll.decode("cp1252", "replace")
    return _Text(strAll, strEncoding, "\r\n" if "\r\n" in strAll else "\n")


# Files with lines like: name "value"


def _find_line(lstLines: Sequence[str], tupRule: Sequence[Any]) -> tuple[int, str]:
    """The line of a setting and its value. Quotes and the signs behind it are not part of the value."""
    strBefore, strAfter = str(tupRule[1]), str(tupRule[2]).strip()
    strKey = strBefore.strip().rstrip("\"'=: ")
    if not strKey:
        return -1, ""
    strPattern = r"\s+".join(re.escape(strPart) for strPart in strKey.split())
    # A name between quotes ends with one too.
    strPattern += strKey[0] if strKey[0] in "\"'" else ""
    rgxLine = re.compile(rf"^\s*{strPattern}(?=[\s=:\"']|$)\s*[=:]?\s*(.*?)\s*$", re.IGNORECASE)
    for intAt, strLine in enumerate(lstLines):
        if (mchLine := rgxLine.match(strLine)) is None:
            continue
        strIs, strEnd = mchLine[1], strAfter.lstrip("\"'")
        if strEnd and strIs.endswith(strEnd):
            strIs = strIs[: -len(strEnd)].rstrip()
        if strIs[:1] in ('"', "'") and strIs.find(strIs[0], 1) > 0:
            blnWhole = strAfter.startswith(strIs[0]) and strIs[-1] == strIs[0]
            strIs = strIs[1 : -1 if blnWhole else strIs.find(strIs[0], 1)]
        elif (intNote := strIs.find(" //")) > 0:
            strIs = strIs[:intNote].rstrip()
        return intAt, strIs
    return -1, ""


def _change_line(lstLines: list[str], tupRule: Sequence[Any], strNew: str, blnOnly: bool) -> bool:
    """Writes one line. Says if it is in the file now."""
    strLine = f"{tupRule[1]}{strNew}{tupRule[2]}"
    intAt = _find_line(lstLines, tupRule)[0]
    if intAt >= 0:
        strOld = lstLines[intAt]
        lstLines[intAt] = strOld[: len(strOld) - len(strOld.lstrip())] + strLine.lstrip()
        return True
    if blnOnly:
        return False
    if strNew:
        # Above the empty line at the end, when there is one.
        lstLines.insert(len(lstLines) - 1 if lstLines and not lstLines[-1] else len(lstLines), strLine)
    return True


# Files with parts in brackets


def _find_key(lstLines: Sequence[str], strPart: str, strKey: str) -> tuple[int, str, int, int]:
    """A key of one part: its line, its value, the line of the heading, and the last line of the part with words in it."""
    blnInside = not strPart
    intPart, intLast = (0, -1) if blnInside else (-1, 0)
    for intAt, strRaw in enumerate(lstLines):
        strLine = strRaw.strip()
        if strLine.startswith("[") and strLine.endswith("]"):
            if blnInside:
                break
            if strLine[1:-1].strip().casefold() == strPart.casefold():
                blnInside, intPart, intLast = True, intAt, intAt
            continue
        if not blnInside or not strLine:
            continue
        intLast = intAt
        strName, strSign, strIs = strLine.partition("=")
        if strLine[0] not in ";#" and strSign and strName.strip().casefold() == strKey.casefold():
            return intAt, strIs.strip(), intPart, intLast
    return -1, "", intPart, intLast


def _change_key(lstLines: list[str], objSheet: Sheet, tupRule: Sequence[Any], strNew: str, blnPlain: bool) -> bool:
    """Writes one key. Says if it is in the file now."""
    strPart, strKey = str(tupRule[1]), str(tupRule[2])
    if (
        "." in strKey
        and objSheet.strKind == "toml"
        and (intWhole := _find_key(lstLines, strPart, strKey.split(".")[0])[0]) >= 0
    ):
        # Somebody wrote the whole group in one line. A file with both cannot be read.
        del lstLines[intWhole]
    intAt, strOld, intPart, intLast = _find_key(lstLines, strPart, strKey)
    if intAt < 0 and objSheet.blnOnly:
        return False
    if objSheet.strKind == "toml":
        strNew = toml.write(strNew, blnPlain=blnPlain, blnList=tupRule[3:] == (1,))
        if intAt >= 0:
            strHas, intEnd = toml.whole(lstLines, intAt)
            strNew += strHas[len(toml.bare(strHas)) :]
            del lstLines[intAt + 1 : intEnd + 1]
    elif len(strOld) > 1 and strOld[0] == strOld[-1] == '"':
        strNew = f'"{strNew}"'
    if intAt >= 0:
        strName, _strSign, strRest = lstLines[intAt].partition("=")
        lstLines[intAt] = f"{strName}={strRest[: len(strRest) - len(strRest.lstrip())]}{strNew}"
        return True
    strLine = f"{strKey}{' = ' if objSheet.blnGap else '='}{strNew}"
    if intPart >= 0:
        lstLines.insert(intLast + 1, strLine)
        return True
    while lstLines and not lstLines[-1].strip():
        lstLines.pop()
    lstLines += [*([""] if lstLines else []), f"[{strPart}]", strLine, ""]
    return True


def _leave_out(lstLines: list[str], tupRule: Sequence[Any], blnKnown: bool) -> None:
    """Takes out a key that must not be there now. What only the file knows stays in it as a note."""
    if (intAt := _find_key(lstLines, str(tupRule[1]), str(tupRule[2]))[0]) >= 0:
        lstLines[intAt : intAt + 1] = [] if blnKnown else [f"# {lstLines[intAt].strip()}"]


# JSON


def _tidy_json(strText: str) -> str:
    """Takes out notes and commas at the end, which some games allow and Python does not."""
    lstOut: list[str] = []
    intAt = 0
    while intAt < len(strText):
        strOne = strText[intAt]
        if strOne == '"':
            intEnd = intAt + 1
            while intEnd < len(strText) and strText[intEnd] != '"':
                intEnd += 2 if strText[intEnd] == "\\" else 1
            lstOut.append(strText[intAt : intEnd + 1])
            intAt = intEnd + 1
        elif strText.startswith("//", intAt):
            intAt = (strText.find("\n", intAt) + 1 or len(strText) + 1) - 1
        elif strText.startswith("/*", intAt):
            intAt = (strText.find("*/", intAt) + 2) if "*/" in strText[intAt:] else len(strText)
        elif strOne == "," and re.match(r",\s*[\]}]", strText[intAt:]):
            intAt += 1
        else:
            lstOut.append(strOne)
            intAt += 1
    return "".join(lstOut)


def _parse_json(strText: str) -> Any:
    """Reads JSON, also with notes in it."""
    try:
        return json.loads(strText)
    except ValueError:
        return json.loads(_tidy_json(strText))


def _follow(varAt: Any, lstWay: Sequence[Any]) -> Any:
    """What stands at the end of a way through lists and groups, or nothing."""
    for varStep in lstWay:
        if isinstance(varAt, dict):
            varAt = varAt.get(str(varStep))
        elif isinstance(varAt, list) and isinstance(varStep, int) and 0 <= varStep < len(varAt):
            varAt = varAt[varStep]
        else:
            return None
    return varAt


def _json_value(objField: Field | None, varOld: Any, strNew: str) -> Any:
    """A value the way the file has it: a number stays a number, and a yes stays a yes."""
    strKind = objField.strKind if objField else ""
    if strKind == "list" or isinstance(varOld, list | dict):
        with contextlib.suppress(ValueError):
            return _parse_json(strNew or "[]")
        return [strPart.strip() for strPart in re.split(r"[\n,]", strNew) if strPart.strip()]
    if objField and (isinstance(varOld, bool) or (varOld is None and strKind == "yes" and objField.on.casefold() == "true")):
        return objField.yes(strNew)
    if isinstance(varOld, int | float) or (varOld is None and (strKind == "number" or (objField and objField.ours))):
        for fncKind in (int, float):
            with contextlib.suppress(ValueError):
                return fncKind(strNew)
    return strNew


def _change_json(varTop: Any, objField: Field | None, lstWay: Sequence[Any], strNew: str, blnOnly: bool) -> bool:
    """Writes one value into what was read. Says if it is in there now."""
    varOld, varHome = _follow(varTop, lstWay), _follow(varTop, lstWay[:-1])
    if varOld is None and blnOnly:
        return False
    varNew = _json_value(objField, varOld, strNew)
    if isinstance(varHome, list) and isinstance(lstWay[-1], int):
        if lstWay[-1] >= len(varHome):
            return False
        varHome[lstWay[-1]] = varNew
        return True
    if not isinstance(varHome, dict):
        if not isinstance(varTop, dict) or any(isinstance(varStep, int) for varStep in lstWay):
            return False
        varHome = varTop
        for varStep in lstWay[:-1]:
            if not isinstance(varHome.get(varStep), dict):
                varHome[varStep] = {}
            varHome = varHome[varStep]
    varHome[str(lstWay[-1])] = varNew
    return True


# XML

_STEP = re.compile(r"(?P<name>[\w.\-:]+)(?:\[(?:(?P<sign>@?)(?P<key>[\w.\-:]+)='(?P<is>[^']*)'|(?P<at>\d+))\])?")


def _parse_xml(strText: str) -> minidom.Document:
    """Reads XML. One that explains words of its own is refused: no settings need that, and it can be used for harm."""
    if "<!DOCTYPE" in strText or "<!ENTITY" in strText:
        raise ValueError("DOCTYPE")
    # The first line may name other letters than the ones this text has now.
    strPlain = re.sub(r"^\s*<\?xml.*?\?>", "", strText, flags=re.DOTALL)
    return minidom.parseString(strPlain.encode())  # noqa: S318 - It cannot explain words, see above.


def _children(objAt: Node, strName: str) -> list[minidom.Element]:
    """What is directly in an element, by name."""
    return [
        objOne for objOne in objAt.childNodes if isinstance(objOne, minidom.Element) and strName in (objOne.tagName, "*")
    ]


def _words_of(objAt: minidom.Element) -> str:
    """The text in an element."""
    return "".join(
        objOne.data for objOne in objAt.childNodes if objOne.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE)
    )


def _step(objAt: Node, strStep: str) -> minidom.Element | None:
    """The element one step further, or nothing."""
    if (mchStep := _STEP.fullmatch(strStep)) is None:
        return None
    lstFound = _children(objAt, mchStep["name"])
    if mchStep["at"]:
        intAt = int(mchStep["at"]) - 1
        return lstFound[intAt] if 0 <= intAt < len(lstFound) else None
    if strKey := mchStep["key"]:
        for objOne in lstFound:
            lstInside = (
                [objOne.getAttribute(strKey)]
                if mchStep["sign"]
                else [_words_of(objIn) for objIn in _children(objOne, strKey)]
            )
            if mchStep["is"] in lstInside:
                return objOne
        return None
    return lstFound[0] if lstFound else None


def _find_xml(objTop: minidom.Document, strWays: str) -> tuple[minidom.Element, str] | None:
    """The element of a setting, and the name of its attribute when the value is one."""
    for strWay in strWays.split("|"):
        lstSteps, objAt = strWay.strip().strip("/").split("/"), objTop
        strName = lstSteps.pop()[1:] if lstSteps[-1].startswith("@") else ""
        for strStep in lstSteps:
            if (objAt := _step(objAt, strStep)) is None:
                break
        if isinstance(objAt, minidom.Element) and (not strName or objAt.hasAttribute(strName)):
            return objAt, strName
    return None


def _plant_xml(objTop: minidom.Document, strWays: str) -> tuple[minidom.Element, str] | None:
    """Makes a place that is not there yet, when the first element is the one of this file."""
    lstSteps = strWays.split("|")[0].strip().strip("/").split("/")
    strName = lstSteps.pop()[1:] if lstSteps[-1].startswith("@") else ""
    objAt: Any = _step(objTop, lstSteps[0]) if lstSteps else None
    for strStep in lstSteps[1:] if objAt is not None else ():
        objNext = _step(objAt, strStep)
        if objNext is None:
            mchStep = _STEP.fullmatch(strStep)
            if mchStep is None or mchStep["at"] or (mchStep["key"] and not mchStep["sign"]):
                return None
            objNext = objTop.createElement(mchStep["name"])
            if mchStep["key"]:
                objNext.setAttribute(mchStep["key"], mchStep["is"])
            objAt.appendChild(objNext)
            objAt.appendChild(objTop.createTextNode("\n"))
        objAt = objNext
    return (objAt, strName) if objAt is not None else None


def _write_xml(objTop: minidom.Document, tupFound: tuple[minidom.Element, str], strNew: str) -> None:
    """Puts a value into its place."""
    objAt, strName = tupFound
    if strName:
        objAt.setAttribute(strName, strNew)
        return
    for objOne in [objIn for objIn in objAt.childNodes if objIn.nodeType in (Node.TEXT_NODE, Node.CDATA_SECTION_NODE)]:
        objAt.removeChild(objOne)
    if strNew:
        objAt.insertBefore(objTop.createTextNode(strNew), objAt.firstChild)


def _xml_text(objTop: minidom.Document, strOld: str) -> str:
    """The whole file again, with the first line it had."""
    strHead = mchHead[0] if (mchHead := re.match(r"\s*<\?xml.*?\?>\s*", strOld, re.DOTALL)) else ""
    return strHead + "".join(objOne.toxml() for objOne in objTop.childNodes) + ("\n" if strOld.endswith("\n") else "")


# Reading


def _values(objSheet: Sheet, strText: str) -> Iterator[tuple[str, str]]:
    """Every setting that stands in a file, with its value."""
    if objSheet.strKind in ("line", "ini", "toml"):
        lstLines = strText.splitlines()
        for tupRule in objSheet.tupRules:
            if objSheet.strKind == "line":
                intAt, strIs = _find_line(lstLines, tupRule)
            else:
                intAt, strIs, _intPart, _intLast = _find_key(lstLines, str(tupRule[1]), str(tupRule[2]))
                if intAt >= 0 and objSheet.strKind == "toml":
                    strIs = toml.read(toml.whole(lstLines, intAt)[0])
                elif len(strIs) > 1 and strIs[0] == strIs[-1] == '"':
                    strIs = strIs[1:-1]
            if intAt >= 0:
                yield str(tupRule[0]), strIs
    elif objSheet.strKind == "json":
        varTop = _parse_json(strText)
        for tupRule in objSheet.tupRules:
            varIs = _follow(varTop, tupRule[1])
            if varIs is not None:
                yield str(tupRule[0]), varIs if isinstance(varIs, str) else json.dumps(varIs, ensure_ascii=False)
    else:
        objTop = _parse_xml(strText)
        for tupRule in objSheet.tupRules:
            if (tupFound := _find_xml(objTop, str(tupRule[1]))) is not None:
                objAt, strName = tupFound
                yield str(tupRule[0]), objAt.getAttribute(strName) if strName else _words_of(objAt)


def read(objGame: Game, pthRoot: Path, dicChosen: words.Choices) -> Read:
    """Every setting as it is now: from its file, or else as it was chosen here, or else the game's own value."""
    objRead = Read({objField.strId: words.now(objField, dicChosen) for objField in objGame.fields if not objField.ours})
    setFound: set[str] = set()
    for objSheet in objGame.sheets:
        pthFile = place(objGame, objSheet, pthRoot, dicChosen)
        if pthFile is None or not pthFile.is_file():
            if objSheet.strNew is None and not objSheet.blnOnly:
                objRead.setLater |= {str(tupRule[0]) for tupRule in objSheet.tupRules}
            continue
        try:
            for strId, strIs in _values(objSheet, _load(pthFile).strIs):
                if strId not in setFound:
                    setFound.add(strId)
                    if strId in objRead.dicValues:
                        objRead.dicValues[strId] = strIs
        except TROUBLE as excError:
            logApp.warning("The settings of %s could not be read: %s", pthFile, excError)
            objRead.strTrouble = f"{pthFile.name} cannot be read."
    objRead.setLater -= setFound
    return objRead


def theirs(objGame: Game, pthRoot: Path) -> dict[str, str]:
    """Ports, the most players and the password in the files of a server that was here before."""
    dicFound: dict[str, str] = {}
    for objSheet in objGame.sheets:
        pthFile = place(objGame, objSheet, pthRoot, {})
        if pthFile is None or not pthFile.is_file():
            continue
        with contextlib.suppress(*TROUBLE):
            for strId, strIs in _values(objSheet, _load(pthFile).strIs):
                if (strId == PASSWORD and strIs) or (strId[:1] == "$" and strIs.isdecimal() and 0 < int(strIs) < 65536):
                    dicFound.setdefault(strId, strIs)
    return dicFound


# Writing


def _render(
    objGame: Game, objSheet: Sheet, strText: str, dicMine: dict[str, str], dicAll: words.Choices
) -> tuple[str, set[str]]:
    """The file with its new values, and which of them are in it now.

    Some games do not start with two keys that exclude each other. So a rule can name another setting at its end: the key is
    there only while that one is chosen, or with a ! only while it is not. An empty one is then left out too.
    """
    setDone: set[str] = set()
    if objSheet.strKind in ("line", "ini", "toml"):
        lstLines = strText.split("\n")
        for tupRule in objSheet.tupRules:
            strId = str(tupRule[0])
            strWith = tupRule[3] if len(tupRule) > 3 and isinstance(tupRule[3], str) else ""
            strOther = strWith.lstrip("!")
            if strId not in dicMine and strOther not in dicMine:
                continue
            strNew = str(dicAll.get(strId, "")).replace("\r\n", "\n").replace("\n", "\\n")
            if strWith and (not strNew or bool(dicAll.get(strOther)) == strWith.startswith("!")):
                _leave_out(lstLines, tupRule, strId in dicAll)
                setDone.add(strId)
                continue
            if objSheet.strKind == "line":
                blnDone = _change_line(lstLines, tupRule, strNew, objSheet.blnOnly)
            else:
                objField = objGame.field(strId)
                blnNumber = objField is not None and objField.strKind in ("yes", "number")
                blnPlain = blnNumber or (strId[:1] == "$" and strId != PASSWORD)
                blnDone = _change_key(lstLines, objSheet, tupRule, strNew, blnPlain)
            if blnDone:
                setDone.add(strId)
        return "\n".join(lstLines), setDone
    if objSheet.strKind == "json":
        varTop = _parse_json(strText or "{}")
        for tupRule in objSheet.tupRules:
            strId = str(tupRule[0])
            if strId in dicMine and _change_json(varTop, objGame.field(strId), tupRule[1], dicMine[strId], objSheet.blnOnly):
                setDone.add(strId)
        mchIndent = re.search(r"\n([ \t]+)\S", strText)
        strOut = json.dumps(varTop, ensure_ascii=False, indent=mchIndent[1] if mchIndent else 2)
        return strOut + ("\n" if strText.endswith("\n") or not strText else ""), setDone
    objTop = _parse_xml(strText)
    for tupRule in objSheet.tupRules:
        strId, strWays = str(tupRule[0]), str(tupRule[1])
        if strId in dicMine and (
            tupFound := _find_xml(objTop, strWays) or (None if objSheet.blnOnly else _plant_xml(objTop, strWays))
        ):
            _write_xml(objTop, tupFound, dicMine[strId])
            setDone.add(strId)
    return _xml_text(objTop, strText), setDone


def write(
    objGame: Game,
    pthRoot: Path,
    dicChosen: words.Choices,
    dicNew: dict[str, str],
    strPassword: str,
    fncBefore: Callable[[Path], None] = lambda _pthFile: None,
) -> set[str]:
    """Writes changes, and gives which of them are in a file now. ``fncBefore`` hears of each file before it is changed.

    First everything is worked out, and only then written: a file that cannot be read leaves the others alone too.
    """
    dicAll, setDone, lstReady = {**dicChosen, **dicNew}, set[str](), list[tuple[Path, bytes]]()
    for objSheet in objGame.sheets:
        dicMine = {str(tupRule[0]): dicNew[str(tupRule[0])] for tupRule in objSheet.tupRules if str(tupRule[0]) in dicNew}
        pthFile = place(objGame, objSheet, pthRoot, dicAll) if dicMine else None
        if pthFile is None:
            continue
        blnThere = pthFile.is_file()
        if not blnThere and (objSheet.strNew is None or objSheet.blnOnly):
            continue
        objText = _load(pthFile) if blnThere else _Text("", "utf-8", "\r\n" if WINDOWS else "\n")
        strOld = objText.strIs.replace("\r\n", "\n")
        strFirst = (objSheet.strNew or "").replace("\r\n", "\n")
        if not blnThere and "{{" in strFirst:
            # The whole file, the first time, with everything that was chosen until now.
            strNew, setIn = words.fill(strFirst, objGame, pthRoot, dicAll, strPassword), set(dicMine)
        elif blnThere or objSheet.strKind != "line":
            strNew, setIn = _render(objGame, objSheet, strOld if blnThere else strFirst, dicMine, dicAll)
        else:
            # In a file with commands the settings go above those that start everything.
            strNew, setIn = _render(objGame, objSheet, "", dicMine, dicAll)
            strNew = f"{strNew.strip(chr(10))}\n{strFirst}"
        setDone |= setIn
        if strNew != strOld or not blnThere:
            strAll = strNew.replace("\n", objText.strEnds)
            lstReady.append((pthFile, strAll.encode(objText.strEncoding, "replace")))
    for pthFile, bytAll in lstReady:
        if pthFile.is_file():
            fncBefore(pthFile)
        pthFile.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(pthFile, bytAll)
    return setDone


def own_values(objGame: Game, dicChosen: words.Choices, strPassword: str) -> dict[str, str]:
    """What the server itself has and its files want to know: ports, the most players and the password for commands."""
    setAsked = {
        str(tupRule[0]) for objSheet in objGame.sheets for tupRule in objSheet.tupRules if str(tupRule[0])[:1] == "$"
    }
    dicOwn = {}
    for strId in setAsked:
        if strId == PASSWORD:
            dicOwn[strId] = strPassword
        elif strId == MOST:
            dicOwn[strId] = dicChosen.get(MOST) or str(objGame.most)
        elif intPort := words.port(objGame, strId[1:], dicChosen):
            dicOwn[strId] = str(intPort)
    return dicOwn
