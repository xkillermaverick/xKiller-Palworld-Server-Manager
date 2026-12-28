"""Updates for the finished program: a new version of the app, and newer packages for it.

What was installed stays as it is. New things are put beside each other in the app's own files, tried out there, and
only used from the next start on. xkpal/start.py opens them, and goes back when they do not work.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .. import start
from ..start import APP, BEFORE, MADE_FOR, PARTS, REFUSED, REPAIRED, USE, Choice
from .download import DownloadError
from .files import remove_tree
from .paths import finished_folder
from .tasks import Task

HIDDEN = 0x08000000 if sys.platform == "win32" else 0  # Windows opens no black window for a program started with this.
MINUTES = 60
# What belongs to a version of the app. The rest of a download is only for people who run it with their own Python.
KEEPS = ("src", "pyproject.toml", "LICENSE", "COMMERCIAL-USE.md", "THIRD-PARTY.md", "README.md")


def running() -> Choice:
    """What this copy of the app was opened with."""
    pthHome, pthOwn = start.home(), Path(__file__).parents[3]
    strParts = next((Path(strPath).name for strPath in sys.path if strPath and Path(strPath).parent == pthHome), "")
    return Choice(pthOwn.name if pthOwn.parent == pthHome else "", strParts if strParts.startswith(PARTS) else "")


def parts_folder() -> Path | None:
    """The packages that were added later and are in use now."""
    strParts = running().strParts
    return start.home() / strParts if strParts else None


def waiting() -> bool:
    """Says if something newer is ready and will be used from the next start on."""
    return start.usable(start.read_choice(USE)) != running()


def _python(*varWords: object) -> list[str]:
    """A command for the Python that came with the program."""
    return [sys.executable, *(str(varWord) for varWord in varWords)]


def _run(lstCommand: list[str], dblSeconds: float, **dicMore: str) -> tuple[int, str]:
    """Runs a small job without a window. Gives its code and what it said."""
    try:
        objDone = subprocess.run(
            lstCommand,
            env={**os.environ, **dicMore},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=dblSeconds,
            check=False,
            creationflags=HIDDEN,
        )
    except subprocess.TimeoutExpired as excError:
        return 1, (excError.stdout or b"").decode("utf-8", "replace")
    except OSError as excError:
        return 1, str(excError)
    return objDone.returncode, objDone.stdout.decode("utf-8", "replace")


def _get_parts(pthApp: Path, objTask: Task) -> str:
    """Puts the newest packages for a version of the app in the spare set. Gives the name of that set."""
    objNow, pthHome = running(), start.home()
    strSet = f"{PARTS}b" if objNow.strParts == f"{PARTS}a" else f"{PARTS}a"
    if start.read_choice(USE).strParts == strSet:
        # That set was waiting to be used. It is about to be replaced, so for now nothing is waiting.
        start.write_choice(USE, objNow)
        start.settle()
    objTask.update("Downloading the packages")
    remove_tree(pthHome / strSet)
    lstPip = _python("-m", "pip", "--disable-pip-version-check", "install", "--quiet", "--upgrade", "--no-warn-conflicts")
    intCode, strSaid = _run([*lstPip, "--target", str(pthHome / strSet), *start.needs(pthApp)], 20 * MINUTES)
    if intCode:
        remove_tree(pthHome / strSet)
        raise DownloadError(f"The newest packages could not be downloaded. {_last_line(strSaid)}".strip())
    start.write(pthHome / strSet / MADE_FOR, start.fingerprint(pthApp))
    return strSet


def _last_line(strSaid: str) -> str:
    """The last thing a small job said, which is most often why it failed."""
    lstLines = [strLine.strip() for strLine in strSaid.splitlines() if strLine.strip()]
    return lstLines[-1][:300] if lstLines else ""


def _try_out(objChoice: Choice, objTask: Task) -> None:
    """Opens every page once in a second copy that nobody sees. Raises DownloadError when that does not work."""
    pthTop = finished_folder()
    assert pthTop is not None
    objTask.update("Trying it out")
    with tempfile.TemporaryDirectory(prefix="xkpal-", ignore_cleanup_errors=True) as strFolder:
        lstTry = ["--try", objChoice.strApp or "-", objChoice.strParts or "-", "--self-test", strFolder]
        intCode, strSaid = _run(
            _python(pthTop / "app" / "src" / "start_app.py", *lstTry), 4 * MINUTES, QT_QPA_PLATFORM="offscreen"
        )
    if intCode:
        start.write(start.home() / "test.log", strSaid[-20000:])
        raise DownloadError("The app did not work with it, so it keeps what it has.")


def _choose(objChoice: Choice) -> None:
    """Uses something from the next start on, and remembers what was used until now."""
    # An older change that never proved itself must not make this one look as if it had failed.
    start.settle()
    start.write_choice(BEFORE, running())
    start.write_choice(USE, objChoice)


def prepare(objTask: Task) -> None:
    """Gets the newest packages and tries them out. The app keeps running on the ones it has."""
    strApp = running().strApp
    objChoice = Choice(strApp, _get_parts(start.app_folder(strApp), objTask))
    try:
        _try_out(objChoice, objTask)
    except DownloadError:
        pthSet = start.home() / objChoice.strParts
        _intCode, strList = _run(
            _python("-m", "pip", "--disable-pip-version-check", "freeze", "--path", pthSet), 2 * MINUTES
        )
        start.write(start.home() / REFUSED, strList)
        remove_tree(pthSet)
        raise
    _choose(objChoice)
    (start.home() / REFUSED).unlink(missing_ok=True)


def take_in(pthNew: Path, objTask: Task, *, blnRepair: bool = False) -> Path:
    """Puts an unpacked new version of the app beside the one in use, and tries it out. Gives its folder.

    A repair brings the same version again. It gets a name of its own, because the one in use cannot be replaced.
    """
    tupVersion = start.version_in(pthNew)
    _check_python(pthNew)
    strApp = APP + ".".join(map(str, tupVersion))
    if blnRepair:
        strApp += REPAIRED if running().strApp != strApp + REPAIRED else f"{REPAIRED}_again"
    pthApp = start.home() / strApp
    if not tupVersion or pthApp == Path(__file__).parents[3]:
        raise DownloadError("The update does not say which version it is, or it is the one in use.")
    remove_tree(pthApp)
    pthApp.mkdir(parents=True)
    try:
        for strName in KEEPS:
            pthPart = pthNew / strName
            if pthPart.is_dir():
                shutil.copytree(pthPart, pthApp / strName)
            elif pthPart.is_file():
                shutil.copy2(pthPart, pthApp / strName)
        objNow = running()
        strParts = objNow.strParts
        if start.needs(pthApp) != start.needs(start.app_folder(objNow.strApp)):
            strParts = _get_parts(pthApp, objTask)
        _try_out(Choice(strApp, strParts), objTask)
    except (OSError, DownloadError) as excError:
        remove_tree(pthApp)
        raise DownloadError(f"The update was not used. {excError}") from excError
    return pthApp


def _check_python(pthNew: Path) -> None:
    """A new version may need a newer Python than the one that came with this download."""
    mchNeeds = re.search(r'requires-python = ">=(\d+)\.(\d+)"', start.read(pthNew / "pyproject.toml"))
    if mchNeeds and (int(mchNeeds[1]), int(mchNeeds[2])) > sys.version_info[:2]:
        raise DownloadError(
            f"This version needs Python {mchNeeds[1]}.{mchNeeds[2]}, and this download brought {platform.python_version()}. "
            "Get the full download from the project page. Your settings stay."
        )


def switch(pthApp: Path) -> None:
    """Uses a version that take_in has tried out, from the next start on."""
    strNow = running().strParts
    lstSets = [strNow, f"{PARTS}b" if strNow == f"{PARTS}a" else f"{PARTS}a", ""]
    strWanted = start.fingerprint(pthApp)
    strParts = next(
        (strSet for strSet in lstSets if strSet and start.read(start.home() / strSet / MADE_FOR) == strWanted), ""
    )
    _choose(Choice(pthApp.name, strParts))


def prove() -> None:
    """The app runs well. So what it was opened with can be trusted, and everything older can go."""
    objNow = running()
    if start.usable(start.read_choice(USE)) != objNow:
        # Something newer is waiting. What is used now has to stay until that one has proven itself.
        return
    start.settle()
    pthHome = start.home()
    if not pthHome.is_dir():
        return
    for pthItem in pthHome.iterdir():
        if pthItem.name.startswith((APP, PARTS)) and pthItem.name not in (objNow.strApp, objNow.strParts):
            remove_tree(pthItem)
