"""Tries the updates of a finished program, for real: newer packages, a new version, and one that is broken.

    <program folder>/python/bin/python3 tools/try_app.py     run it with the Python of the finished program

The app's own tests do the same with stand-ins. This one uses the real files, so it also shows that nothing is missing.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(sys.base_prefix).parent
sys.path[:0] = [str(HERE / "app" / "src"), str(Path(__file__).parent)]
sys.stdout.reconfigure(line_buffering=True)

import real_player  # noqa: E402
import signing  # noqa: E402

from xkpal import start  # noqa: E402
from xkpal.core import bundle, ownfiles, paths  # noqa: E402
from xkpal.core.download import DownloadError  # noqa: E402
from xkpal.core.tasks import Task  # noqa: E402
from xkpal.start import Choice  # noqa: E402

VERSION = "99.0.0"


def copy_as(pthTo: Path, strMore: str = "") -> Path:
    """A copy of the app that says it is much newer. With the secret key it is signed like a real one."""
    shutil.copytree(HERE / "app", pthTo)
    pthFile = pthTo / "src" / "xkpal" / "__init__.py"
    strText = pthFile.read_text(encoding="utf-8")
    pthFile.write_text(re.sub(r'__version__ = ".+"', f'__version__ = "{VERSION}"', strText) + strMore, encoding="utf-8")
    pthAssets = pthFile.parent / "assets"
    (pthAssets / ownfiles.LIST).write_text(json.dumps(ownfiles.fingerprints(pthFile.parent)), encoding="utf-8")
    if (pthSign := pthAssets / ownfiles.SIGN).is_file():
        bytSign, _bytPublic = signing.sign(ownfiles.sign_words((pthAssets / ownfiles.LIST).read_bytes()))
        pthSign.write_bytes(base64.b64encode(bytSign))
    return pthTo


def open_app(pthTest: Path) -> str:
    """Opens the finished program as a user would, but as a test that closes by itself. Gives what it said."""
    objDone = subprocess.run(
        [str(paths.starter()), "--self-test", str(pthTest)],
        capture_output=True,
        timeout=300,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        check=False,
    )
    strSaid = (objDone.stdout + objDone.stderr).decode("utf-8", "replace")
    strSaid += "\n".join(pthLog.read_text(encoding="utf-8") for pthLog in (pthTest / "logs").glob("*.log"))
    if objDone.returncode:
        print(strSaid[-6000:])
        raise SystemExit(f"The program ended with {objDone.returncode}.")
    return strSaid


def expect(blnTrue: bool, strWhat: str) -> None:
    """Says that something works, or stops."""
    if not blnTrue:
        raise SystemExit(f"NOT RIGHT: {strWhat}")
    print("Right:", strWhat)


def main() -> None:
    """Goes through everything once, in a folder that is thrown away."""
    with tempfile.TemporaryDirectory(prefix="xkpal-try-", ignore_cleanup_errors=True) as strFolder:
        pthWork = Path(strFolder)
        os.environ["XKPAL_DATA"] = str(pthWork / "data")
        expect(paths.is_finished(), "this is a finished program")
        expect(paths.starter().is_file(), "the program people open is there")
        try:
            bundle.prepare(Task("Packages"))
        except DownloadError:
            print(start.read(start.home() / "test.log")[-6000:])
            raise
        expect(start.usable(start.read_choice(start.USE)) == Choice("", "parts-a"), "newer packages are ready to be used")
        strOwn = ".".join(map(str, start.version_in(start.own_app())))
        expect(f"{paths.PROGRAM} {strOwn}" in open_app(pthWork / "one"), "it opens with the newer packages")
        pthApp = bundle.take_in(copy_as(pthWork / "new"), Task("Update"))
        bundle.switch(pthApp)
        expect(f"{paths.PROGRAM} {VERSION}" in open_app(pthWork / "two"), "it opens as the new version")
        # Something breaks it after it was tried: a full disk, or a program that deletes files.
        (pthApp / "src" / "xkpal" / "__main__.py").unlink()
        subprocess.run([str(paths.starter()), "--self-test", str(pthWork / "three")], timeout=120, check=False)
        expect(not start.read_choice(start.USE).strApp, "a broken version is left alone after one try")
        expect(f"{paths.PROGRAM} {strOwn}" in open_app(pthWork / "four"), "it opens as what was installed")
        try:
            bundle.take_in(copy_as(pthWork / "bad", "\nraise ValueError('broken on purpose')\n"), Task("Update"))
        except DownloadError as excError:
            expect("keeps what it has" in str(excError), "a version that cannot run is refused")
        else:
            expect(False, "a version that cannot run is refused")
        # Somebody changes the program itself: a file that is there, and one more that would take the place of Python's own.
        pthCode = HERE / "app" / "src"
        if os.access(pthCode, os.W_OK):
            changed_by_hand(pthCode, pthWork, strOwn)
        expect(not (strWrong := real_player.plays(pthWork / "tools")), strWrong or "the video player is fetched and plays")


def changed_by_hand(pthCode: Path, pthWork: Path, strOwn: str) -> None:
    """Changes the code of the program, and of an update. Neither may run."""
    bytRight = (pthCode / "xkpal/core/proof.py").read_bytes()
    (pthCode / "xkpal/core/proof.py").write_bytes(bytRight + b"\nprint('changed on purpose')\n")
    (pthCode / "tomllib.py").write_text("raise ValueError('not the real one')\n", encoding="utf-8")
    strSaid = open_app(pthWork / "five")
    expect("changed on purpose" not in strSaid and "were changed" in strSaid, "changed program files do not run")
    expect((pthCode / "xkpal/core/proof.py").read_bytes() == bytRight, "the originals are back")
    expect(not (pthCode / "tomllib.py").exists(), "a file that does not belong there is gone")
    expect(len(list((HERE / "app" / "changed files").rglob("*.py"))) == 2, "what was changed is kept beside the app")
    shutil.rmtree(HERE / "app" / "changed files")
    if (pthCode / "xkpal/assets" / ownfiles.SIGN).is_file():
        pthApp = bundle.take_in(copy_as(pthWork / "sealed"), Task("Update"))
        bundle.switch(pthApp)
        with (pthApp / "src/xkpal/core/proof.py").open("a", encoding="utf-8") as filCode:
            filCode.write("\nprint('changed on purpose')\n")
        strSaid = open_app(pthWork / "six")
        expect(f"{paths.PROGRAM} {strOwn}" in strSaid and "changed on purpose" not in strSaid, "nor does a changed update")


if __name__ == "__main__":
    main()
