"""The app in other languages.

The code is written in plain English and stays that way. A text is translated at the moment it is shown: ``shown("Stop the
server")`` looks for that sentence in the language file and gives back what stands there. A sentence without a
translation stays English, so a language can be used long before it is complete.

A text with something in it is kept with the names of its gaps, such as ``Backed up {count} files``. The gaps are found
again in the finished English sentence, and what was in them is put into the translation. This is why nothing in the
rest of the code has to know about languages.

What the app writes down, such as the log, stays English. That way a report from any country can be read by anybody.

Each language is one file in ``assets/languages``. ``tools/texts.py`` finds the texts in the code and says what a
language is missing. A file with the same name in the folder ``languages`` of the app's own data is read on top, so a
wrong word can be put right without waiting for a new version.
"""

from __future__ import annotations

import json
import locale
import logging
import os
import re
import sys
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from .files import write_json

logApp = logging.getLogger(__name__)

FOLDER = Path(__file__).resolve().parent.parent / "assets" / "languages"
ENGLISH = "en"
# What stands between a word and which of its meanings is meant.
MEANING = "¦"
# Some languages write these two signs in another way. The file of the language says how.
ENDS = {".": "@stop", ":": "@colon"}
# The languages of Palworld itself, each under the name its speakers use.
NAMES = {
    "en": "English",
    "de": "Deutsch",
    "es": "Español (España)",
    "es-419": "Español (Latinoamérica)",
    "fr": "Français",
    "id": "Bahasa Indonesia",
    "it": "Italiano",
    "ja": "日本語",
    "ko": "한국어",
    "pl": "Polski",
    "pt-BR": "Português (Brasil)",
    "ru": "Русский",
    "th": "ไทย",
    "tr": "Türkçe",
    "vi": "Tiếng Việt",
    "zh-Hans": "简体中文",
    "zh-Hant": "繁體中文",
}
# Where a language looks when it has no words of its own for something.
_NEXT = {"es-419": "es", "es": "es-419"}
_GAP = re.compile(r"\{([a-z][a-z0-9_]*)\}")
_BEHIND = re.compile(r"\{(?P<gap>[a-z][a-z0-9_]*)\} ?(?P<rest>[^\sa-z{][^{]*[.。])")
_WORD = re.compile(r"[A-Za-z']+")
# What may stand in a gap with this name. Everything else may be any text.
_FITS = {"duration": r"\d.*?", "count": r"\d(?:(?!, ).)*?", "when": r"[^.]*?"}
# One text is made of several when they are joined by one of these.
# Languages that put no space between a number and what it counts.
_TOUCHING = ("ja", "ko", "zh-Hans", "zh-Hant")
_JOINTS = re.compile(r"(\n+|(?<=[.:?])\s+| {2,}| · | → )")
_COMMAS = re.compile(r"(, )")
_ENDS = (".", ":", "?")
_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_CLOCK = r"(?P<hour>\d{1,2})(?::(?P<minute>\d\d))? (?P<half>AM|PM)"
_DATE = rf"(?:(?P<weekday>{'|'.join(_DAYS)}), )?(?P<month>{'|'.join(_MONTHS)}) (?P<day>\d{{1,2}})(?:, (?P<year>\d{{4}}))?"
_NEAR = r"(?P<near>[Tt]oday|[Yy]esterday|[Tt]omorrow)"
_MOMENTS = (re.compile(_CLOCK), re.compile(rf"(?:{_DATE}|{_NEAR})(?:,? {_CLOCK})?"))
# A number with commas in it, or one with a unit after it. A bare 2.6 may be a version, so it is left alone.
_NUMBER = re.compile(r"(?P<whole>\d{1,3}(?:,\d{3})+|\d+)(?:\.(?P<rest>\d+))?(?P<unit>%| (?:bytes|KB|MB|GB|TB))?")
_UNITS = ("day", "hour", "minute", "second")
_LENGTH = re.compile(rf"(\d{{1,9}}) ({'|'.join(_UNITS)})s?(?: (\d{{1,9}}) ({'|'.join(_UNITS)})s?)?")
_SHORT_LENGTH = re.compile(r"(\d{1,9})([dhms])(?: (\d{1,9})([dhms]))?")
# Korean words such as "is" have two forms, one after a consonant and one after a vowel. What stands in a gap is not known
# beforehand, so the files have both, as in 을(를), and the right one is chosen once the sentence is finished.
_ENDING = re.compile(r"(\w?\w|%)([\"'”’」)\]]*)(을\(를\)|이\(가\)|은\(는\)|과\(와\)|와\(과\)|\(으\)로|\(이\)(?=[라나]))")
# After a consonant, and after a vowel.
_FORMS = {
    "을(를)": ("을", "를"),
    "이(가)": ("이", "가"),
    "은(는)": ("은", "는"),
    "과(와)": ("과", "와"),
    "와(과)": ("과", "와"),
    "(으)로": ("으로", "로"),
    "(이)": ("이", ""),
}
# A sentence may be longer, but a pattern is not looked for in a whole page of text.
_LONGEST = 900
# A sentence that ends with a shortened word, such as "in 2 Std.", needs no second full stop.
_TWICE = re.compile(r"(?<=\w)\.\.(?=\s|$)")
_REMEMBERED = 6000
# How many sentences are tried as one text, counted with what stands between them.
_TOGETHER = 11


