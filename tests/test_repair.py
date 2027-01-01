"""Putting a changed or damaged copy right: the changed files alone, or the whole app."""

from __future__ import annotations

import base64
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any

import pytest

from conftest import Bench, spin, until, words
from test_start import as_running, lstRuns, make_app, pthHome  # noqa: F401
from test_updater import github, web  # noqa: F401
from xkpal import HOMEPAGE, REPOSITORY, __version__, start
from xkpal.core import bundle, ownfiles, repair
from xkpal.core.download import DownloadError
from xkpal.core.parts import updater
from xkpal.core.paths import AppPaths
from xkpal.core.tasks import Task
from xkpal.start import REPAIRED, Choice

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import signing

RIGHT = {"__init__.py": "same\n", "core/a.py": "one\n", "core/b.py": "two\n", "assets/c.json": "{}\n"}
RELEASE = f"https://api.github.com/repos/{REPOSITORY}/releases/tags/v{__version__}"
FILE = f"{HOMEPAGE}/releases/download/v{__version__}/a.zip"


def lay_out(pthApp: Path) -> Path:
    """A small app with its list, as a release has it."""
    for strName, strText in RIGHT.items():
        (pthApp / strName).parent.mkdir(parents=True, exist_ok=True)
        (pthApp / strName).write_text(strText)
    (pthApp / "assets" / ownfiles.LIST).write_text(json.dumps(ownfiles.fingerprints(pthApp)))
    return pthApp


def packed(pthApp: Path) -> bytes:
    """The package of that app on GitHub."""
    filData = io.BytesIO()
    with zipfile.ZipFile(filData, "w") as filArchive:
        filArchive.writestr("xKiller Outpost/launch.py", "start\n")
        for pthFile in pthApp.rglob("*"):
            if pthFile.is_file():
                strName = pthFile.relative_to(pthApp).as_posix()
                filArchive.write(pthFile, f"xKiller Outpost/src/xkpal/{strName}")
    return filData.getvalue()


@pytest.fixture
def pthApp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, web: dict[str, Any]) -> Path:  # noqa: F811
    """The app in use, and the same version on GitHub."""
    bytPackage = packed(lay_out(tmp_path / "github"))
    web[RELEASE], web[FILE] = github(bytPackage, __version__), bytPackage
    pthMade = lay_out(tmp_path / "used" / "src" / "xkpal")
    monkeypatch.setattr(repair, "asset", lambda strName: pthMade / "assets" / strName)
    return pthMade


def put_right(pthFolder: Path) -> int:
    """Replaces the changed files."""
    (pthFolder / "data").mkdir(exist_ok=True)
    return repair.mend(AppPaths(pthFolder / "data"), Task("Repair"))


def test_only_the_changed_files_are_replaced(pthApp: Path, tmp_path: Path) -> None:
    (pthApp / "core/a.py").write_text("changed\n")
    (pthApp / "core/b.py").unlink()
    (pthApp / "core/more.py").write_text("more\n")
    dblSame = (pthApp / "assets/c.json").stat().st_mtime_ns
    assert put_right(tmp_path) == 3
    objNow = ownfiles.look(pthApp / "assets" / ownfiles.LIST)
    assert objNow.blnPublished and not objNow.tupChanged and not (pthApp / "core/more.py").exists()
    assert (pthApp / "assets/c.json").stat().st_mtime_ns == dblSame
    # Nobody loses what they wrote themselves.
    (pthKept,) = (tmp_path / "data" / "changed-files").iterdir()
    assert (pthKept / "core/a.py").read_text() == "changed\n" and (pthKept / "core/more.py").read_text() == "more\n"
    # Nothing of the download is left.
    assert not [pthFile for pthFile in (tmp_path / "data" / "downloads").rglob("*") if pthFile.is_file()]


def test_a_list_that_hides_the_change_does_not_help(pthApp: Path, tmp_path: Path) -> None:
    (pthApp / "core/a.py").write_text("changed\n")
    (pthApp / "assets" / ownfiles.LIST).write_text(json.dumps(ownfiles.fingerprints(pthApp)))
    assert put_right(tmp_path) == 2
    assert (pthApp / "core/a.py").read_text() == RIGHT["core/a.py"]


