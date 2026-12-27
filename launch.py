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


def leave(words):
    print("\n" + words)
    if sys.stdin is not None and sys.stdin.isatty():
        input("\nPress Enter to close this window.")
    sys.exit(1)


def newer_python():
    """Another Python on this computer that is new enough, when this one is not."""
    for minor in range(20, OLDEST[1] - 1, -1):
        version = "3.%d" % minor
        command = ["py", "-" + version] if WINDOWS else ["python" + version]
        if shutil.which(command[0]) is None:
            continue
        test = subprocess.run([*command, "-c", ""], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        if test.returncode == 0:
            return command
    return None


def parts_wanted():
    """The Python in use and a fingerprint of the list of parts. A change in either means there is something to do."""
    return [sys.version.split()[0], hashlib.sha256((HERE / "pyproject.toml").read_bytes()).hexdigest()]


def install():
    done = HOME / "installed.txt"
    wanted = parts_wanted()
    have = done.read_text().split() if PYTHON.exists() and done.exists() else []
    if have == wanted:
        return
    print("Getting the app ready. This happens once, and again after some updates.")
    try:
        if have[:1] != wanted[:1]:
            shutil.rmtree(str(HOME), ignore_errors=True)
            subprocess.run([sys.executable, "-m", "venv", str(HOME)], check=True)
        pip = [str(PYTHON), "-m", "pip", "--disable-pip-version-check", "install", "--quiet"]
        subprocess.run([*pip, "--upgrade", "pip"], check=True)
        subprocess.run([*pip, "--editable", str(HERE)], check=True)
    except (OSError, subprocess.CalledProcessError):
        words = "The app's parts could not be installed. Check your internet connection, close the app if it is open, and try again."
        if not WINDOWS:
            words += "\nOn Debian and Ubuntu, this may also be needed first: sudo apt install python3-venv"
        leave(words)
    done.write_text("\n".join(wanted))


def start(arguments):
    program = PYTHON.with_name("pythonw.exe") if WINDOWS else PYTHON
    options = {"creationflags": 0x00000008 | 0x00000200} if WINDOWS else {"start_new_session": True}
    record = HOME / "start.log"
    with record.open("w") as log:
        app = subprocess.Popen(
            [str(program), "-m", "xkpal", *arguments],
            cwd=str(Path.home()),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            **options,
        )
    try:
        code = app.wait(6)
    except subprocess.TimeoutExpired:
        return
    if code:
        words = "The app closed as soon as it started.\n\n" + record.read_text(errors="replace")[-1500:].strip()
        if sys.platform.startswith("linux"):
            words += "\n\nOn Debian and Ubuntu, this often helps: sudo apt install libxcb-cursor0 libegl1"
        leave(words)


def main():
    os.chdir(str(HERE))
    if sys.version_info < OLDEST:
        better = newer_python()
        if better:
            sys.exit(subprocess.call([*better, str(HERE / "launch.py"), *sys.argv[1:]]))
        webbrowser.open(DOWNLOADS)
        leave(
            "This app needs Python %d.%d or newer, and this computer has %d.%d.\nGet the newest one from %s"
            % (*OLDEST, *sys.version_info[:2], DOWNLOADS)
        )
    install()
    start(sys.argv[1:])


if __name__ == "__main__":
    main()