@dataclass(slots=True)
class Pattern:
    """A sentence with gaps: how to recognize it, and what it becomes."""

    rgxEnglish: re.Pattern[str]
    strShown: str
    # Letters outside the gaps. The sentence that says most is tried first.
    intFixed: int
    # Whether it is made of several texts itself, and whether it goes over several lines.
    blnSeveral: bool
    blnLines: bool
    # The gap at the end of the English sentence, when the translation has something behind it.
    strLast: str


@dataclass(slots=True)
class Language:
    """The words of one language."""

    strCode: str
    dicTexts: dict[str, str] = field(default_factory=dict)
    # Sentences with gaps, by one word that occurs in them.
    dicPatterns: dict[str, list[Pattern]] = field(default_factory=dict)
    _dicSeen: dict[str, str] = field(default_factory=dict)

    @classmethod
    def of(cls, strCode: str, dicTexts: dict[str, str]) -> Language:
        """Gets a list of texts ready to be used."""
        objLanguage = cls(strCode)
        dicPatterns: dict[str, list[Pattern]] = defaultdict(list)
        # The code may add a sentence to another one, with the space between them. It is also found without that space.
        dicBare = {strEnglish.strip(" "): strShown.strip(" ") for strEnglish, strShown in dicTexts.items()}
        # The same goes for a sentence behind a gap that holds another whole sentence.
        for strEnglish, strShown in dicTexts.items():
            mchBehind, mchNew = _BEHIND.fullmatch(strEnglish), _BEHIND.fullmatch(strShown)
            if mchBehind and mchNew and mchBehind["gap"] == mchNew["gap"]:
                dicBare.setdefault(mchBehind["rest"], mchNew["rest"])
        for strEnglish, strShown in (dicBare | dicTexts).items():
            if _GAP.search(strEnglish):
                objPattern, strWord = _pattern(strEnglish, strShown)
                dicPatterns[strWord].append(objPattern)
            else:
                objLanguage.dicTexts[strEnglish] = strShown
        for lstPatterns in dicPatterns.values():
            lstPatterns.sort(key=lambda objPattern: -objPattern.intFixed)
        objLanguage.dicPatterns = dict(dicPatterns)
        return objLanguage

    def shown(self, strText: str) -> str:
        """The text in this language, or as it is when nobody has translated it.

        One English word can mean two things. Then it says after a broken bar which one is meant: "Dark¦element" is a kind
        of Pal, "Dark" the look of the app. Nobody ever sees the bar.
        """
        if MEANING in strText:
            return self.dicTexts.get(strText, strText.partition(MEANING)[0])
        if not strText or not self.dicTexts:
            return strText
        strKnown = self._dicSeen.get(strText)
        if strKnown is None:
            strKnown = _TWICE.sub(".", self._find(strText))
            if self.strCode == "ko":
                strKnown = with_endings(strKnown)
            if len(self._dicSeen) >= _REMEMBERED:
                self._dicSeen.clear()
            self._dicSeen[strText] = strKnown
        return strKnown

    def _find(self, strText: str) -> str:
        """Looks for the whole text first, then for its sentences, then for what stands between commas."""
        lstParts = _JOINTS.split(strText)
        # "Start {name}" would also fit two lines that begin with this word, so a title counts for one piece only.
        if (strWhole := self._one(strText, blnPieces=len(lstParts) > 1)) is not None:
            return strWhole
        setDone = self._join_known(lstParts)
        blnFound = bool(setDone)
        # Every second part is what stood between two texts.
        for intAt in range(0, len(lstParts), 2):
            strPart = lstParts[intAt]
            if strPart and intAt not in setDone and (strNew := self._one(strPart) or self._listed(strPart)):
                lstParts[intAt], blnFound = strNew, True
                if intAt + 1 < len(lstParts) and lstParts[intAt + 1] == " ":
                    lstParts[intAt + 1] = self.dicTexts.get("@space", " ")
        if not blnFound:
            return self._one(strText) or strText
        # A name is not translated, but the colon or the full stop after it is still one of this language.
        for intAt in range(0, len(lstParts) - 1, 2):
            strPart = lstParts[intAt]
            strEnd = self.dicTexts.get(ENDS.get(strPart[-1:], ""))
            if strEnd is not None and lstParts[intAt + 1] == " " and (strPart.endswith(":") or " " not in strPart):
                lstParts[intAt] = strPart[:-1] + strEnd
                lstParts[intAt + 1] = self.dicTexts.get("@space", " ")
        return "".join(lstParts)

    def _join_known(self, lstParts: list[str]) -> set[int]:
        """Puts sentences that stand in the file together back into one part, already translated. Says which parts those are.

        A title and its explanation are often shown as one text, and the explanation may have two sentences itself.
        """
        setDone: set[int] = set()
        intAt = 0
        while intAt < len(lstParts):
            for intEnd in range(min(len(lstParts), intAt + _TOGETHER), intAt + 2, -2):
                if (strNew := self._one("".join(lstParts[intAt:intEnd]), blnPieces=True)) is not None:
                    lstParts[intAt:intEnd] = [strNew]
                    setDone.add(intAt)
                    if intAt + 1 < len(lstParts) and lstParts[intAt + 1] == " ":
                        lstParts[intAt + 1] = self.dicTexts.get("@space", " ")
                    break
            intAt += 2
        return setDone

    def _listed(self, strText: str) -> str | None:
        """Several things with commas between them, when at least one of them is known."""
        lstParts = _COMMAS.split(strText)
        if len(lstParts) == 1:
            return None
        lstNew = [self._one(strPart) if intAt % 2 == 0 else None for intAt, strPart in enumerate(lstParts)]
        if not any(lstNew):
            return None
        strComma = self.dicTexts.get("@comma", ", ")
        return strComma.join(strNew or strPart for strNew, strPart in zip(lstNew[::2], lstParts[::2], strict=True))

    def _one(self, strText: str, *, blnPieces: bool = False) -> str | None:
        """One sentence, or None when it is not known. Its end and its first letter may differ from the known one."""
        # A text that stands in the file without its full stop goes before a sentence with gaps that would fit too.
        blnPlain = strText not in self.dicTexts and strText.endswith(_ENDS) and strText[:-1] in self.dicTexts
        if not blnPlain and (strFound := self._known(strText, blnPieces=blnPieces)) is not None:
            return strFound
        if strText.endswith(_ENDS) and (strFound := self._known(strText[:-1], blnPieces=blnPieces)) is not None:
            return strFound + self.dicTexts.get(ENDS.get(strText[-1], ""), strText[-1])
        if strText[:1].islower() and (strFound := self.dicTexts.get(strText[0].upper() + strText[1:])) is not None:
            # In German, the first word may be one that always has a capital.
            return strFound if self.strCode == "de" else strFound[0].lower() + strFound[1:]
        return None

    def _known(self, strText: str, *, blnPieces: bool = False) -> str | None:
        """A sentence that stands in the file, with or without gaps, or a date, a time or a number.

        A text of several pieces is only the whole of something that has several pieces itself.
        """
        if (strFound := self.dicTexts.get(strText)) is not None:
            return strFound
        if (strText[-1:].isalnum() or strText.endswith("%")) and (
            strFound := self._moment(strText) or self._length(strText) or self._number(strText)
        ):
            return strFound
        if len(strText) > _LONGEST:
            return None
        lstFitting = [
            objPattern for strWord in set(_WORD.findall(strText)) for objPattern in self.dicPatterns.get(strWord, ())
        ]
        if blnPieces:
            lstFitting = [
                objPattern
                for objPattern in lstFitting
                if objPattern.blnSeveral and (objPattern.blnLines or "\n" not in strText)
            ]
        for objPattern in sorted(lstFitting, key=lambda objPattern: -objPattern.intFixed):
            if mchFound := objPattern.rgxEnglish.fullmatch(strText):
                dicFound, strEnd = mchFound.groupdict(), ""
                strLast = dicFound.get(objPattern.strLast, "")
                # "reached level 20." ends with a full stop that belongs behind the last word of the translation.
                if strLast.endswith(".") and " " not in strLast:
                    dicFound[objPattern.strLast], strEnd = strLast[:-1], self.dicTexts.get(ENDS["."], ".")
                dicInside = {strName: self._inside(strValue) for strName, strValue in dicFound.items()}
                return _filled(objPattern.strShown, dicInside) + strEnd
        return None

    def _inside(self, strValue: str) -> str:
        """What stood in a gap. A single word with a capital is somebody's name and stays as it is."""
        blnName = " " not in strValue and not strValue.islower() and not strValue[:1].isdigit()
        return strValue if blnName or not strValue else self.shown(strValue)

    def _moment(self, strText: str) -> str | None:
        """A date or a time, the way people of this language write it."""
        for rgxMoment in _MOMENTS:
            if (mchFound := rgxMoment.fullmatch(strText)) is None:
                continue
            dicFound = mchFound.groupdict()
            lstWords = []
            if strNear := dicFound.get("near"):
                strWord = self.dicTexts.get(strNear.capitalize(), strNear)
                lstWords.append(strWord if strNear[0].isupper() else strWord[0].lower() + strWord[1:])
            elif dicFound.get("month"):
                strForm = "@year" if dicFound["year"] else "@weekday" if dicFound["weekday"] else "@day"
                dicDate = {
                    strName: self.dicTexts.get(strValue or "", strValue or "") for strName, strValue in dicFound.items()
                }
                lstWords.append(_filled(self.dicTexts.get(strForm, "{day} {month} {year}").strip(), dicDate))
            if dicFound["hour"]:
                intHour = int(dicFound["hour"]) % 12 + (12 if dicFound["half"] == "PM" else 0)
                lstWords.append(f"{intHour:02}:{dicFound['minute'] or '00'}")
            # A language with a comma of its own puts none between a date and a time.
            return (" " if dicFound.get("near") or "@comma" in self.dicTexts else ", ").join(lstWords)
        return None

    def _length(self, strText: str) -> str | None:
        """A length of time, such as 2 hours 5 minutes. The file has one short form for each unit, which fits every number."""
        mchFound = _LENGTH.fullmatch(strText) or _SHORT_LENGTH.fullmatch(strText)
        lstForms = self.dicTexts.get("@lengths", "").split("|")
        if mchFound is None or len(lstForms) != len(_UNITS):
            return None
        lstUnits = [strUnit[0] for strUnit in _UNITS]
        # Japanese writes such a length without any gap: 3時間21分.
        strGap = "" if "@space" in self.dicTexts and " " not in lstForms[1] else " "
        return strGap.join(
            lstForms[lstUnits.index(mchFound[intAt + 1][0])].replace("{n}", mchFound[intAt])
            for intAt in (1, 3)
            if mchFound[intAt]
        )

    def _number(self, strText: str) -> str | None:
        """A number with the points and commas of this language."""
        mchFound = _NUMBER.fullmatch(strText)
        if mchFound is None or ("," not in strText and not mchFound["unit"]):
            return None
        strWhole = mchFound["whole"].replace(",", self.dicTexts.get("@thousands", ","))
        strRest = self.dicTexts.get("@decimal", ".") + mchFound["rest"] if mchFound["rest"] else ""
        strUnit = mchFound["unit"] or ""
        return strWhole + strRest + strUnit.replace("bytes", self.dicTexts.get("bytes", "bytes"))


