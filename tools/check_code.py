"""Checks the two house rules for this code: every variable has a Hungarian prefix, and everything is explained.

Run it from the project folder:  python tools/check_code.py
The rules themselves are written down in docs/code-guide.md.
"""

from __future__ import annotations

import ast
import re
import sys
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Each prefix says what kind of thing the variable holds.
PREFIXES = {
    "str": "text",
    "int": "whole number",
    "dbl": "decimal number",
    "bln": "yes or no",
    "byt": "raw bytes",
    "dtm": "date or time",
    "lst": "list",
    "tup": "fixed group of values",
    "dic": "dictionary",
    "set": "set without doubles",
    "itr": "something to loop over",
    "pth": "file or folder",
    "fil": "open file",
    "fnc": "function",
    "typ": "type",
    "cor": "work that has been asked for but not begun",
    "obj": "object of one of our own or a library's classes",
    "enm": "one choice out of a fixed list",
    "exc": "error",
    "var": "anything",
    "log": "log",
    "prc": "process",
    "thr": "thread",
    "lck": "lock",
    "sck": "network connection",
    "rgx": "text pattern",
    "mch": "result of a text pattern",
    "ptr": "pointer, only for talking to Windows",
    "frm": "window or page",
    "pnl": "panel",
    "lay": "layout",
    "wgt": "any other part of a window",
    "lbl": "label",
    "btn": "button",
    "txt": "text box",
    "cbo": "drop-down list",
    "chk": "check box or switch",
    "num": "number box",
    "dor": "line that leads to another page",
    "bar": "progress bar or scroll bar",
    "tbl": "table or list view",
    "mnu": "menu",
    "act": "menu entry",
    "tmr": "timer",
    "evt": "event",
    "sig": "signal",
    "pnt": "painter",
    "clr": "color",
    "fnt": "font",
    "pix": "picture",
    "img": "picture in memory",
    "ico": "icon",
    "brs": "brush or pen",
    "shp": "shape",
    "pos": "position",
    "rec": "rectangle",
    "siz": "size",
}
_GOOD = re.compile(rf"^_{{0,2}}(?:{'|'.join(PREFIXES)})(?:[A-Z][A-Za-z0-9]*)$")
_CONSTANT = re.compile(r"^_*[A-Z][A-Z0-9_]*$")
_CLASS_NAME = re.compile(r"^_*[A-Z][A-Za-z0-9]*$")
FOLDERS = ("src", "tests", "tools")

# Names that somebody else chose. The program would stop working with another name.
GIVEN = {
    "self",
    "cls",
    "_",
    # Windows reads a structure's layout from this name.
    "_fields_",
    # Every page has this name, so that the window can open any of them.
    "create",
    # Python's own web server reads its choices from these names.
    "daemon_threads",
    "server_name",
    "server_port",
    "protocol_version",
    "server_version",
    "sys_version",
    # Python calls these by name.
    "visit_AsyncFunctionDef",
    "timeout",
    "headers",
    # The prepared parts of the tests. pytest hands them over by name.
    "bench",
    "monkeypatch",
    "parser",
    "config",
    "items",
    "site",
    # pytest reads this name to know which tests to leave out.
    "pytestmark",
}
# In these places the names belong to something else.
GIVEN_IN = {
    # The colors of a look are filled in by name, and the style sheet uses the same words.
    "src/xkpal/core/colors.py": "Palette",
}


def files() -> Iterator[Path]:
    """Every Python file of the project."""
    yield ROOT / "launch.py"
    for strFolder in FOLDERS:
        yield from sorted((ROOT / strFolder).rglob("*.py"))


def is_good(strName: str) -> bool:
    """Says if a name follows the rules. Constants, classes and dunder names have rules of their own."""
    blnDunder = strName.startswith("__") and strName.endswith("__")
    return bool(
        strName in GIVEN or blnDunder or _GOOD.match(strName) or _CONSTANT.match(strName) or _CLASS_NAME.match(strName)
    )


