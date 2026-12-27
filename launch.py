"""Starts the app from a download of this project. It needs nothing but Python itself.

The first run makes a private folder called .venv next to this file and puts the app's parts in it.
Nothing is installed anywhere else, so deleting the project folder removes all of it.
"""

import hashlib
import os
import shutil
import subprocess
import sys
import webbrowser
from pathlib import Path

OLDEST = (3, 13)
HERE = Path(__file__).resolve().parent
HOME = HERE / ".venv"
WINDOWS = sys.platform == "win32"
PYTHON = HOME / ("Scripts/python.exe" if WINDOWS else "bin/python")
DOWNLOADS = "https://www.python.org/downloads/"


def leave(strWords):
    """Shows why the app cannot start and waits, so that the window does not close at once."""
    print("\n" + strWords)
    if sys.stdin is not None and sys.stdin.isatty():
        input("\nPress Enter to close this window.")
    sys.exit(1)


def newer_python():
    """Another Python on this computer that is new enough, when this one is not."""
    for intMinor in range(20, OLDEST[1] - 1, -1):
        strVersion = "3.%d" % intMinor
        lstCommand = ["py", "-" + strVersion] if WINDOWS else ["python" + strVersion]
        if shutil.which(lstCommand[0]) is None:
            continue
        objTest = subprocess.run([*lstCommand, "-c", ""], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        if objTest.returncode == 0:
            return lstCommand
    return None


def parts_wanted():
    """The Python in use and a fingerprint of the list of parts. A change in either means there is something to do."""
    return [sys.version.split()[0], hashlib.sha256((HERE / "pyproject.toml").read_bytes()).hexdigest()]


def install():
    """Downloads the parts the app needs, but only when something changed."""
    pthDone = HOME / "installed.txt"
    lstWanted = parts_wanted()
    lstHave = pthDone.read_text().split() if PYTHON.exists() and pthDone.exists() else []
    if lstHave == lstWanted:
        return
    print("Getting the app ready. This happens once, and again after some updates.")
    try:
        if lstHave[:1] != lstWanted[:1]:
            shutil.rmtree(str(HOME), ignore_errors=True)
            subprocess.run([sys.executable, "-m", "venv", str(HOME)], check=True)
        lstPip = [str(PYTHON), "-m", "pip", "--disable-pip-version-check", "install", "--quiet"]
        subprocess.run([*lstPip, "--upgrade", "pip"], check=True)
        subprocess.run([*lstPip, "--editable", str(HERE)], check=True)
    except (OSError, subprocess.CalledProcessError):
        strWords = "The app's parts could not be installed. Check your internet connection, close the app if it is open, and try again."
        if not WINDOWS:
            strWords += "\nOn Debian and Ubuntu, this may also be needed first: sudo apt install python3-venv"
        leave(strWords)
    pthDone.write_text("\n".join(lstWanted))


def start(tupArguments):
    """Starts the app on its own and watches the first seconds, so that a mistake is shown."""
    pthProgram = PYTHON.with_name("pythonw.exe") if WINDOWS else PYTHON
    dicOptions = {"creationflags": 0x00000008 | 0x00000200} if WINDOWS else {"start_new_session": True}
    pthRecord = HOME / "start.log"
    with pthRecord.open("w") as filLog:
        prcApp = subprocess.Popen(
            [str(pthProgram), "-m", "xkpal", *tupArguments],
            cwd=str(Path.home()),
            stdin=subprocess.DEVNULL,
            stdout=filLog,
            stderr=filLog,
            **dicOptions,
        )
    try:
        intCode = prcApp.wait(6)
    except subprocess.TimeoutExpired:
        return
    if intCode:
        strWords = "The app closed as soon as it started.\n\n" + pthRecord.read_text(errors="replace")[-1500:].strip()
        if sys.platform.startswith("linux"):
            strWords += "\n\nOn Debian and Ubuntu, this often helps: sudo apt install libxcb-cursor0 libegl1"
        leave(strWords)


def main():
    """Checks the Python version, gets the parts and starts the app."""
    os.chdir(str(HERE))
    if sys.version_info < OLDEST:
        lstBetter = newer_python()
        if lstBetter:
            sys.exit(subprocess.call([*lstBetter, str(HERE / "launch.py"), *sys.argv[1:]]))
        webbrowser.open(DOWNLOADS)
        leave(
            "This app needs Python %d.%d or newer, and this computer has %d.%d.\nGet the newest one from %s"
            % (*OLDEST, *sys.version_info[:2], DOWNLOADS)
        )
    install()
    start(sys.argv[1:])


if __name__ == "__main__":
    main()