def with_endings(strText: str) -> str:
    """A Korean sentence in which every word that has two forms has the one that fits."""
    return _ENDING.sub(_with_ending, strText) if "(" in strText else strText


def _with_ending(mchFound: re.Match[str]) -> str:
    """Chooses the Korean form that fits the word before it, or leaves both when it is not clear how that is spoken."""
    strBefore, strQuotes, strBoth = mchFound.groups()
    strLast = strBefore[-1]
    if "가" <= strLast <= "힣":
        intSound = (ord(strLast) - ord("가")) % 28
        blnConsonant, blnL = intSound > 0, intSound == 8
    elif (strLast.isascii() and strLast.isalnum()) or strLast == "%":
        blnL = strLast in "178lL" or (strLast == "R" and strBefore.isupper())
        # Letters that Korean writes as the end of a syllable: Steam and Slack, but not Discord or Linux.
        blnShut = strLast in "bckpt" and strBefore[0] in "aeiouc" and len(strBefore) > 1
        blnConsonant = blnL or strLast in "036mnMN" or blnShut or strBefore.endswith("ng")
    else:
        return mchFound[0]
    strAfter, strOther = _FORMS[strBoth]
    # After an L, "with" takes the form for a vowel.
    return strBefore + strQuotes + (strOther if not blnConsonant or (blnL and strBoth == "(으)로") else strAfter)


