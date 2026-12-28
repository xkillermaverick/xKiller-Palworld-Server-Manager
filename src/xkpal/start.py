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
from dataclasses import asdict, dataclass
from pathlib import Path

from . import libraries
from .core.paths import default_data_folder, finished_folder, starter

NAME = "xKiller Palworld Server Manager"
WINDOWS = sys.platform == "win32"
FOLDER = "program"
APP, PARTS = "app-", "parts-"
REPAIRED = "_repaired"  # Belongs to the name of a version that takes the place of the same one, because that was changed.

# Small notes in that folder.
USE = "use.json"  # what to open
BEFORE = "before.json"  # what was opened before the last change, until the change has proven itself
TRIED = "tried.txt"  # the change was opened, and has not proven itself yet
REFUSED = "refused.txt"  # the packages that did not work, so that they are not tried again
RECORD = "start.log"  # why the last start failed
MADE_FOR = "made-for.txt"  # in each set of packages: what it was made for

# Started with one of these, the app shows no window at all.
SILENT = {"--service", "--no-window", "--headless", "--at-boot"}

PATIENCE = 60  # Seconds. A second server can be opened while the first window is still starting.


@dataclass(frozen=True, slots=True)
class Choice:
    """What to open: names of folders in the program folder. Nothing means what came with the download."""

    strApp: str = ""
    strParts: str = ""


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
    except (ValueError, KeyError, TypeError):
        return Choice()
    return Choice(
        strApp if re.fullmatch(rf"{APP}[\w.]+", strApp, re.ASCII) else "",
        strParts if re.fullmatch(rf"{PARTS}[ab]", strParts) else "",
    )


def write_choice(strNote: str, objChoice: Choice) -> None:
    """Writes a choice down."""
    write(home() / strNote, json.dumps(asdict(objChoice)))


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


def fingerprint(pthApp: Path) -> str:
    """What a set of packages is made for: this Python, this download and what the app asks for."""
    lstAll = [sys.version, str(version_in(own_app())), *needs(pthApp)]
    return hashlib.sha256("\n".join(lstAll).encode()).hexdigest()


def usable(objChoice: Choice) -> Choice:
    """Leaves out what cannot be used any more. After a newer download was installed, that one counts."""
    tupChosen, tupOwn = version_in(home() / objChoice.strApp), version_in(own_app())
    blnRepaired = REPAIRED in objChoice.strApp and tupChosen == tupOwn
    strApp = objChoice.strApp if tupChosen > tupOwn or blnRepaired else ""
    blnFits = read(home() / objChoice.strParts / MADE_FOR) == fingerprint(app_folder(strApp))
    return Choice(strApp, objChoice.strParts if objChoice.strParts and blnFits else "")


def failed() -> bool:
    """Says if the last change was opened, and never got to the point where the app ran well."""
    pthTried = home() / TRIED
    try:
        return (home() / BEFORE).is_file() and time.time() - pthTried.stat().st_mtime > PATIENCE
    except OSError:
        return False


def go_back() -> None:
    """Uses what was used before the last change. Without a note about that, it is what came with the download."""
    write_choice(USE, read_choice(BEFORE))
    settle()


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
    sys.path.insert(0, str(pthSource))
    if objChoice.strApp:
        for strName in [strName for strName in sys.modules if strName.partition(".")[0] == "xkpal"]:
            del sys.modules[strName]
    sys.argv[1:] = lstWords
    from xkpal.__main__ import main as run_app

    return run_app()


def _again(lstWords: list[str]) -> None:
    """Opens the program once more, now that something else will be used."""
    lstKept = [strWord for strWord in lstWords if strWord not in ("--updated", "--update-failed")]
    varOptions = {"creationflags": 0x00000008 | 0x00000200} if WINDOWS else {"start_new_session": True}
    subprocess.Popen(
        [str(starter()), "--after", str(os.getpid()), *lstKept, "--update-failed"],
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
        return _open(Choice(lstWords[1].strip("-") and lstWords[1], lstWords[2].strip("-") and lstWords[2]), lstWords[3:])
    objChoice = Choice()
    with contextlib.suppress(OSError):
        if failed():
            go_back()
            lstWords.append("--update-failed")
        objChoice = usable(read_choice(USE))
        if (home() / BEFORE).is_file():
            write(home() / TRIED, "")
    try:
        return _open(objChoice, lstWords)
    except Exception:
        strProblem = traceback.format_exc()
        with contextlib.suppress(OSError):
            write(home() / RECORD, strProblem)
            if objChoice != Choice():
                go_back()
                if not blnSilent:
                    _again(lstWords)
                    return 1
        tell(_in_words(strProblem), blnSilent)
        return 1
