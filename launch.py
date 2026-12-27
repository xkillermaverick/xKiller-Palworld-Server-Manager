"""Starts the app from a download of this project. It needs nothing but Python itself.

The app's parts live in a private folder called .venv next to this file. Nothing is installed anywhere
else, so deleting the project folder removes all of it.

There is room for two sets of parts, called a and b. One is in use. An update goes into the other one,
is tried out there, and is only used from the next start on. When it does not work after all, the set
that did work is used again. The app itself is updated the same way: the old version is kept until the
new one has proven itself.
"""

import contextlib
import hashlib
import os
import shutil
import site
import subprocess
import sys
import tempfile
import time
import webbrowser
from pathlib import Path

OLDEST = (3, 13)
HERE = Path(__file__).resolve().parent
HOME = HERE / ".venv"
WINDOWS = sys.platform == "win32"
NAME = "xKiller Palworld Server Manager"
DOWNLOADS = "https://www.python.org/downloads/"
SETS = ("a", "b")

# Small notes in the .venv folder and in each set.
WHICH = HOME / "which.txt"  # the set in use
REFUSED = HOME / "refused.txt"  # the parts that did not work, so that they are not tried again
UPDATE = HOME / "update.txt"  # the folder of a new version of the app, waiting to be used
PREVIOUS = HOME / "previous"  # the version of the app before the last update
INSTALLED = "installed.txt"  # what a set was made for
TRIED = "tried.txt"  # the set was started, and has not proven itself yet
GOOD = "good.txt"  # the app ran well with this set. The app writes this itself.
# Started with one of these, there is no window, and often nobody who could press a button.
ALONE = {"--service", "--no-window", "--headless", "--at-boot"}
# These belong to the person who uses the app, so an update leaves them alone.
KEEP = {".venv", ".git", "portable.txt", "data"}


def say(strWords):
    """Shows what is happening. Without a black window there is nobody to show it to."""
    if sys.stdout is not None:
        print(strWords, flush=True)


def leave(strWords):
    """Shows why the app cannot start and waits, so that the window does not close at once."""
    say("\n" + strWords)
    if not ALONE.isdisjoint(sys.argv):
        sys.exit(1)
    if sys.stdin is not None and sys.stdin.isatty():
        input("\nPress Enter to close this window.")
    elif WINDOWS and sys.stdout is None:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, strWords, NAME, 0x30)
    elif not WINDOWS and "--prepare" not in sys.argv:
        # Opened from a menu, so there is no window yet to show it in.
        for lstShow in (
            ["zenity", "--error", "--no-markup", "--title", NAME, "--text", strWords],
            ["kdialog", "--title", NAME, "--error", strWords],
            ["notify-send", NAME, strWords],
        ):
            if shutil.which(lstShow[0]):
                subprocess.call(lstShow)
                break
    sys.exit(1)


def run(lstCommand, **dicOptions):
    """Runs a program and waits for it. Without a black window of its own, none should flash up either."""
    if WINDOWS and sys.stdout is None:
        dicOptions["creationflags"] = 0x08000000
    return subprocess.run([str(varPart) for varPart in lstCommand], **dicOptions)