def _filled(strShown: str, dicInside: Mapping[str, str]) -> str:
    """Puts values into the gaps of a translation."""
    return _GAP.sub(lambda mchGap: dicInside.get(mchGap[1], mchGap[0]), strShown)


def _pattern(strEnglish: str, strShown: str) -> tuple[Pattern, str]:
    """How to recognize a sentence with gaps, and the longest word in it, under which it is kept."""
    # A word that touches a gap may be longer in the finished sentence, so it is no good for finding it.
    strLoose = _GAP.sub("\0", strEnglish)
    lstWords = [mchWord[0] for mchWord in re.finditer(r"(?<![\0A-Za-z'])[A-Za-z']+(?![\0A-Za-z'])", strLoose)]
    strWord = max(lstWords, key=len, default="")
    # "{sent} of {all}" would also fit a whole list with such words in its first part, so a list is no part of it.
    strAny = ".*?" if len(strWord) > 2 else "(?:(?!, ).)*?"
    lstParts = _GAP.split(strEnglish)
    strRule, setNames = "", set()
    for intAt, strPart in enumerate(lstParts):
        if intAt % 2 == 0:
            strRule += re.escape(strPart)
        elif strPart in setNames:
            strRule += f"(?P={strPart})"
        else:
            setNames.add(strPart)
            # "{duration} left" is about time, and "{name} left" about a player: only a length begins with a number.
            # A moment has no full stop in it, so two sentences with a moment in each are never taken for one.
            strRule += f"(?P<{strPart}>{_FITS.get(strPart.rstrip('0123456789'), strAny)})"
    # A gap for a length fits less than any other gap, so that sentence is tried before its twin.
    intFixed = len(" ".join(lstParts[::2])) + ("{duration}" in strEnglish)
    objPattern = Pattern(
        re.compile(strRule, re.DOTALL),
        strShown,
        intFixed,
        bool(_JOINTS.search(strEnglish)),
        "\n" in strEnglish,
        lstParts[-2] if not lstParts[-1] and not strShown.endswith(f"{{{lstParts[-2]}}}") else "",
    )
    return objPattern, strWord