def test_an_original_that_is_not_right_changes_nothing(
    pthApp: Path,
    tmp_path: Path,
    web: dict[str, Any],  # noqa: F811
) -> None:
    (pthApp / "core/a.py").write_text("changed\n")
    bytRight = web[FILE]
    web[FILE] = bytRight[:-1] + b"x"
    with pytest.raises(DownloadError):
        put_right(tmp_path)
    # A release without a list, or with one that does not fit, is no original.
    (tmp_path / "github/core/a.py").write_text("other\n")
    bytOdd = packed(tmp_path / "github")
    web[RELEASE], web[FILE] = github(bytOdd, __version__), bytOdd
    with pytest.raises(DownloadError, match="Replace the whole app"):
        put_right(tmp_path)
    del web[RELEASE]
    with pytest.raises(DownloadError):
        put_right(tmp_path)
    assert (pthApp / "core/a.py").read_text() == "changed\n"


def test_only_the_last_repairs_are_kept(pthApp: Path, tmp_path: Path) -> None:
    for intOne in range(8):
        (tmp_path / "data" / "changed-files" / f"2026-01-0{intOne + 1} 00.00.00").mkdir(parents=True)
    (pthApp / "core/a.py").write_text("changed\n")
    put_right(tmp_path)
    lstKept = sorted(pthOne.name for pthOne in (tmp_path / "data" / "changed-files").iterdir())
    assert len(lstKept) == 5 and lstKept[0] == "2026-01-05 00.00.00"


def test_the_whole_app_comes_from_github_alone(web: dict[str, Any], tmp_path: Path) -> None:  # noqa: F811
    bytPackage = packed(lay_out(tmp_path / "github"))
    web[updater.GITHUB], web[FILE] = github(bytPackage, __version__), bytPackage
    objPaths = AppPaths(tmp_path / "data")
    pthNew = repair.whole(objPaths, Task("Repair"))
    assert (pthNew / "src/xkpal/core/a.py").read_text() == "one\n"
    # The website is not needed for it, so a block or a hack does not get in the way.
    assert web["asked"] == [updater.GITHUB, FILE]
    # Older than this one is no repair.
    web[updater.GITHUB] = github(bytPackage, "1.0.0")
    with pytest.raises(DownloadError):
        repair.whole(objPaths, Task("Repair"))