class Reader(ast.NodeVisitor):
    """Reads one file and remembers what breaks a rule."""

    def __init__(self, strFile: str) -> None:
        """Starts without complaints."""
        self.strFile = strFile
        self.blnTests = strFile.startswith("tests/")
        self.blnInTest = False
        self.lstFound: list[tuple[int, str]] = []

    def _name(self, strName: str | None, objNode: ast.AST) -> None:
        """Checks one variable."""
        if strName and not is_good(strName):
            self.lstFound.append((getattr(objNode, "lineno", 1), f"the variable {strName} has no prefix"))

    def _explained(self, objNode: ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        """Checks if there is an explanation. A test, and what is made inside it, explains itself with its name."""
        strName = getattr(objNode, "name", "this file")
        blnTest = self.blnInTest or (self.blnTests and strName.startswith("test_"))
        if not ast.get_docstring(objNode) and not blnTest:
            self.lstFound.append((getattr(objNode, "lineno", 1), f"{strName} is not explained"))

    def visit_Module(self, objNode: ast.Module) -> None:
        """A whole file."""
        self._explained(objNode)
        self.generic_visit(objNode)

    def visit_ClassDef(self, objNode: ast.ClassDef) -> None:
        """A class."""
        self._explained(objNode)
        if GIVEN_IN.get(self.strFile) != objNode.name:
            self.generic_visit(objNode)

    def visit_FunctionDef(self, objNode: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        """A function. In the tests its inputs are the names of the prepared parts, which pytest matches by name."""
        self._explained(objNode)
        blnFixture = any("fixture" in ast.unparse(objPart) for objPart in objNode.decorator_list)
        if self.blnTests and (blnFixture or objNode.name.startswith("test_")):
            blnBefore, self.blnInTest = self.blnInTest, not blnFixture
            for objPart in objNode.body:
                self.visit(objPart)
            self.blnInTest = blnBefore
        else:
            self.generic_visit(objNode)

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_arg(self, objNode: ast.arg) -> None:
        """An input of a function."""
        self._name(objNode.arg, objNode)

    def visit_Name(self, objNode: ast.Name) -> None:
        """A name. Only the place where it gets its value counts."""
        if isinstance(objNode.ctx, ast.Store):
            self._name(objNode.id, objNode)

    def visit_Attribute(self, objNode: ast.Attribute) -> None:
        """A value kept in an object of our own."""
        if isinstance(objNode.ctx, ast.Store) and isinstance(objNode.value, ast.Name) and objNode.value.id == "self":
            self._name(objNode.attr, objNode)
        self.generic_visit(objNode)

    def visit_ExceptHandler(self, objNode: ast.ExceptHandler) -> None:
        """An error that is caught."""
        self._name(objNode.name, objNode)
        self.generic_visit(objNode)


def check(pthFile: Path) -> list[str]:
    """Reads one file and returns every complaint with its place."""
    strFile = pthFile.relative_to(ROOT).as_posix()
    objReader = Reader(strFile)
    objReader.visit(ast.parse(pthFile.read_text(encoding="utf-8")))
    return [f"{strFile}:{intLine}: {strWords}" for intLine, strWords in sorted(objReader.lstFound)]


class Names(ast.NodeVisitor):
    """What one file of the app has to offer to the others, and which modules of the app it knows by which name."""

    def __init__(self, pthFile: Path) -> None:
        """Reads the file."""
        self.pthFile = pthFile
        self.objTree = ast.parse(pthFile.read_text(encoding="utf-8"))
        self.setOwn: set[str] = {"__name__", "__file__", "__doc__"}
        self.dicModules: dict[str, Path] = {}
        self.lstTaken: list[tuple[Path, str, int]] = []  # Names taken out of another file, and the line that does it.
        self.blnOpen = False  # It makes names while it runs, so nothing can be said about it.
        self.visit(self.objTree)

    def visit_FunctionDef(self, objFunction: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        """Only its name counts. What is inside stays inside, except for the modules it imports."""
        self.setOwn.add(objFunction.name)
        self.blnOpen |= objFunction.name == "__getattr__"
        for objInside in ast.walk(objFunction):
            if isinstance(objInside, ast.ImportFrom):
                self._learn(objInside)

    def visit_AsyncFunctionDef(self, objFunction: ast.AsyncFunctionDef) -> None:
        """The same for one that waits."""
        self.visit_FunctionDef(objFunction)

    def visit_ClassDef(self, objClass: ast.ClassDef) -> None:
        """The same for a class."""
        self.setOwn.add(objClass.name)
        for objInside in ast.walk(objClass):
            if isinstance(objInside, ast.ImportFrom):
                self._learn(objInside)

    def visit_Name(self, objName: ast.Name) -> None:
        """A name that gets a value here."""
        if isinstance(objName.ctx, ast.Store):
            self.setOwn.add(objName.id)

    def visit_Import(self, objImport: ast.Import) -> None:
        """A whole module of somebody else."""
        self.setOwn.update((objAlias.asname or objAlias.name).partition(".")[0] for objAlias in objImport.names)

    def visit_ImportFrom(self, objImport: ast.ImportFrom) -> None:
        """Names from another module."""
        self.setOwn.update(objAlias.asname or objAlias.name for objAlias in objImport.names)
        self._learn(objImport)

    def _learn(self, objImport: ast.ImportFrom) -> None:
        """Remembers which of the names are modules of this app."""
        if not objImport.level:
            return
        pthFolder = self.pthFile.parents[objImport.level - 1].joinpath(*(objImport.module or "").split("."))
        for objAlias in objImport.names:
            for pthWhole in (pthFolder.with_suffix(".py"), pthFolder / "__init__.py"):
                self.lstTaken.append((pthWhole, objAlias.name, objImport.lineno))
            for pthFound in (pthFolder / f"{objAlias.name}.py", pthFolder / objAlias.name / "__init__.py"):
                # Windows takes "Verdict" for "verdict", so the real name on the disk counts.
                if pthFound.is_file() and str(pthFound.resolve()).endswith(str(pthFound.relative_to(ROOT))):
                    self.dicModules[objAlias.asname or objAlias.name] = pthFound


def missing_names() -> list[str]:
    """Names that one file of the app takes from another one that does not have them.

    Python itself only notices when that line runs, which can be in the hands of the user.
    """
    dicFiles = {pthFile: Names(pthFile) for pthFile in (ROOT / "src").rglob("*.py")}

    def has(pthOther: Path, strName: str) -> bool:
        """If that file has it. A folder has its files as well."""
        if pthOther not in dicFiles or dicFiles[pthOther].blnOpen or strName in {*dicFiles[pthOther].setOwn, "*"}:
            return True
        pthInside = pthOther.parent / strName
        return pthOther.name == "__init__.py" and (pthInside.is_dir() or pthInside.with_suffix(".py").is_file())

    lstFound = []
    for pthFile, objFile in dicFiles.items():
        lstTaken = list(objFile.lstTaken)
        for objPart in ast.walk(objFile.objTree):
            if isinstance(objPart, ast.Attribute) and isinstance(objPart.value, ast.Name):
                pthOther = objFile.dicModules.get(objPart.value.id)
                lstTaken += [(pthOther, objPart.attr, objPart.lineno)] if pthOther else []
        lstFound += [
            f"{pthFile.relative_to(ROOT)}:{intLine}: {pthOther.relative_to(ROOT / 'src')} has nothing called {strName}"
            for pthOther, strName, intLine in lstTaken
            if not has(pthOther, strName)
        ]
    return sorted(set(lstFound))


def main() -> int:
    """Checks everything. The result is 1 when something is wrong, so that automatic checks stop."""
    lstFound = [strWords for pthFile in files() for strWords in check(pthFile)] + missing_names()
    print("\n".join(lstFound) if lstFound else "Every variable has a prefix and everything is explained.")
    return 1 if lstFound else 0


if __name__ == "__main__":
    sys.exit(main())