def texts(strCode: str, pthOwn: Path | None = None) -> dict[str, str]:
    """The words of a language from its files. A broken file is left out and mentioned in the log."""
    dicTexts: dict[str, str] = {}
    lstFiles = [FOLDER / f"{strCode}.json"]
    if strCode in _NEXT:
        lstFiles.insert(0, FOLDER / f"{_NEXT[strCode]}.json")
    if pthOwn is not None:
        lstFiles.append(pthOwn / f"{strCode}.json")
    for pthFile in lstFiles:
        try:
            varRead = json.loads(pthFile.read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as excError:
            logApp.warning("The language file %r could not be read: %s", str(pthFile), excError)
            continue
        if isinstance(varRead, dict):
            dicTexts.update(
                {
                    strKey: strValue
                    for strKey, strValue in varRead.items()
                    if isinstance(strValue, str) and (strValue or strKey.startswith("@"))
                }
            )
    return dicTexts


def own_file(strCode: str, pthOwn: Path) -> Path:
    """The file for somebody's own words. A new one holds two examples from the app's own file."""
    pthFile = pthOwn / f"{strCode}.json"
    if not pthFile.exists():
        dicTexts = json.loads((FOLDER / f"{strCode}.json").read_text(encoding="utf-8"))
        dicStart = {strEnglish: dicTexts.get(strEnglish, strEnglish) for strEnglish in ("Start server", "Players")}
        write_json(pthFile, dicStart)
    return pthFile


def fitting(strAsked: str) -> str:
    """The language of the app that comes closest to a name such as de_AT, zh-TW or es_MX."""
    strAsked = strAsked.replace("_", "-").partition(".")[0]
    lstParts = strAsked.split("-")
    strFirst = lstParts[0].lower()
    if strFirst == "zh":
        return "zh-Hant" if {strPart.upper() for strPart in lstParts} & {"HANT", "TW", "HK", "MO"} else "zh-Hans"
    if strFirst == "es":
        return "es" if len(lstParts) == 1 or lstParts[1].upper() == "ES" else "es-419"
    if strFirst == "pt":
        return "pt-BR"
    return strFirst if strFirst in NAMES else ENGLISH


def of_computer() -> str:
    """The language this computer is set to."""
    if sys.platform == "win32":
        import ctypes

        strAsked = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
    else:
        strAsked = next(
            (os.environ[strName] for strName in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(strName)), ""
        )
    return fitting(strAsked)


def country() -> str:
    """The country this computer is set to, in two letters. Empty when it does not say."""
    if sys.platform == "win32":
        import ctypes

        strAsked = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultLCID(), "")
    else:
        strAsked = next((os.environ[strName] for strName in ("LC_ALL", "LC_TIME", "LANG") if os.environ.get(strName)), "")
    strCountry = strAsked.partition(".")[0].partition("@")[0].replace("-", "_").rpartition("_")[2]
    return strCountry if len(strCountry) == 2 and strCountry.isupper() else ""


