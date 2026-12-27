"""Reads and writes PalWorldSettings.ini without disturbing anything it does not know.

The game keeps every world setting on one line: ``OptionSettings=(Key=Value,Key="Text",...)``.
"""

from __future__ import annotations

import codecs
import re
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from .files import write_atomic

SECTION = "/Script/Pal.PalGameWorldSettings"
OPTION = "OptionSettings"


class IniError(ValueError):
    """A settings file that cannot be understood."""

    pass


def read_text(pthLocation: Path) -> tuple[str, str]:
    """Return the text and the encoding it was stored in."""
    bytData = pthLocation.read_bytes()
    for bytMark, strName in (
        (codecs.BOM_UTF8, "utf-8-sig"),
        (codecs.BOM_UTF16_LE, "utf-16"),
        (codecs.BOM_UTF16_BE, "utf-16"),
    ):
        if bytData.startswith(bytMark):
            return bytData.decode(strName), strName
    try:
        return bytData.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return bytData.decode("cp1252", errors="replace"), "utf-8"


def split_options(strText: str) -> Iterator[tuple[str, str]]:
    """Split ``A=1,B="x,y",C=(D,E)`` into pairs, minding quotes and nested brackets."""
    intDepth = 0
    blnQuoted = False
    intStart = 0
    for intIndex, strCharacter in enumerate(strText):
        if strCharacter == '"':
            blnQuoted = not blnQuoted
        elif blnQuoted:
            continue
        elif strCharacter == "(":
            intDepth += 1
        elif strCharacter == ")":
            intDepth -= 1
            if intDepth < 0:
                raise IniError("There is an extra closing bracket in the settings line.")
        elif strCharacter == "," and intDepth == 0:
            yield from _pair(strText[intStart:intIndex])
            intStart = intIndex + 1
    if blnQuoted:
        raise IniError("A quotation mark is never closed in the settings line.")
    if intDepth:
        raise IniError("A bracket is never closed in the settings line.")
    yield from _pair(strText[intStart:])


def _pair(strChunk: str) -> Iterator[tuple[str, str]]:
    """Splits one piece of the settings line into its name and value."""
    strChunk = strChunk.strip()
    if not strChunk:
        return
    strKey, strSeparator, strValue = strChunk.partition("=")
    if not strSeparator or not strKey.strip():
        raise IniError(f"Could not understand this part of the settings line: {strChunk[:60]}")
    yield strKey.strip(), strValue.strip()


def _find_block(strText: str) -> tuple[int, int, int, int] | None:
    """Locate the option line: (line start, value start, value end, line end)."""
    strSection = ""
    intPosition = 0
    for strLine in strText.splitlines(keepends=True):
        strStripped = strLine.strip()
        if strStripped.startswith("[") and strStripped.endswith("]"):
            strSection = strStripped[1:-1]
        elif strSection.lower() == SECTION.lower() and strStripped.lower().startswith(OPTION.lower()):
            intEquals = strLine.index("=") if "=" in strLine else -1
            intOpening = strLine.find("(", intEquals)
            if intEquals < 0 or intOpening < 0:
                raise IniError("The settings line has no opening bracket.")
            intValueStart = intPosition + intOpening + 1
            intValueEnd = _closing_bracket(strText, intValueStart)
            intLineEnd = intValueEnd + 1
            while intLineEnd < len(strText) and strText[intLineEnd] not in "\r\n":
                intLineEnd += 1
            return intPosition, intValueStart, intValueEnd, intLineEnd
        intPosition += len(strLine)
    return None


def _closing_bracket(strText: str, intStart: int) -> int:
    """Finds the bracket that closes the settings line and skips those inside quotes."""
    intDepth = 1
    blnQuoted = False
    for intIndex in range(intStart, len(strText)):
        strCharacter = strText[intIndex]
        if strCharacter == '"':
            blnQuoted = not blnQuoted
        elif not blnQuoted and strCharacter == "(":
            intDepth += 1
        elif not blnQuoted and strCharacter == ")":
            intDepth -= 1
            if intDepth == 0:
                return intIndex
    raise IniError("The settings line is cut off: its closing bracket is missing.")


def parse(strText: str) -> dict[str, str]:
    """Raw values by key. An empty or untouched file gives an empty result."""
    tupBlock = _find_block(strText)
    if tupBlock is None:
        return {}
    return dict(split_options(strText[tupBlock[1] : tupBlock[2]].replace("\r", "").replace("\n", "")))