def newer_python():
    """Another Python on this computer that is new enough, when this one is not."""
    for intMinor in range(20, OLDEST[1] - 1, -1):
        strVersion = "3.%d" % intMinor
        lstCommand = ["py", "-" + strVersion] if WINDOWS else ["python" + strVersion]
        if shutil.which(lstCommand[0]) is None:
            continue
        objTest = run([*lstCommand, "-c", ""], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        if objTest.returncode == 0:
            return lstCommand
    return None


# The two sets of parts


def read(pthNote):
    """What a small note says, or nothing when it is not there."""
    try:
        return pthNote.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def write(pthNote, strWords):
    """Writes a small note in one go, so that it is never half there."""
    pthNote.parent.mkdir(parents=True, exist_ok=True)
    pthNew = pthNote.with_name(pthNote.name + ".new")
    pthNew.write_text(strWords, encoding="utf-8")
    pthNew.replace(pthNote)


def python_in(strSet):
    """The Python that belongs to a set."""
    return HOME / strSet / ("Scripts/python.exe" if WINDOWS else "bin/python")


def in_use():
    """The set in use, or nothing on the very first start."""
    strSet = read(WHICH)
    return strSet if strSet in SETS and python_in(strSet).exists() else ""


def spare(strSet):
    """The other set."""
    return "b" if strSet == "a" else "a"


def wanted():
    """The Python in use and a fingerprint of the list of parts. A change in either means there is something to do."""
    return " ".join((sys.version.split()[0], hashlib.sha256((HERE / "pyproject.toml").read_bytes()).hexdigest()))


def works(strSet):
    """Says if the Python of a set still starts. It stops doing that when its own Python was removed."""
    if not strSet or not python_in(strSet).exists():
        return False
    objTest = run(
        [python_in(strSet), "-c", "import xkpal"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False
    )
    return objTest.returncode == 0


def build(strSet):
    """Makes a set from the beginning, with the newest parts this version of the app can use. Says if that worked."""
    pthSet = HOME / strSet
    shutil.rmtree(str(pthSet), ignore_errors=True)
    lstPip = [python_in(strSet), "-m", "pip", "--disable-pip-version-check", "install", "--quiet"]
    try:
        run([sys.executable, "-m", "venv", pthSet], check=True)
        run([*lstPip, "--upgrade", "pip"], check=True)
        run([*lstPip, "--editable", HERE], check=True)
    except (OSError, subprocess.CalledProcessError):
        return False
    write(pthSet / INSTALLED, wanted())
    return True


def failed(strSet):
    """Says if the last start with this set never got to the point where the app ran well."""
    pthTried = HOME / strSet / TRIED
    if (HOME / strSet / GOOD).exists() or not pthTried.exists():
        return False
    # A second server can be opened while the first window is still starting.
    return time.time() - pthTried.stat().st_mtime > 60


def list_parts(strSet):
    """The parts in a set with their versions, one on each line."""
    objList = run(
        [python_in(strSet), "-m", "pip", "--disable-pip-version-check", "freeze", "--exclude-editable"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return objList.stdout.decode("utf-8", "replace").strip()


def go_back(strSet):
    """Uses the other set again when it worked, and remembers which parts did not. Says if that was possible."""
    strOther = spare(strSet)
    if not (HOME / strOther / GOOD).exists() or not works(strOther):
        return False
    write(REFUSED, list_parts(strSet))
    write(WHICH, strOther)
    say("The newest parts did not work, so the ones from before are used again.")
    return True


def prepare():
    """Puts the newest parts in the spare set and tries them out. The app runs this while it is open.

    What it prints is read by the app, which shows it to the user.
    """
    strSet = spare(in_use())
    say("Downloading")
    if not build(strSet):
        leave("The newest parts could not be downloaded.")
    say("Trying them out")
    with tempfile.TemporaryDirectory(prefix="xkpal-", ignore_cleanup_errors=True) as strFolder:
        try:
            objTest = run(
                [python_in(strSet), "-m", "xkpal", "--self-test", strFolder],
                env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=240,
                check=False,
            )
            intCode, bytSaid = objTest.returncode, objTest.stdout
        except subprocess.TimeoutExpired as excError:
            intCode, bytSaid = 1, excError.stdout or b""
    if intCode:
        write(REFUSED, list_parts(strSet))
        write(HOME / "test.log", bytSaid.decode("utf-8", "replace")[-20000:])
        leave("The app did not work with the newest parts, so it keeps the ones it has.")
    write(WHICH, strSet)
    with contextlib.suppress(OSError):
        REFUSED.unlink()
    say("Ready")


def get_ready():
    """Chooses the set to start with, and makes one when there is none that fits."""
    if (HOME / "pyvenv.cfg").exists():
        # An early version had one set, right in this folder.
        shutil.rmtree(str(HOME), ignore_errors=True)
    strSet = in_use()
    # An update of the app itself is undone first. Only when there was none, the packages are to blame.
    if strSet and failed(strSet) and not put_app_back() and go_back(strSet):
        strSet = in_use()
    if strSet and read(HOME / strSet / INSTALLED) == wanted():
        return strSet
    strNew = spare(strSet)
    if read(HOME / strNew / INSTALLED) == wanted() and works(strNew):
        write(WHICH, strNew)
        return strNew
    say("Getting the app ready. This happens once, and again after some updates.")
    if build(strNew):
        write(WHICH, strNew)
        return strNew
    if works(strSet):
        say("The newest parts could not be downloaded, so the app starts with the ones it has.")
        return strSet
    strWords = (
        "The app's parts could not be installed. Check your internet connection, close the app if it is open, and try again."
    )
    if not WINDOWS:
        strWords += "\nOn Debian and Ubuntu, this may also be needed first: sudo apt install python3-venv"
    leave(strWords)


# A new version of the app itself


def swap_files(pthFrom, pthKept):
    """Moves the files of the app into pthKept and copies those from pthFrom into their place."""
    shutil.rmtree(str(pthKept), ignore_errors=True)
    pthKept.mkdir(parents=True)
    lstMoved = []
    try:
        for pthNew in sorted(pthFrom.iterdir()):
            if pthNew.name in KEEP:
                continue
            pthOld = HERE / pthNew.name
            if pthOld.exists():
                pthOld.rename(pthKept / pthNew.name)
            lstMoved.append(pthNew.name)
            if pthNew.is_dir():
                shutil.copytree(str(pthNew), str(pthOld))
            else:
                shutil.copy2(str(pthNew), str(pthOld))
    except OSError:
        for strName in lstMoved:
            pthPlace = HERE / strName
            if pthPlace.is_dir():
                shutil.rmtree(str(pthPlace), ignore_errors=True)
            elif pthPlace.exists():
                pthPlace.unlink()
            if (pthKept / strName).exists():
                (pthKept / strName).rename(pthPlace)
        return False
    for strName in ("Launcher.sh", "Launcher.command"):
        with contextlib.suppress(OSError):
            (HERE / strName).chmod(0o755)
    return True


def use_update():
    """Puts a new version of the app in place, when the app left one here. Gives what the app should tell."""
    pthNew = Path(read(UPDATE))
    if not UPDATE.exists():
        return []
    UPDATE.unlink()
    if not (pthNew / "launch.py").is_file() or not (pthNew / "src" / "xkpal").is_dir():
        return ["--update-failed"]
    if not swap_files(pthNew, PREVIOUS):
        return ["--update-failed"]
    # The new version has to prove itself again.
    for strSet in SETS:
        with contextlib.suppress(OSError):
            (HOME / strSet / GOOD).unlink()
        with contextlib.suppress(OSError):
            (HOME / strSet / TRIED).unlink()
    return ["--updated"]


def put_app_back():
    """Uses the version from before the last update again. Says if there was one."""
    if not (PREVIOUS / "launch.py").is_file():
        return False
    blnDone = swap_files(PREVIOUS, HOME / "failed")
    shutil.rmtree(str(HOME / "failed"), ignore_errors=True)
    shutil.rmtree(str(PREVIOUS), ignore_errors=True)
    if blnDone:
        say("The new version did not start, so the one from before is used again.")
    return blnDone


# Starting


def wait_for(intPid):
    """Waits until the app that asked for a restart has closed."""
    if WINDOWS:
        import ctypes

        # 0x00100000 is the right to wait for a program.
        intHandle = ctypes.windll.kernel32.OpenProcess(0x00100000, False, intPid)
        if intHandle:
            ctypes.windll.kernel32.WaitForSingleObject(intHandle, 60000)
            ctypes.windll.kernel32.CloseHandle(intHandle)
        return
    for _ in range(240):
        try:
            os.kill(intPid, 0)
        except OSError:
            return
        time.sleep(0.25)


def start(strSet, lstArguments):
    """Starts the app on its own and watches the first seconds. Gives what went wrong, or nothing."""
    pthPython = python_in(strSet)
    pthProgram = pthPython.with_name("pythonw.exe") if WINDOWS else pthPython
    dicOptions = {"creationflags": 0x00000008 | 0x00000200} if WINDOWS else {"start_new_session": True}
    pthRecord = HOME / "start.log"
    write(HOME / strSet / TRIED, "")
    with pthRecord.open("w") as filLog:
        prcApp = subprocess.Popen(
            [str(pthProgram), "-m", "xkpal", *lstArguments],
            cwd=str(Path.home()),
            stdin=subprocess.DEVNULL,
            stdout=filLog,
            stderr=filLog,
            **dicOptions,
        )
    try:
        intCode = prcApp.wait(6)
    except subprocess.TimeoutExpired:
        return ""
    if not intCode:
        with contextlib.suppress(OSError):
            (HOME / strSet / TRIED).unlink()
        return ""
    return pthRecord.read_text(errors="replace")[-1500:].strip() or "It gave the code %d." % intCode


def run_here(strSet, lstArguments):
    """Runs the app inside this program. A system that looks after a service has to see the same program all the time."""
    pthSet, lstBefore = HOME / strSet, list(sys.path)
    with contextlib.suppress(OSError):
        write(pthSet / TRIED, "")
    # The same things that the Python of the set would do when it starts.
    sys.prefix = sys.exec_prefix = str(pthSet)
    sys.executable = str(python_in(strSet))
    for pthPackages in (pthSet / "Lib" / "site-packages", *pthSet.glob("lib/python3*/site-packages")):
        if pthPackages.is_dir():
            site.addsitedir(str(pthPackages))
    # They count for more than what else is installed on this computer.
    lstNew = [strPath for strPath in sys.path if strPath not in lstBefore]
    sys.path[:] = [str(HERE / "src"), *lstNew, *(strPath for strPath in lstBefore if strPath != str(HERE))]
    sys.argv[1:] = lstArguments
    from xkpal.__main__ import main as run_app

    return run_app()


def main():
    """Checks the Python version, gets the parts and starts the app."""
    os.chdir(str(HERE))
    lstArguments = sys.argv[1:]
    if sys.version_info < OLDEST:
        lstBetter = newer_python()
        if lstBetter:
            sys.exit(subprocess.call([*lstBetter, str(HERE / "launch.py"), *lstArguments]))
        webbrowser.open(DOWNLOADS)
        leave(
            "This app needs Python %d.%d or newer, and this computer has %d.%d.\nGet the newest one from %s"
            % (*OLDEST, *sys.version_info[:2], DOWNLOADS)
        )
    if lstArguments == ["--prepare"]:
        prepare()
        return
    if lstArguments[:1] == ["--after"]:
        wait_for(int(lstArguments[1]))
        del lstArguments[:2]
    lstArguments = [*use_update(), *lstArguments]
    strSet = get_ready()
    if not ALONE.isdisjoint(lstArguments):
        sys.exit(run_here(strSet, lstArguments))
    strProblem = start(strSet, lstArguments)
    # What ran well before is not to blame, so then nothing is put back.
    blnNew = not (HOME / strSet / GOOD).exists()
    if strProblem and blnNew and (put_app_back() or go_back(strSet)):
        strSet = get_ready()
        strProblem = start(strSet, [strWord for strWord in lstArguments if strWord != "--updated"] + ["--update-failed"])
    if strProblem:
        strWords = "The app closed as soon as it started.\n\n" + strProblem
        if sys.platform.startswith("linux"):
            strWords += "\n\nOn Debian and Ubuntu, this often helps: sudo apt install libxcb-cursor0 libegl1"
        leave(strWords)


if __name__ == "__main__":
    main()
