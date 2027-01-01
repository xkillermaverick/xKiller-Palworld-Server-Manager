"""Opens the finished program: the one people install, or carry with them on a stick.

What was installed is never changed. A new version of the app, and newer packages for it, are put in a folder called
"program" among the app's own files. Here it is decided which of them to open. When a new one does not work, the one
from before is used again, and what came with the download is always there as the last resort.

This file only uses what comes with Python, because it has to work when everything else is broken.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import tomllib
import traceback
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from . import libraries, services
from .core import ownfiles
from .core.paths import appimage, builtin_python, default_data_folder, finished_folder, starter

NAME = "xKiller Outpost"
WINDOWS = sys.platform == "win32"
FOLDER = "program"
APP, PARTS = "app-", "parts-"
REPAIRED = "_repaired"  # Belongs to the name of a version that takes the place of the same one, because that was changed.

# Small notes in that folder.
USE = "use.json"  # what to open
BEFORE = "before.json"  # what was opened before the last change, until the change has proven itself
TRIED = "tried.txt"  # the change was opened, and has not proven itself yet
REFUSED = "refused.txt"  # the packages that did not work, so that they are not tried again
PYTHON = "python.json"  # another Python on this computer, and how the test with it ended
RECORD = "start.log"  # why the last start failed
MADE_FOR = "made-for.txt"  # in each set of packages: what it was made for

# Words between this file and the small program people open (packaging/starter.c).
USE_PYTHON, ON_PYTHON, NO_PYTHON = "--use-python", "--on-python", "--no-python"
APP_CHANGED = "--app-changed"  # the newer version is not as its makers published it, so the installed one runs
PYTHON_FAILED = "--python-failed"  # the app has to say that it went back to the Python that came along

# Started with one of these, the app shows no window at all.
SILENT = {"--service", "--no-window", "--headless", "--at-boot"}

PATIENCE = 60  # Seconds. A second server can be opened while the first window is still starting.


@dataclass(frozen=True, slots=True)
class Choice:
    """What to open: names of folders in the program folder. Nothing means what came with the download."""

    strApp: str = ""
    strParts: str = ""
    # The version of another Python on this computer. Everything about it is in a note of its own.
    strPython: str = ""


@dataclass(frozen=True, slots=True)
class Other:
    """Another Python on this computer, and how the test with it ended."""

    strVersion: str
    strProgram: str
    strLibrary: str
    strSeal: str  # How the library looked at the time of the test. Another look means it has to be tested again.
    strMadeFor: str  # The app and the download it was tested with.
    strWhy: str = ""  # Why it is not used. Nothing means that everything worked.


def home() -> Path:
    """The folder with what was added later."""
    return default_data_folder() / FOLDER


def own_app() -> Path:
    """The app that came with the download."""
    return (finished_folder() or Path(__file__).parents[2].parent) / "app"


def app_folder(strApp: str) -> Path:
    """The folder of a version of the app."""
    return home() / strApp if strApp else own_app()


# Notes


def read(pthNote: Path) -> str:
    """What a small note says, or nothing when it is not there."""
    try:
        return pthNote.read_text(encoding="utf-8").strip()
    except (OSError, ValueError):
        return ""


def write(pthNote: Path, strWords: str) -> None:
    """Writes a small note in one go, so that it is never half there."""
    pthNote.parent.mkdir(parents=True, exist_ok=True)
    pthNew = pthNote.with_name(pthNote.name + ".new")
    pthNew.write_text(strWords, encoding="utf-8")
    pthNew.replace(pthNote)


def read_choice(strNote: str) -> Choice:
    """The choice in a note. Only plain names count, never a path."""
    try:
        dicNote = json.loads(read(home() / strNote))
        strApp, strParts = str(dicNote["strApp"]), str(dicNote["strParts"])
        strPython = str(dicNote.get("strPython", ""))
    except (ValueError, KeyError, TypeError):
        return Choice()
    return Choice(
        strApp if re.fullmatch(rf"{APP}[\w.]+", strApp, re.ASCII) else "",
        strParts if re.fullmatch(rf"{PARTS}[ab]", strParts) else "",
        strPython if re.fullmatch(r"3\.\d+\.\d+", strPython, re.ASCII) else "",
    )


def write_choice(strNote: str, objChoice: Choice) -> None:
    """Writes a choice down."""
    write(home() / strNote, json.dumps(asdict(objChoice)))


def read_other() -> Other | None:
    """What is known about another Python on this computer."""
    try:
        return Other(**json.loads(read(home() / PYTHON)))
    except (ValueError, TypeError):
        return None


def write_other(objOther: Other) -> None:
    """Writes down how the test with another Python ended."""
    write(home() / PYTHON, json.dumps(asdict(objOther)))


def seal(strLibrary: str) -> str:
    """How a library looks from outside. An update of that Python changes it."""
    try:
        objLook = Path(strLibrary).stat()
    except OSError:
        return ""
    return f"{objLook.st_size}-{objLook.st_mtime_ns}"


def other_in_use() -> str:
    """The version of the other Python that runs the app now. Nothing when it is the one that came along."""
    pthTop = finished_folder()
    if pthTop is None or Path(sys.base_prefix).parent == pthTop:
        return ""
    return ".".join(map(str, sys.version_info[:3]))


# What can be used


def version_in(pthApp: Path) -> tuple[int, ...]:
    """The version of the app in a folder, as numbers. Nothing when there is no app."""
    mchVersion = re.search(r'^__version__ = "(\d+(?:\.\d+)*)"', read(pthApp / "src" / "xkpal" / "__init__.py"), re.MULTILINE)
    return tuple(map(int, mchVersion[1].split("."))) if mchVersion else ()


def needs(pthApp: Path) -> list[str]:
    """The packages a version of the app asks for."""
    try:
        return sorted(tomllib.loads(read(pthApp / "pyproject.toml"))["project"]["dependencies"])
    except (ValueError, KeyError, TypeError):
        return []


def fingerprint(pthApp: Path, strPython: str = "") -> str:
    """What a set of packages is made for: the Python, this download and what the app asks for."""
    lstAll = [strPython or sys.version, str(version_in(own_app())), *needs(pthApp)]
    return hashlib.sha256("\n".join(lstAll).encode()).hexdigest()


def usable(objChoice: Choice) -> Choice:
    """Leaves out what cannot be used any more. After a newer download was installed, that one counts."""
    tupChosen, tupOwn = version_in(home() / objChoice.strApp), version_in(own_app())
    blnRepaired = REPAIRED in objChoice.strApp and tupChosen == tupOwn
    strApp = objChoice.strApp if tupChosen > tupOwn or blnRepaired else ""
    strPython, strFor = objChoice.strPython, fingerprint(app_folder(strApp), objChoice.strPython)
    blnFits = not objChoice.strParts or read(home() / objChoice.strParts / MADE_FOR) == strFor
    if strPython:
        objOther = read_other()
        if objOther is None or (objOther.strVersion, objOther.strMadeFor, objOther.strWhy) != (strPython, strFor, ""):
            return Choice(strApp)
        if not blnFits or objOther.strSeal != seal(objOther.strLibrary):
            return Choice(strApp)
    return Choice(strApp, objChoice.strParts if blnFits else "", strPython)


def untouched(objChoice: Choice) -> bool:
    """Says if the version that was chosen is as its makers published it. A copy somebody built for themselves has no
    signature, and asks for none.
    """
    pthApp = app_folder(objChoice.strApp)
    blnSigned = (own_app() / "src" / "xkpal" / "assets" / ownfiles.SIGN).is_file()
    return not (objChoice.strApp and blnSigned and pthApp.is_dir()) or ownfiles.genuine(pthApp, services.UPDATE_KEYS)


def failed() -> bool:
    """Says if the last change was opened, and never got to the point where the app ran well."""
    pthTried = home() / TRIED
    try:
        return (home() / BEFORE).is_file() and time.time() - pthTried.stat().st_mtime > PATIENCE
    except OSError:
        return False


def go_back(strWhy: str = "") -> str:
    """Uses what was used before the last change. Without a note about that, it is what came with the download.

    ``strWhy`` is what went wrong. Gives the word that tells the app what happened, so that it can tell the user.
    """
    objOther = read_other()
    blnPython = objOther is not None and bool(read_choice(USE).strPython)
    if objOther is not None and blnPython and not objOther.strWhy:
        write_other(replace(objOther, strWhy=strWhy or "It closed by itself."))
    write_choice(USE, read_choice(BEFORE))
    settle()
    return PYTHON_FAILED if blnPython else "--update-failed"


def settle() -> None:
    """The last change is over: it has proven itself, or it was undone."""
    for strNote in (BEFORE, TRIED):
        with contextlib.suppress(OSError):
            (home() / strNote).unlink()


# Opening it


def wait_for(intPid: int) -> None:
    """Waits until the app that asked for a restart has closed."""
    if WINDOWS:
        import ctypes

        objKernel32 = ctypes.WinDLL("kernel32")
        objKernel32.OpenProcess.restype = ctypes.c_void_p
        # 0x00100000 is the right to wait for a program.
        ptrProgram = ctypes.c_void_p(objKernel32.OpenProcess(0x00100000, False, intPid))
        if ptrProgram:
            objKernel32.WaitForSingleObject(ptrProgram, 60000)
            objKernel32.CloseHandle(ptrProgram)
        return
    for _ in range(240):
        try:
            os.kill(intPid, 0)
        except OSError:
            return
        time.sleep(0.25)


def tell(strWords: str, blnSilent: bool = False) -> None:
    """Shows why the app cannot start. There is no window yet to show it in."""
    if sys.stderr is not None:
        print(strWords, file=sys.stderr, flush=True)
    if blnSilent:
        return
    if WINDOWS:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, strWords, NAME, 0x10030)
        return
    strAlert = f"on run argv\ndisplay alert {json.dumps(NAME)} message (item 1 of argv) as warning\nend run"
    for lstShow in (
        ["osascript", "-e", strAlert, strWords],
        ["zenity", "--error", "--no-markup", "--title", NAME, "--text", strWords],
        ["kdialog", "--title", NAME, "--error", strWords],
        ["notify-send", NAME, strWords],
    ):
        if shutil.which(lstShow[0]):
            subprocess.call(lstShow)
            return


def _open(objChoice: Choice, lstWords: list[str]) -> int:
    """Runs the app inside this program, with the packages that belong to it."""
    pthSource = app_folder(objChoice.strApp) / "src"
    # The folder of this file goes: it belongs to the version that came with the download.
    sys.path[:] = [strPath for strPath in sys.path if Path(strPath or ".") != own_app() / "src"]
    if objChoice.strParts:
        sys.path.insert(0, str(home() / objChoice.strParts))
    elif other_in_use():
        # A newer version of the same Python can use the packages that came with the download.
        sys.path[:0] = [str(pthPackages) for pthPackages in _own_packages()]
    sys.path.insert(0, str(pthSource))
    if objChoice.strApp:
        for strName in [strName for strName in sys.modules if strName.partition(".")[0] == "xkpal"]:
            del sys.modules[strName]
    sys.argv[1:] = lstWords
    from xkpal.__main__ import main as run_app

    return run_app()


def _own_packages() -> list[Path]:
    """The folder with the packages that came with the download."""
    pthPython = builtin_python().parent
    return [pthPython / "Lib/site-packages"] if WINDOWS else list(pthPython.parent.glob("lib/python3.*/site-packages"))


def _elevated() -> bool:
    """Says if the app may do everything on this computer. Then it only runs on the Python that came with it."""
    if WINDOWS:
        import ctypes

        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    return os.geteuid() == 0


def stays(lstWords: list[str]) -> bool:
    """Says if this copy only ever runs on the Python that came along: as a service, as administrator, as an AppImage."""
    return not SILENT.isdisjoint(lstWords) or _elevated() or appimage() is not None


def _hand_over(lstWords: list[str]) -> None:
    """Opens the program people see once more, on the other Python. On Linux and a Mac it takes the place of this one."""
    objOther = read_other()
    assert objOther is not None
    lstCommand = [str(starter()), USE_PYTHON, objOther.strLibrary, objOther.strProgram, *lstWords]
    if not WINDOWS:
        os.execv(lstCommand[0], lstCommand)  # noqa: S606
    import ctypes

    objNew = subprocess.Popen(lstCommand, close_fds=True)
    # The new one takes the place of this one in front, too.
    ctypes.windll.user32.AllowSetForegroundWindow(objNew.pid)


def _again(lstWords: list[str], strFailed: str) -> None:
    """Opens the program once more, now that something else will be used."""
    lstKept = [
        strWord for strWord in lstWords if strWord not in ("--updated", "--update-failed", APP_CHANGED, PYTHON_FAILED)
    ]
    varOptions = {"creationflags": 0x00000008 | 0x00000200} if WINDOWS else {"start_new_session": True}
    subprocess.Popen(
        [str(starter()), "--after", str(os.getpid()), *lstKept, strFailed],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **varOptions,
    )


def _in_words(strProblem: str) -> str:
    """Why the app did not start, and what helps when that is known."""
    if strLibrary := libraries.missing(strProblem):
        return (
            f"The app could not start, because this Linux does not have {strLibrary}.\n\n"
            "The package made for your system brings everything it needs. "
            "Without a screen, start the app with --no-window."
        )
    return f"The app could not start.\n\n{strProblem[-1200:].strip()}"


def main() -> int:
    """Decides what to open and opens it."""
    lstWords = sys.argv[1:]
    strLoaded = lstWords.pop(0) if lstWords[:1] in ([ON_PYTHON], [NO_PYTHON]) else ""
    if lstWords[:1] == ["--after"] and len(lstWords) > 1:
        wait_for(int(lstWords[1]))
        del lstWords[:2]
    if lstWords[:1] == ["--fixed"]:
        # For small jobs and services: only what was installed, never what was added later.
        return _open(Choice(), lstWords[1:])
    # Without a window there is nobody to press OK, and whatever started the app starts it again.
    blnSilent = not SILENT.isdisjoint(lstWords)
    if sys.platform == "linux" and not blnSilent:
        libraries.lend((finished_folder() or Path()) / libraries.FOLDER)
    if lstWords[:1] == ["--try"]:
        # The app tries something new with this, before it is chosen.
        if strLoaded == NO_PYTHON:
            return 1
        return _open(Choice(lstWords[1].strip("-") and lstWords[1], lstWords[2].strip("-") and lstWords[2]), lstWords[3:])
    objChoice = Choice()
    with contextlib.suppress(OSError):
        if failed() or strLoaded == NO_PYTHON:
            lstWords.append(go_back("It could not be loaded." if strLoaded == NO_PYTHON else ""))
        if not untouched(objWanted := read_choice(USE)):
            write_choice(USE, replace(objWanted, strApp=""))
            settle()
            lstWords.append(APP_CHANGED)
        objChoice = usable(read_choice(USE))
        if objChoice.strPython and strLoaded != ON_PYTHON and stays(lstWords):
            # Not a try, so a note about one would later look as if it had failed.
            objChoice = Choice(objChoice.strApp)
        elif (home() / BEFORE).is_file():
            write(home() / TRIED, "")
    try:
        if objChoice.strPython and strLoaded != ON_PYTHON:
            _hand_over(lstWords)
            return 0
        return _open(objChoice, lstWords)
    except Exception:
        strProblem = traceback.format_exc()
        with contextlib.suppress(OSError):
            write(home() / RECORD, strProblem)
            if objChoice != Choice():
                strFailed = go_back(strProblem.strip().splitlines()[-1][:300])
                if not blnSilent:
                    _again(lstWords, strFailed)
                    return 1
        tell(_in_words(strProblem), blnSilent)
        return 1