def render(dicOptions: Mapping[str, str], strOriginal: str = "") -> str:
    """Puts the settings into the text of the file and leaves everything around them alone."""
    strLine = f"{OPTION}=(" + ",".join(f"{strKey}={strValue}" for strKey, strValue in dicOptions.items()) + ")"
    tupBlock = _find_block(strOriginal)
    if tupBlock is not None:
        return strOriginal[: tupBlock[0]] + strLine + strOriginal[tupBlock[3] :]
    lstLines = strOriginal.splitlines()
    for intIndex, strExisting in enumerate(lstLines):
        if strExisting.strip().lower() == f"[{SECTION}]".lower():
            lstLines.insert(intIndex + 1, strLine)
            return "\n".join(lstLines) + "\n"
    strPrefix = strOriginal.rstrip()
    return (strPrefix + "\n\n" if strPrefix else "") + f"[{SECTION}]\n{strLine}\n"


def load(pthLocation: Path) -> dict[str, str]:
    """Reads the settings from a file. No file means no settings."""
    try:
        strText, _ = read_text(pthLocation)
    except FileNotFoundError:
        return {}
    return parse(strText)


@dataclass(slots=True)
class Rescue:
    """What could be read from a settings file, however damaged, and what was wrong with it."""

    dicValues: dict[str, str] = field(default_factory=dict)
    lstDamage: list[str] = field(default_factory=list)
    dicRepeated: dict[str, list[str]] = field(default_factory=dict)


_CURLY = str.maketrans({"\u201c": '"', "\u201d": '"', "\u201e": '"', "\u00a0": " "})
# These hold several words, so without their brackets the commas between them look like the next setting.
_LISTS = ("crossplayplatforms", "denytechnologylist")
_CURLY_QUOTES = ("\u201c", "\u201d", "\u201e")
_NAME = r"[A-Za-z_][A-Za-z0-9_]*"
_HEADER = re.compile(r"^[ \t]*\[[^\]\r\n]+\][ \t]*$", re.MULTILINE)


def understand(strText: str, itrNames: Collection[str]) -> Rescue:
    """What the file says, read strictly when it is sound and as its owner meant it when it is not."""
    try:
        tupBlock = _find_block(strText)
        if tupBlock is not None:
            strInside = strText[tupBlock[1] : tupBlock[2]]
            lstPairs = list(split_options(strInside))
            blnSound = "\n" not in strInside.strip() and not any(
                strValue[:1] in _CURLY_QUOTES or (strValue[:1] not in ('"', "(") and "=" in strValue)
                for _, strValue in lstPairs
            )
            if blnSound:
                return _gather(lstPairs, [])
    except IniError:
        pass
    return rescue(strText, itrNames)


def _gather(itrPairs: Iterable[tuple[str, str]], itrDamage: Iterable[str]) -> Rescue:
    """Puts the found pairs in order and keeps note of names that came twice."""
    objFound = Rescue(lstDamage=list(dict.fromkeys(itrDamage)))
    for strKey, strValue in itrPairs:
        if strKey in objFound.dicValues:
            objFound.dicRepeated.setdefault(strKey, [objFound.dicValues[strKey]]).append(strValue)
        objFound.dicValues[strKey] = strValue
    return objFound


def rescue(strText: str, itrNames: Collection[str]) -> Rescue:
    """Read a damaged settings file the way its owner meant it.

    The server gives up on the whole line at the first mistake, and says nothing. This looks for every
    ``Name=`` instead, so one stray character costs nothing. ``names`` are the settings that exist, which
    is how a text that was never closed is told apart from the setting after it.
    """
    lstDamage: list[str] = []
    strBefore = strText.replace("\r\n", "\n").replace("\r", "\n")
    strPlain = strBefore.translate(_CURLY)
    if strPlain != strBefore:
        lstDamage.append("it has curly quotation marks")
    mchStart = re.search(rf"^[ \t]*{OPTION}\b", strPlain, re.IGNORECASE | re.MULTILINE)
    mchHeader = re.search(re.escape(f"[{SECTION}]"), strPlain, re.IGNORECASE)
    if mchStart is not None:
        strBody = strPlain[mchStart.end() :]
        if mchHeader is None or mchHeader.start() > mchStart.start():
            lstDamage.append("the heading above the line is missing")
    else:
        # Some guides tell people to write one setting per line, which the server does not read.
        strBody = strPlain[mchHeader.end() :] if mchHeader is not None else strPlain
    if mchAfter := _HEADER.search(strBody):
        strBody = strBody[: mchAfter.start()]
    strBody = strBody.strip()
    if mchStart is not None:
        if strBody.startswith("="):
            strBody = strBody[1:].lstrip()
        else:
            lstDamage.append("the equals sign after OptionSettings is missing")
        if strBody.startswith("("):
            strBody = strBody[1:]
        else:
            lstDamage.append("the opening bracket is missing")
    setKnown = {strName.lower() for strName in itrNames}
    lstPairs, blnClosed = _pick(strBody, setKnown, lstDamage)
    if not any(strKey.lower() in setKnown for strKey, _ in lstPairs):
        return Rescue()
    if mchStart is None:
        lstDamage.append("the settings are not inside an OptionSettings line")
    elif not blnClosed:
        lstDamage.append("the closing bracket is missing")
    return _gather(lstPairs, lstDamage)


