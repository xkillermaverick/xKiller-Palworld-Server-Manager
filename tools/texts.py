"""Finds every text of the app that people can read, and looks after the language files.

    python tools/texts.py                 how complete each language is
    python tools/texts.py --missing de    the texts German does not have yet, as a file that can be filled in
    python tools/texts.py --add de FILE   puts the texts of such a file into the language
    python tools/texts.py --tidy          takes texts out that the app does not use any more

The texts are read from the code itself, so nobody has to keep a list. A sentence with something in it gets the names of
its gaps: ``f"Backed up {intCount} files"`` becomes ``Backed up {count} files``.
"""

from __future__ import annotations

import argparse
import ast
import json
import lzma
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SOURCE = HERE / "src" / "xkpal"
FOLDER = SOURCE / "assets" / "languages"
# Texts that look like words but are names, or for a computer: no language needs them.
IN_ENGLISH = HERE / "tools" / "texts-in-english.json"
# A language that only holds what it says differently from another one.
ON_TOP_OF = {"es-419": "es"}

# What these are given is for the computer or for the log, not for people.
_SILENT = {
    *(
        "debug",
        "info",
        "warning",
        "error",
        "critical",
        "exception",
        "compile",
        "match",
        "search",
        "fullmatch",
        "sub",
        "findall",
    ),
    *("strftime", "strptime", "startswith", "endswith", "removeprefix", "removesuffix", "partition", "rpartition", "encode"),
    *("setObjectName", "setProperty", "setStyleSheet", "getattr", "setattr", "hasattr", "getenv", "getLogger", "TypeVar"),
    *(
        "add_argument",
        "split",
        "rsplit",
        "strip",
        "lstrip",
        "rstrip",
        "finditer",
        "spark",
        "CreateMutexW",
        "WinDLL",
        "execute",
    ),
}
# Files whose texts are commands, names or programs.
_SKIPPED = ("ui/theme.py", "ui/style.py", "core/standin")
# Lists of words that are only searched, never shown.
_HIDDEN = {"ALSO", "INSIDE", "PACKAGES", "__all__"}
# Words that the app puts together from pieces, so the code never holds them whole.
_PIECED = (
    *("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    *("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"),
    *("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"),
    # What stands behind a number that can be changed.
    *("second", "seconds", "minute", "minutes", "hour", "hours", "day", "days", "backup", "backups", "version", "versions"),
    *("message", "messages", "warning", "warnings", "download", "downloads", "player", "players", "restart", "restarts"),
    *("wrong password", "wrong passwords", "or more warn", "minute before", "minutes before", "KB a second"),
    *("minute without a save", "minutes without a save"),
    # Said to people who cannot see the screen, about one server of the list.
    *("Select {title}", "Open {title}", "More about {title}"),
    # What the event log says about a changed setting.
    "World setting {name}",
    "Feature",
    # The colors, from core/colors.py.
    *("Blue", "Purple", "Pink", "Clan red", "Orange", "Yellow", "Green", "Ice"),
    # The names of the ready themes, from assets/themes.
    *("Blossom", "Dusk", "Ember", "Forest", "Frost", "High contrast", "Lagoon", "Midnight", "Paper"),
)
_WORDS = re.compile(r"[A-Za-z]{2,}")
_ONE_WORD = re.compile(r"[A-Z][a-z]+(?:-[a-z]+)*[.:?]?")
_NOT_WORDS = re.compile(r"[\\<>|=]|^\W*$|://|^[\w.-]+[/_][\w./-]*$|^--?\w|\.\w{2,4}$|^[A-Z0-9_]+$|^X-|^Mozilla")


def for_people(strText: str) -> bool:
    """Whether a text looks like words for a person, and not like a key, a path or a command."""
    strBare = re.sub(r"\{[a-z0-9_]*\}", "", strText).strip()
    if not _WORDS.search(strBare) or _NOT_WORDS.search(strBare):
        return False
    # "Dark¦element" is one word and says which of its meanings is meant.
    return " " in strText.strip() or bool(_ONE_WORD.fullmatch(strText.strip().partition("¦")[0]))


def gap_name(objNode: ast.expr) -> str:
    """A name for what is put into a sentence: strName becomes name, text.size(…) becomes size."""
    while isinstance(objNode, ast.Subscript | ast.BoolOp | ast.Await | ast.BinOp | ast.UnaryOp):
        objNode = (
            objNode.values[0]
            if isinstance(objNode, ast.BoolOp)
            else objNode.left
            if isinstance(objNode, ast.BinOp)
            else objNode.operand
            if isinstance(objNode, ast.UnaryOp)
            else objNode.value
        )
    if isinstance(objNode, ast.Call):
        objNode = objNode.func
    strName = (
        objNode.attr if isinstance(objNode, ast.Attribute) else objNode.id if isinstance(objNode, ast.Name) else "value"
    )
    strPlain = re.sub(r"^_*[a-z]{3}(?=[A-Z])", "", strName).strip("_")
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", strPlain).lower() or "value"


class Finder(ast.NodeVisitor):
    """Collects the texts of one file."""

    def __init__(self) -> None:
        """Starts with nothing."""
        self.lstFound: list[str] = []

    def add(self, strText: str) -> None:
        """Remembers a text when it is one for people."""
        if for_people(strText) and strText not in self.lstFound:
            self.lstFound.append(strText)

    def _body(self, objNode: ast.AST) -> None:
        """Visits everything inside but the explanation at the top."""
        lstBody = list(objNode.body)
        if lstBody and isinstance(lstBody[0], ast.Expr) and isinstance(lstBody[0].value, ast.Constant):
            lstBody = lstBody[1:]
        for objInside in lstBody:
            self.visit(objInside)

    def visit_Module(self, objNode: ast.Module) -> None:
        """A whole file."""
        self._body(objNode)

    def visit_ClassDef(self, objNode: ast.ClassDef) -> None:
        """A class."""
        self._body(objNode)

    def visit_FunctionDef(self, objNode: ast.FunctionDef) -> None:
        """A function. Its given values can be texts too."""
        self.visit(objNode.args)
        self._body(objNode)

    def visit_AsyncFunctionDef(self, objNode: ast.AsyncFunctionDef) -> None:
        """A function that waits for something."""
        self.visit_FunctionDef(objNode)

    def visit_Constant(self, objNode: ast.Constant) -> None:
        """A plain text."""
        if isinstance(objNode.value, str):
            self.add(objNode.value)

    def visit_Assign(self, objNode: ast.Assign) -> None:
        """A value with a name. Some names hold words that nobody sees."""
        if getattr(objNode.targets[0], "id", "") not in _HIDDEN:
            self.generic_visit(objNode)

    def visit_JoinedStr(self, objNode: ast.JoinedStr) -> None:
        """A text with something in it."""
        for strText in self.whole(objNode):
            self.add(strText)
        for objPart in objNode.values:
            if isinstance(objPart, ast.FormattedValue):
                self.visit(objPart.value)

    def visit_BinOp(self, objNode: ast.BinOp) -> None:
        """Two texts put one after the other."""
        lstWhole = self.whole(objNode)
        if lstWhole != ["{value}"]:
            for strText in lstWhole:
                self.add(strText)
        self.generic_visit(objNode)

    def visit_Call(self, objNode: ast.Call) -> None:
        """Something that is called. What the log or a pattern is given does not count."""
        strName = getattr(objNode.func, "attr", getattr(objNode.func, "id", ""))
        if strName == "count" and len(objNode.args) >= 2 and isinstance(objNode.args[1], ast.Constant):
            strOne = objNode.args[1].value
            strMany = (
                objNode.args[2].value
                if len(objNode.args) > 2 and isinstance(objNode.args[2], ast.Constant)
                else f"{strOne}s"
            )
            if isinstance(strOne, str):
                self.lstFound += [f"1 {strOne}", f"{{count}} {strMany}"]
                return
        if strName not in _SILENT:
            self.generic_visit(objNode)
        elif isinstance(objNode.func, ast.Attribute):
            self.visit(objNode.func.value)

    def whole(self, objNode: ast.AST) -> list[str]:
        """Every form a put-together text can take, with its gaps named."""
        if isinstance(objNode, ast.Constant):
            return [str(objNode.value)]
        if isinstance(objNode, ast.IfExp) and any(
            isinstance(objOne, ast.Constant | ast.JoinedStr) for objOne in (objNode.body, objNode.orelse)
        ):
            return [*self.whole(objNode.body), *self.whole(objNode.orelse)]
        if isinstance(objNode, ast.JoinedStr):
            return self._joined([self.whole(objPart) for objPart in objNode.values])
        if isinstance(objNode, ast.FormattedValue):
            return self.whole(objNode.value)
        if isinstance(objNode, ast.BinOp) and isinstance(objNode.op, ast.Add):
            return self._joined([self.whole(objNode.left), self.whole(objNode.right)])
        return [f"{{{gap_name(objNode)}}}"]

    @staticmethod
    def _joined(lstPieces: list[list[str]]) -> list[str]:
        """All combinations of the pieces, up to a number that still makes sense."""
        lstWhole = [""]
        for lstForms in lstPieces:
            lstWhole = [strStart + strForm for strStart in lstWhole for strForm in lstForms][:12]
        return [_numbered(strText) for strText in lstWhole]


def _numbered(strText: str) -> str:
    """Gives gaps with the same name different ones."""
    dicSeen: dict[str, int] = {}

    def named(mchGap: re.Match[str]) -> str:
        """The second gap called name becomes name2."""
        strName = re.sub(r"\d+$", "", mchGap[1]) or "value"
        dicSeen[strName] = dicSeen.get(strName, 0) + 1
        return f"{{{strName}{dicSeen[strName] if dicSeen[strName] > 1 else ''}}}"

    return re.sub(r"\{([a-z0-9_]+)\}", named, strText)


# After one of these, a slash in JavaScript begins a pattern. Anywhere else it divides.
_BEFORE_PATTERN = "(,=:[!&|?{};>"


class SiteFinder:
    """Finds the texts in the control panel's own code. A text can have code in it, and that code has texts again."""

    def __init__(self, strCode: str) -> None:
        """Takes one file."""
        # How something looks, and lines of drawings, are for the browser.
        self.strCode = re.sub(r'\b(?:class|d): (?:"[^"]*"|`[^`]*`)|"button primary"', "", strCode)
        self.intAt = 0
        self.lstFound: list[str] = []

    def read(self, strEnd: str = "") -> str:
        """Reads code up to the end, or up to the bracket that closes it. Gives the code without its texts."""
        lstCode: list[str] = []
        intDeep = 0
        while self.intAt < len(self.strCode):
            strHere = self.strCode[self.intAt]
            if strHere == strEnd and not intDeep:
                break
            if strHere in "\"'":
                self._plain(strHere)
                lstCode.append(" ")
            elif strHere == "`":
                self._pieced()
                lstCode.append(" ")
            elif self.strCode.startswith(("//", "/*"), self.intAt):
                strStop = "\n" if self.strCode[self.intAt + 1] == "/" else "*/"
                intStop = self.strCode.find(strStop, self.intAt)
                self.intAt = len(self.strCode) if intStop < 0 else intStop + len(strStop)
            elif strHere == "/" and ("".join(lstCode).rstrip() or "(")[-1] in _BEFORE_PATTERN:
                self.intAt = (
                    re.compile(r"/(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+/|/").match(self.strCode, self.intAt).end()
                )
                lstCode.append(" ")
            else:
                intDeep += (strHere == "{") - (strHere == "}")
                lstCode.append(strHere)
                self.intAt += 1
        return "".join(lstCode)

    def _plain(self, strMark: str) -> None:
        """A text between two marks."""
        mchText = re.compile(rf"{strMark}((?:[^{strMark}\\\n]|\\.)*){strMark}").match(self.strCode, self.intAt)
        self.intAt = mchText.end()
        self.lstFound.append(mchText[1].replace(f"\\{strMark}", strMark))

    def _pieced(self) -> None:
        """A text with code in it. The last name in the code becomes the name of the gap."""
        lstPieces: list[str] = []
        self.intAt += 1
        intPlace = len(self.lstFound)
        while self.strCode[self.intAt] != "`":
            if self.strCode.startswith("${", self.intAt):
                self.intAt += 2
                lstNames = re.findall(r"[A-Za-z]+", self.read("}"))
                self.intAt += 1
                lstPieces.append(f"{{{gap_name(ast.Name(lstNames[-1] if lstNames else 'value'))}}}")
            else:
                intLong = 2 if self.strCode[self.intAt] == "\\" else 1
                lstPieces.append(self.strCode[self.intAt : self.intAt + intLong])
                self.intAt += intLong
        self.intAt += 1
        strText = "".join(lstPieces)
        if "<" not in strText:
            self.lstFound.insert(intPlace, _numbered(strText))


def _site_texts(strCode: str) -> list[str]:
    """The texts of one file of the control panel."""
    objFinder = SiteFinder(strCode)
    objFinder.read()
    return objFinder.lstFound


def texts() -> dict[str, list[str]]:
    """Every text of the app, under the file it comes from. A text that occurs twice stands where it came first."""
    dicFiles: dict[str, list[str]] = {}
    setSeen: set[str] = set()
    for pthFile in sorted(SOURCE.rglob("*.py")):
        strFile = pthFile.relative_to(SOURCE).as_posix()
        if not strFile.startswith(_SKIPPED):
            objFinder = Finder()
            objFinder.visit(ast.parse(pthFile.read_text(encoding="utf-8")))
            dicFiles[strFile] = objFinder.lstFound
    for pthFile in sorted((SOURCE / "assets" / "site").rglob("*.js")):
        dicFiles[pthFile.relative_to(SOURCE).as_posix()] = [
            strText for strText in _site_texts(pthFile.read_text(encoding="utf-8")) if for_people(strText)
        ]
    # The names and the words of the designs for the event log.
    dicLog = json.loads((SOURCE / "assets" / "log.json").read_text(encoding="utf-8"))
    dicFiles["log.json"] = [dicOne["name"] for dicOne in dicLog["designs"]]
    dicFiles["log.json"] += re.findall(r"\{=([A-Za-z ]+)", json.dumps(dicLog))
    # The buttons beside the console of a game server.
    lstGames = json.loads(lzma.decompress((SOURCE / "assets" / "games.json.xz").read_bytes()))["games"]
    dicFiles["games.json"] = [lstOne[0] for dicOne in lstGames for lstOne in dicOne.get("do") or ()]
    dicFiles["pieces"] = list(_PIECED)
    dicOnce = {}
    for strFile, lstFound in dicFiles.items():
        lstNew = [strText for strText in dict.fromkeys(lstFound) if strText not in setSeen]
        setSeen.update(lstNew)
        if lstNew:
            dicOnce[strFile] = lstNew
    return dicOnce


def gaps(strText: str) -> list[str]:
    """The names of the gaps in a text."""
    return sorted(re.findall(r"\{([a-z][a-z0-9_]*)\}", strText))


def read(strCode: str) -> dict[str, str]:
    """What a language has so far."""
    pthFile = FOLDER / f"{strCode}.json"
    return json.loads(pthFile.read_text(encoding="utf-8")) if pthFile.exists() else {}


def write(strCode: str, dicTexts: dict[str, str]) -> None:
    """Writes a language in the order of the code, so that a change of one text is one line in the history."""
    lstOrder = [*(strKey for strKey in dicTexts if strKey.startswith("@")), *in_order()]
    dicSorted = {strKey: dicTexts[strKey] for strKey in lstOrder if strKey in dicTexts}
    dicSorted |= {strKey: strShown for strKey, strShown in dicTexts.items() if strKey not in dicSorted}
    FOLDER.mkdir(exist_ok=True)
    (FOLDER / f"{strCode}.json").write_text(json.dumps(dicSorted, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")


def in_order() -> list[str]:
    """Every text once, in the order of the code."""
    return list(dict.fromkeys(strText for lstTexts in texts().values() for strText in lstTexts))


def missing(strCode: str, lstOrder: list[str]) -> list[str]:
    """The texts a language should have and does not. Names and what is for a computer do not count."""
    dicTexts = read(ON_TOP_OF.get(strCode, strCode)) | read(strCode)
    setKept = set(json.loads(IN_ENGLISH.read_text(encoding="utf-8")))
    return [strText for strText in lstOrder if strText not in dicTexts and strText not in setKept]


def wrong(dicTexts: dict[str, str]) -> list[str]:
    """Translations with a gap too many or too few. Such a gap would be shown as it is."""
    return [
        f"{strEnglish}\n    {strShown}"
        for strEnglish, strShown in dicTexts.items()
        if not strEnglish.startswith("@") and set(gaps(strShown)) - set(gaps(strEnglish))
    ]


def add(strCode: str, pthNew: Path) -> int:
    """Takes translations out of a file with one text for each line: its number in the list, a space, the translation."""
    lstOrder, dicTexts = in_order(), read(strCode)
    dicNew = {}
    for strLine in pthNew.read_text(encoding="utf-8").splitlines():
        strNumber, _, strShown = strLine.partition(" ")
        if strNumber.isdigit() and strShown.strip():
            dicNew[lstOrder[int(strNumber)]] = strShown.replace("\\n", "\n")
        elif strLine.startswith("@"):
            dicNew[strNumber] = strShown
    for strProblem in wrong(dicNew):
        print(f"Wrong gap, left out: {strProblem}")
        del dicNew[strProblem.partition("\n    ")[0]]
    write(strCode, dicTexts | dicNew)
    return len(dicNew)


def main() -> int:
    """Does what was asked for on the command line."""
    objParser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    objParser.add_argument(
        "--missing", metavar="LANGUAGE", help="show the texts a language does not have, with their numbers"
    )
    objParser.add_argument("--add", nargs=2, metavar=("LANGUAGE", "FILE"), help="add translations from a file with numbers")
    objParser.add_argument("--tidy", action="store_true", help="take out what the app does not use any more")
    objChosen = objParser.parse_args()
    if objChosen.add:
        print(add(objChosen.add[0], Path(objChosen.add[1])), "texts added.")
        return 0
    lstOrder = in_order()
    if objChosen.missing:
        setMissing = set(missing(objChosen.missing, lstOrder))
        for intNumber, strText in enumerate(lstOrder):
            if strText in setMissing:
                print(intNumber, strText.replace("\n", "\\n"))
        return 0
    blnFine, setOrder = True, set(lstOrder)
    for pthFile in sorted(FOLDER.glob("*.json")):
        strCode, dicTexts = pthFile.stem, read(pthFile.stem)
        lstOld = [strKey for strKey in dicTexts if strKey not in setOrder and not strKey.startswith("@")]
        if objChosen.tidy:
            write(strCode, {strKey: strShown for strKey, strShown in dicTexts.items() if strKey not in lstOld})
        intMissing, lstWrong = len(missing(strCode, lstOrder)), wrong(dicTexts)
        print(f"{strCode:8} {intMissing} missing, {len(lstWrong)} with a wrong gap, {len(lstOld)} not used any more")
        for strProblem in lstWrong:
            print(f"  Wrong gap: {strProblem}")
        blnFine = blnFine and not lstWrong
    return 0 if blnFine else 1


if __name__ == "__main__":
    sys.exit(main())