_objCurrent = Language(ENGLISH)


def use(strCode: str, pthOwn: Path | None = None) -> str:
    """Turns a language on for the window. "auto" takes the one of the computer. Gives back which one it is."""
    global _objCurrent
    strWanted = of_computer() if strCode in ("", "auto") else strCode
    _objCurrent = Language(ENGLISH) if strWanted == ENGLISH else Language.of(strWanted, texts(strWanted, pthOwn))
    return strWanted


def current() -> str:
    """The language the window speaks now."""
    return _objCurrent.strCode


def shown(strText: str) -> str:
    """A text the way it is shown in the window."""
    return strText if isinstance(strText, Name) else _objCurrent.shown(strText)


@lru_cache(maxsize=4)
def _of(strCode: str, pthOwn: Path | None) -> Language:
    """A language that is kept beside the one of the window."""
    return Language.of(strCode, texts(strCode, pthOwn))


def told(strText: str, strCode: str, pthOwn: Path | None = None) -> str:
    """A text for people who do not sit at this window, such as the players or a channel on Discord."""
    strWanted = of_computer() if strCode in ("", "auto") else strCode
    return strText if strWanted == ENGLISH else _of(strWanted, pthOwn).shown(strText)


class Name(str):
    """A text that stays as it is in every language, such as the name of a player, a file or a mod."""

    __slots__ = ()


def unit(strUnit: str) -> str:
    """The unit behind a number, with the gap that belongs there: 30 minutes, but 30分 and 30분."""
    strShown = shown(strUnit)
    return strShown if current() in _TOUCHING and not strShown.isascii() else f" {strShown}"