def _pick(strBody: str, itrNames: Collection[str], lstDamage: list[str]) -> tuple[list[tuple[str, str]], bool]:
    """Every pair in the line, and whether its closing bracket was found."""
    lstPairs: list[tuple[str, str]] = []
    intAt = 0
    rgxFollowing = re.compile(rf"[,\s)]\s*({_NAME})\s*=")

    def next_name(intPlace: int) -> int:
        """The place where the next known setting name starts."""
        for mchFound in rgxFollowing.finditer(strBody, intPlace):
            if mchFound[1].lower() in itrNames:
                return mchFound.start()
        return len(strBody)

    rgxBegin = re.compile(rf"({_NAME})[ \t]*=[ \t]*")
    while mchFound := rgxBegin.search(strBody, intAt):
        strBetween = strBody[intAt : mchFound.start()]
        if lstPairs and "," not in strBetween:
            lstDamage.append("a comma is missing")
        if "\n" in strBetween and lstPairs:
            lstDamage.append("the line is split over several lines")
        if ";" in strBetween or "#" in strBetween:
            lstDamage.append("there are notes inside the line")
        intPlace = mchFound.end()
        if strBody[intPlace : intPlace + 1] == '"':
            intQuote, intLimit = strBody.find('"', intPlace + 1), len(strBody)
            mchOpens = re.search(rf"({_NAME})\s*=\s*$", strBody[intPlace + 1 : intQuote]) if intQuote >= 0 else None
            if intQuote < 0 or (mchOpens and mchOpens[1].lower() in itrNames):
                intLimit = next_name(intPlace + 1)
                lstDamage.append("a quotation mark is missing")
                strValue, intAt = strBody[intPlace + 1 : intLimit].rstrip(" ,\n\t").removesuffix(")"), intLimit
            else:
                strValue, intAt = strBody[intPlace + 1 : intQuote], intQuote + 1
            if "\n" in strValue:
                lstDamage.append("the line is split over several lines")
            strValue = '"' + " ".join(strValue.split("\n")).strip() + '"'
        elif strBody[intPlace : intPlace + 1] == "(":
            intBracket, intLimit = strBody.find(")", intPlace), next_name(intPlace)
            if intBracket < 0 or intBracket > intLimit:
                lstDamage.append("a bracket is missing")
                strValue, intAt = strBody[intPlace:intLimit].rstrip(" ,\n\t") + ")", intLimit
            else:
                strValue, intAt = strBody[intPlace : intBracket + 1], intBracket + 1
            strValue = "".join(strValue.split())
        elif mchFound[1].lower() in _LISTS and (
            mchWords := re.compile(r"\w+(?:[ \t]*,[ \t]*\w+(?![ \t]*=)\b)+").match(strBody, intPlace)
        ):
            lstDamage.append("a bracket is missing")
            strValue, intAt = "(" + "".join(mchWords[0].split()) + ")", mchWords.end()
        else:
            mchEnds = re.compile(r"[,)\n;]").search(strBody, intPlace)
            intLimit = min(mchEnds.start() if mchEnds else len(strBody), next_name(intPlace))
            strValue, intAt = strBody[intPlace:intLimit].strip(), intLimit
            # 1,5 is how much of Europe writes 1.5. The rest of it would otherwise look like a lost piece.
            mchTail = re.compile(r",(\d+)[ \t]*(?=[,)\n]|$)").match(strBody, intAt)
            if mchTail and re.fullmatch(r"-?\d+", strValue):
                lstDamage.append("a number uses a comma for its decimal point")
                strValue, intAt = f"{strValue}.{mchTail[1]}", mchTail.end()
        lstPairs.append((mchFound[1], strValue))
    return lstPairs, ")" in strBody[intAt:]


def save(pthLocation: Path, dicOptions: Mapping[str, str]) -> None:
    """Writes the settings, keeping the file's own encoding and line ends."""
    try:
        strOriginal, strEncoding = read_text(pthLocation)
    except FileNotFoundError:
        strOriginal, strEncoding = "", "utf-8"
    strNewline = "\r\n" if "\r\n" in strOriginal else "\n"
    try:
        strText = render(dicOptions, strOriginal)
    except IniError:
        strText = render(dicOptions, _without_settings(strOriginal))
    strText = strText.replace("\r\n", "\n").replace("\n", strNewline)
    write_atomic(pthLocation, strText.encode(strEncoding))