def test_a_finished_program_gets_the_same_version_beside_it(
    pthHome: Path,  # noqa: F811
    lstRuns: list[list[str]],  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pthNew = make_app(tmp_path / "new", "2.0.0")
    pthFirst = bundle.take_in(pthNew, Task("Repair"), blnRepair=True)
    assert pthFirst.name == f"app-2.0.0{REPAIRED}" and lstRuns
    # It is used although it is not newer, which an update has to be.
    assert start.usable(Choice(pthFirst.name)) == Choice(pthFirst.name)
    as_running(Choice(pthFirst.name), pthHome, monkeypatch)
    pthSecond = bundle.take_in(pthNew, Task("Repair"), blnRepair=True)
    assert pthSecond.name == f"app-2.0.0{REPAIRED}_again" and pthFirst.exists()
    as_running(Choice(pthSecond.name), pthHome, monkeypatch)
    assert bundle.take_in(pthNew, Task("Repair"), blnRepair=True) == pthFirst
    # A newer download that was installed since then goes first.
    (start.own_app() / "src/xkpal/__init__.py").write_text('__version__ = "2.1.0"\n')
    assert start.usable(Choice(pthFirst.name)) == Choice()


# In the window


@pytest.fixture
def changed_window(bench: Bench, window: Any, pthApp: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """A window of an app that somebody changed."""
    fncLook = ownfiles.look
    monkeypatch.setattr(
        ownfiles, "look", lambda pthList=pthApp / "assets" / ownfiles.LIST, **dicMore: fncLook(pthList, **dicMore)
    )
    (pthApp / "core/a.py").write_text("changed\n")
    # It is noticed without the website.
    bench.objEngine.settings.objRemote.blnOffline = True
    bench.objEngine.objWebsite._dblOwn = 0.0
    until(lambda: bench.objEngine.objWebsite.changed)
    window._refresh()
    return window


def pressed(frmWindow: Any, strText: str) -> None:
    """Presses a button of the line at the top."""
    from PySide6.QtWidgets import QPushButton

    lstFound = [btnOne for btnOne in frmWindow.wgtStanding.findChildren(QPushButton) if btnOne.text() == strText]
    lstFound[0].click()


def test_the_app_offers_to_repair_itself(
    bench: Bench,
    changed_window: Any,
    pthApp: Path,
    answers: list[Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from PySide6.QtWidgets import QApplication

    from xkpal.core import pieces

    lstStarts: list[str] = []
    monkeypatch.setattr(pieces, "can_replace_app", lambda: True)
    monkeypatch.setattr(pieces, "restart", lambda strProfile: lstStarts.append(strProfile))
    monkeypatch.setattr(QApplication, "quit", lambda: None)
    assert "changed or damaged" in words(changed_window)
    answers.append(lambda objAsk: "core/a.py" in words(objAsk) and not objAsk.blnWhole)
    pressed(changed_window, "Repair the app")
    spin(lambda: bool(lstStarts))
    assert (pthApp / "core/a.py").read_text() == "one\n"
    assert "The app was repaired" in bench.titles()


def test_somebody_can_keep_their_own_changes(bench: Bench, changed_window: Any, pthApp: Path) -> None:
    pressed(changed_window, "Keep it")
    spin(lambda: "changed or damaged" not in words(changed_window))
    objWebsite = bench.objEngine.objWebsite
    assert not objWebsite.changed
    objWebsite.compare()
    assert not objWebsite.changed
    # Another change is another question.
    (pthApp / "core/b.py").write_text("changed too\n")
    objWebsite.compare()
    assert objWebsite.changed


def test_a_copy_made_with_git_is_left_to_git(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    assert not repair.can_mend()


def test_only_what_the_makers_signed_is_genuine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An update that somebody changed afterwards is not used. A copy that somebody built for themselves asks for nothing."""
    # Made up for this test. The usual lines around a key are left out.
    strPem = base64.b64encode(bytes.fromhex("302e020100300506032b657004220420") + bytes(range(32))).decode()
    pthCode = lay_out(tmp_path / "data" / start.FOLDER / "app-9.9" / "src" / "xkpal")
    pthUpdate, pthOwn = pthCode.parents[1], lay_out(tmp_path / "own" / "app" / "src" / "xkpal")
    bytSign, bytPublic = signing.sign(ownfiles.sign_words((pthCode / "assets" / ownfiles.LIST).read_bytes()), strPem)
    tupKeys = (bytPublic.hex(),)
    monkeypatch.setattr(start.services, "UPDATE_KEYS", tupKeys)
    monkeypatch.setattr(start, "own_app", lambda: tmp_path / "own" / "app")
    monkeypatch.setattr(start, "default_data_folder", lambda: tmp_path / "data")
    objChoice = Choice("app-9.9")

    assert not ownfiles.genuine(pthUpdate, tupKeys)
    assert start.untouched(objChoice), "This copy was built by somebody, so its updates are their business"
    (pthOwn / "assets" / ownfiles.SIGN).write_text("signed")
    assert not start.untouched(objChoice)
    (pthCode / "assets" / ownfiles.SIGN).write_bytes(base64.b64encode(bytSign))
    assert ownfiles.genuine(pthUpdate, tupKeys) and start.untouched(objChoice)
    assert not ownfiles.genuine(pthUpdate), "signed by somebody else"
    (pthCode / "assets" / "c.json").write_text("{1}")
    assert start.untouched(objChoice), "Colors and words are no code"
    (pthCode / "core" / "c.py").write_text("more\n")
    assert not start.untouched(objChoice)
    (pthCode / "core" / "c.py").unlink()
    (pthCode / "core" / "a.py").write_text("another one\n")
    assert not start.untouched(objChoice)
    assert start.untouched(Choice()) and start.untouched(Choice("app-8.8"))


def test_the_originals_come_back_out_of_the_spare(tmp_path: Path) -> None:
    """What the small program people open starts when it found changed files. Nothing of the person is lost."""
    pthSource = tmp_path / "app" / "src"
    lay_out(pthSource / "xkpal")
    pthRight = lay_out(tmp_path / "right")
    (pthSource / "xkpal" / "core" / "a.py").write_text("mine\n")
    (pthSource / "xkpal" / "core" / "b.py").unlink()
    (pthSource / "json.py").write_text("in the place of another\n")
    (pthSource / "notes.txt").write_text("no code\n")
    pthSpare = tmp_path / "original.zip"
    with zipfile.ZipFile(pthSpare, "w") as filSpare:
        filSpare.write(Path(__file__).parents[1] / "packaging" / "putback.py", "__main__.py")
        for strName in RIGHT:
            filSpare.write(pthRight / strName, f"src/xkpal/{strName}")
    subprocess.run([sys.executable, "-I", str(pthSpare), str(tmp_path)], check=True)
    assert {strName: (pthSource / "xkpal" / strName).read_text() for strName in RIGHT} == RIGHT
    assert not (pthSource / "json.py").exists() and (pthSource / "notes.txt").exists()
    lstKept = sorted(pthFile.name for pthFile in (tmp_path / "app" / "changed files").rglob("*.py"))
    assert lstKept == ["a.py", "json.py"]
