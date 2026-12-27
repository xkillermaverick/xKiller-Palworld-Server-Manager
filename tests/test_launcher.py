"""The launcher's two sets of parts, and going back to what worked. Nothing is downloaded here."""

from __future__ import annotations

import importlib.util
import os
import sys
import time
from pathlib import Path
from types import ModuleType

import pytest

from xkpal.core import pieces

PROJECT = Path(__file__).resolve().parent.parent


@pytest.fixture
def objLauncher(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """launch.py in a project folder of its own, where making a set only lays out empty files."""
    pthHome = tmp_path / "project"
    (pthHome / "src" / "xkpal").mkdir(parents=True)
    (pthHome / "src" / "xkpal" / "__init__.py").write_text("old")
    (pthHome / "launch.py").write_text("old")
    (pthHome / "pyproject.toml").write_text("old")
    objSpec = importlib.util.spec_from_file_location("launch_for_tests", PROJECT / "launch.py")
    assert objSpec is not None and objSpec.loader is not None
    objModule = importlib.util.module_from_spec(objSpec)
    objSpec.loader.exec_module(objModule)
    pthVenv = pthHome / ".venv"
    dicPlaces = {
        "HERE": pthHome,
        "HOME": pthVenv,
        "WHICH": pthVenv / "which.txt",
        "REFUSED": pthVenv / "refused.txt",
        "UPDATE": pthVenv / "update.txt",
        "PREVIOUS": pthVenv / "previous",
    }
    for strName, pthPlace in dicPlaces.items():
        monkeypatch.setattr(objModule, strName, pthPlace)

    def build(strSet: str) -> bool:
        """Lays out a set without downloading anything."""
        pthPython = objModule.python_in(strSet)
        pthPython.parent.mkdir(parents=True, exist_ok=True)
        pthPython.touch()
        for strNote in ("good.txt", "tried.txt"):
            (pthVenv / strSet / strNote).unlink(missing_ok=True)
        objModule.write(pthVenv / strSet / "installed.txt", objModule.wanted())
        return True

    monkeypatch.setattr(objModule, "build", build)
    monkeypatch.setattr(objModule, "works", lambda strSet: bool(strSet) and objModule.python_in(strSet).exists())
    monkeypatch.setattr(objModule, "list_parts", lambda _strSet: "PySide6_Essentials==9.0.0\npsutil==8.0.0")
    return objModule


def tried_long_ago(objModule: ModuleType, strSet: str) -> None:
    """A set that was started and never got to the point where the app ran well."""
    pthTried = objModule.HOME / strSet / "tried.txt"
    pthTried.touch()
    os.utime(pthTried, (time.time() - 600, time.time() - 600))


def test_the_first_start_makes_a_set_and_keeps_it(objLauncher: ModuleType) -> None:
    strFirst = objLauncher.get_ready()
    assert strFirst == objLauncher.in_use()
    assert objLauncher.get_ready() == strFirst


def test_new_parts_that_do_not_work_are_undone_and_remembered(objLauncher: ModuleType) -> None:
    strFirst = objLauncher.get_ready()
    (objLauncher.HOME / strFirst / "good.txt").touch()
    strSecond = objLauncher.spare(strFirst)
    objLauncher.build(strSecond)
    objLauncher.write(objLauncher.WHICH, strSecond)
    assert objLauncher.get_ready() == strSecond
    tried_long_ago(objLauncher, strSecond)
    assert objLauncher.get_ready() == strFirst
    assert "psutil==8.0.0" in objLauncher.REFUSED.read_text()


def test_a_second_window_does_not_count_as_a_failed_start(objLauncher: ModuleType) -> None:
    strFirst = objLauncher.get_ready()
    (objLauncher.HOME / strFirst / "tried.txt").touch()
    assert not objLauncher.failed(strFirst)


def test_an_app_update_takes_its_place_and_can_be_undone(objLauncher: ModuleType, tmp_path: Path) -> None:
    strFirst = objLauncher.get_ready()
    (objLauncher.HOME / strFirst / "good.txt").touch()
    pthMine = objLauncher.HERE / "data" / "settings.json"
    pthMine.parent.mkdir()
    pthMine.write_text("mine")
    pthNew = tmp_path / "new"
    (pthNew / "src" / "xkpal").mkdir(parents=True)
    (pthNew / "data").mkdir()
    (pthNew / "data" / "settings.json").write_text("theirs")
    for strName in ("launch.py", "pyproject.toml", "src/xkpal/__init__.py"):
        (pthNew / strName).write_text("new")
    objLauncher.write(objLauncher.UPDATE, str(pthNew))
    assert objLauncher.use_update() == ["--updated"]
    assert objLauncher.use_update() == []
    pthPart = objLauncher.HERE / "src" / "xkpal" / "__init__.py"
    assert (pthPart.read_text(), pthMine.read_text()) == ("new", "mine")
    strSecond = objLauncher.get_ready()
    assert strSecond != strFirst
    # The new version never ran well, so the app and the parts from before come back together.
    tried_long_ago(objLauncher, strSecond)
    assert objLauncher.get_ready() == strFirst
    assert (pthPart.read_text(), pthMine.read_text()) == ("old", "mine")


def test_an_update_that_is_not_this_app_is_refused(objLauncher: ModuleType, tmp_path: Path) -> None:
    objLauncher.write(objLauncher.UPDATE, str(tmp_path / "nothing"))
    assert objLauncher.use_update() == ["--update-failed"]
    assert (objLauncher.HERE / "launch.py").read_text() == "old"


def test_a_full_disk_leaves_the_app_as_it_was(
    objLauncher: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pthNew = tmp_path / "new"
    (pthNew / "src" / "xkpal").mkdir(parents=True)
    (pthNew / "launch.py").write_text("new")

    def no_space(*_tupArguments: object, **_dicOptions: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(objLauncher.shutil, "copytree", no_space)
    assert not objLauncher.swap_files(pthNew, objLauncher.PREVIOUS)
    assert (objLauncher.HERE / "launch.py").read_text() == "old"
    assert (objLauncher.HERE / "src" / "xkpal" / "__init__.py").read_text() == "old"


def test_the_app_and_the_launcher_agree(objLauncher: ModuleType, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    strFirst = objLauncher.get_ready()
    monkeypatch.setattr(sys, "prefix", str(objLauncher.HOME / strFirst))
    assert pieces.home() == objLauncher.HERE
    assert not pieces.waiting()
    objLauncher.PREVIOUS.mkdir()
    pieces.prove()
    assert (objLauncher.HOME / strFirst / "good.txt").exists()
    assert not objLauncher.PREVIOUS.exists()
    objLauncher.build(objLauncher.spare(strFirst))
    objLauncher.write(objLauncher.WHICH, objLauncher.spare(strFirst))
    assert pieces.waiting()
    monkeypatch.setattr(pieces.subprocess, "Popen", lambda *_tupWords, **_dicOptions: None)
    pieces.use_update(tmp_path / "new version")
    assert objLauncher.read(objLauncher.UPDATE) == str(tmp_path / "new version")
    objLauncher.write(objLauncher.REFUSED, objLauncher.list_parts("a"))
    assert pieces.refused([pieces.Piece("PySide6-Essentials", "6.12.1", "9.0.0"), pieces.Piece("psutil", "8.0.0", "8.0.0")])
    assert not pieces.refused([pieces.Piece("PySide6-Essentials", "6.12.1", "9.0.1")])