def _without_settings(strText: str) -> str:
    """Everything but a damaged settings section, whose end cannot be trusted to any bracket."""
    lstLines, lstKept, blnInside = strText.replace("\r\n", "\n").split("\n"), [], False
    for strLine in lstLines:
        if _HEADER.fullmatch(strLine):
            blnInside = strLine.strip().lower() == f"[{SECTION}]".lower()
        elif strLine.strip().lower().startswith(OPTION.lower()):
            blnInside = True
        if not blnInside:
            lstKept.append(strLine)
    return "\n".join(lstKept)


def quote(strValue: str) -> str:
    """Puts text in quotes and refuses characters that would break the file."""
    if '"' in strValue or "\n" in strValue or "\r" in strValue:
        raise IniError('Text settings cannot contain a quotation mark (") or a line break.')
    return f'"{strValue}"'


def unquote(strValue: str) -> str:
    """Takes the quotes off again."""
    strValue = strValue.strip()
    if len(strValue) >= 2 and strValue[0] == strValue[-1] == '"':
        return strValue[1:-1]
    return strValue


def read_simple(pthLocation: Path, strKey: str) -> str | None:
    """Read ``key=value`` from an ordinary ini file such as GameUserSettings.ini."""
    try:
        strText, _ = read_text(pthLocation)
    except OSError:
        return None
    for strLine in strText.splitlines():
        strName, strSeparator, strValue = strLine.partition("=")
        if strSeparator and strName.strip().lower() == strKey.lower():
            return strValue.strip()
    return None


def write_simple(pthLocation: Path, strSection: str, strKey: str, strValue: str) -> None:
    """Changes one value in a plain settings file."""
    try:
        strText, strEncoding = read_text(pthLocation)
    except FileNotFoundError:
        strText, strEncoding = "", "utf-8"
    strNewline = "\r\n" if "\r\n" in strText else "\n"
    lstLines = strText.splitlines()
    for intIndex, strLine in enumerate(lstLines):
        strName, strSeparator, _ = strLine.partition("=")
        if strSeparator and strName.strip().lower() == strKey.lower():
            lstLines[intIndex] = f"{strKey}={strValue}"
            break
    else:
        strHeader = f"[{strSection}]"
        try:
            intIndex = next(
                intLine for intLine, strLine in enumerate(lstLines) if strLine.strip().lower() == strHeader.lower()
            )
        except StopIteration:
            lstLines.append(strHeader)
            intIndex = len(lstLines) - 1
        lstLines.insert(intIndex + 1, f"{strKey}={strValue}")
    write_atomic(pthLocation, (strNewline.join(lstLines) + strNewline).encode(strEncoding))


def section_values(strText: str, strSection: str) -> dict[str, str]:
    """One section of an ordinary ini file, by the names as written. The last of a repeated name counts."""
    dicValues: dict[str, str] = {}
    blnInside = False
    for strLine in strText.splitlines():
        strLine = strLine.strip()
        if strLine.startswith("[") and strLine.endswith("]"):
            blnInside = strLine[1:-1].strip().lower() == strSection.lower()
        elif blnInside and "=" in strLine and not strLine.startswith(";"):
            strName, _, strValue = strLine.partition("=")
            dicValues[strName.strip()] = strValue.partition(";")[0].strip()
    return dicValues


def change_section(strText: str, strSection: str, dicChanges: Mapping[str, str | None]) -> str:
    """Set or remove names in one section and leave every other line, repeated names included, as it is."""
    setWanted = {strName.lower() for strName in dicChanges}
    strHeader = f"[{strSection}]"
    lstKept: list[str] = []
    intFirst: int | None = None
    blnInside = False
    for strLine in strText.splitlines():
        strBare = strLine.strip()
        if strBare.startswith("[") and strBare.endswith("]"):
            blnInside = strBare[1:-1].strip().lower() == strSection.lower()
            if blnInside and intFirst is None:
                intFirst = len(lstKept)
        elif blnInside and "=" in strBare and strBare.partition("=")[0].strip().lower() in setWanted:
            continue
        lstKept.append(strLine)
    lstAdded = [f"{strName}={strValue}" for strName, strValue in dicChanges.items() if strValue is not None]
    if lstAdded and intFirst is None:
        while lstKept and not lstKept[-1].strip():
            lstKept.pop()
        lstKept += ([""] if lstKept else []) + [strHeader]
        intFirst = len(lstKept) - 1
    if intFirst is not None:
        lstKept[intFirst + 1 : intFirst + 1] = lstAdded
        lstRest = lstKept[intFirst + 1 :]
        intEnd = next(
            (intIndex for intIndex, strLine in enumerate(lstRest) if strLine.strip().startswith("[")), len(lstRest)
        )
        if not any(strLine.strip() for strLine in lstRest[:intEnd]):
            del lstKept[intFirst : intFirst + 1 + intEnd]
            while intFirst and intFirst == len(lstKept) and not lstKept[-1].strip():
                lstKept.pop()
                intFirst -= 1
    return "\n".join(lstKept) + ("\n" if lstKept else "")
