"""How the finished program chooses what to open, and how it comes back when something new does not work."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from conftest import Bench
from xkpal import start
from xkpal.core import bundle, otherpython, pieces
from xkpal.core.download import DownloadError
from xkpal.core.parts import piece_updates
from xkpal.core.tasks import Task
from xkpal.start import BEFORE, MADE_FOR, NO_PYTHON, ON_PYTHON, REFUSED, TRIED, USE, Choice

NEEDS = 'requires-python = ">=3.13"\ndependencies = ["one>=1"]\n'


def make_app(pthApp: Path, strVersion: str, strNeeds: str = NEEDS) -> Path:
    """Lays out a version of the app."""
    (pthApp / "src" / "xkpal").mkdir(parents=True)
    (pthApp / "src" / "xkpal" / "__init__.py").write_text(f'__version__ = "{strVersion}"\n')
    (pthApp / "pyproject.toml").write_text(f"[project]\n{strNeeds}")
    return pthApp


@pytest.fixture
def pthHome(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A finished program of version 2.0.0 whose own Python is this one. Gives the folder for what is added later."""
    pthTop = tmp_path / "installed"
    make_app(pthTop / "app", "2.0.0")
    monkeypatch.setenv("XKPAL_DATA", str(tmp_path / "data"))
    monkeypatch.setattr(start, "finished_folder", lambda: pthTop)
    monkeypatch.setattr(start, "other_in_use", lambda: "")
    monkeypatch.setattr(bundle, "finished_folder", lambda: pthTop)
    monkeypatch.setattr(bundle, "__file__", str(pthTop / "app" / "src" / "xkpal" / "core" / "bundle.py"))
    return tmp_path / "data" / start.FOLDER


@pytest.fixture
def lstRuns(pthHome: Path, monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    """Every small job that was asked for. A folder called "broken" in a set of packages makes the trial fail."""
    lstRuns: list[list[str]] = []

    def run(lstCommand: list[str], _dblSeconds: float, **_dicMore: str) -> tuple[int, str]:
        """Does what the small jobs would do, without the web."""
        lstRuns.append(lstCommand[1:])
        if "--target" in lstCommand:
            Path(lstCommand[lstCommand.index("--target") + 1]).mkdir(parents=True)
        if "--try" in lstCommand:
            strApp = lstCommand[lstCommand.index("--try") + 1]
            return int((pthHome / strApp / "src" / "broken").exists()), "words"
        return 0, "one==1.5\n"

    monkeypatch.setattr(bundle, "_run", run)
    return lstRuns


def as_running(objChoice: Choice, pthHome: Path, objPatch: pytest.MonkeyPatch) -> None:
    """The app was opened with this."""
    pthApp = start.app_folder(objChoice.strApp)
    objPatch.setattr(bundle, "__file__", str(pthApp / "src" / "xkpal" / "core" / "bundle.py"))
    lstPlaces = [str(pthHome / objChoice.strParts)] if objChoice.strParts else []
    objPatch.setattr(sys, "path", [*lstPlaces, *(strPath for strPath in sys.path if str(pthHome) not in strPath)])


def test_without_notes_the_download_itself_is_used(pthHome: Path) -> None:
    assert start.usable(start.read_choice(USE)) == Choice()
    assert not start.failed()


@pytest.mark.parametrize("note", ["", "nothing", "[]", '{"strApp": "../evil", "strParts": "parts-a/.."}'])
def test_a_strange_note_counts_as_none(pthHome: Path, note: str) -> None:
    start.write(pthHome / USE, note)
    assert start.read_choice(USE) == Choice()


def test_a_newer_download_goes_before_what_was_added(pthHome: Path, tmp_path: Path) -> None:
    make_app(pthHome / "app-2.0.1", "2.0.1")
    objChoice = Choice("app-2.0.1")
    assert start.usable(objChoice) == objChoice
    (tmp_path / "installed/app/src/xkpal/__init__.py").write_text('__version__ = "2.1.0"\n')
    assert start.usable(objChoice) == Choice()


def test_packages_for_something_else_are_left_out(pthHome: Path) -> None:
    start.write(pthHome / "parts-a" / MADE_FOR, start.fingerprint(start.own_app()))
    assert start.usable(Choice("", "parts-a")) == Choice("", "parts-a")
    start.write(pthHome / "parts-a" / MADE_FOR, "another Python")
    assert start.usable(Choice("", "parts-a")) == Choice()


def test_a_new_version_is_tried_used_and_proven(
    pthHome: Path, lstRuns: list[list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pthNew = make_app(tmp_path / "new", "2.0.1")
    pthApp = bundle.take_in(pthNew, Task("Update"))
    assert pthApp == pthHome / "app-2.0.1"
    # It asks for the same packages, so none are fetched. It is only tried.
    assert [lstRun[1:4] for lstRun in lstRuns] == [["--try", "app-2.0.1", "-"]]
    assert not bundle.waiting()
    bundle.switch(pthApp)
    assert bundle.waiting()
    assert start.usable(start.read_choice(USE)) == Choice("app-2.0.1")
    as_running(Choice("app-2.0.1"), pthHome, monkeypatch)
    make_app(pthHome / "app-1.9.0", "1.9.0")
    bundle.prove()
    assert not (pthHome / BEFORE).exists()
    assert sorted(pthItem.name for pthItem in pthHome.iterdir()) == ["app-2.0.1", USE]


def test_other_needs_bring_their_own_packages(pthHome: Path, lstRuns: list[list[str]], tmp_path: Path) -> None:
    pthNew = make_app(tmp_path / "new", "2.1.0", NEEDS.replace("one>=1", "one>=2"))
    pthApp = bundle.take_in(pthNew, Task("Update"))
    assert "one>=2" in lstRuns[0]
    assert lstRuns[1][1:4] == ["--try", "app-2.1.0", "parts-a"]
    bundle.switch(pthApp)
    assert start.usable(start.read_choice(USE)) == Choice("app-2.1.0", "parts-a")


def test_a_version_that_does_not_work_is_not_kept(pthHome: Path, lstRuns: list[list[str]], tmp_path: Path) -> None:
    pthNew = make_app(tmp_path / "new", "2.0.1")
    (pthNew / "src" / "broken").touch()
    with pytest.raises(DownloadError, match="keeps what it has"):
        bundle.take_in(pthNew, Task("Update"))
    assert not (pthHome / "app-2.0.1").exists()
    assert start.usable(start.read_choice(USE)) == Choice()


def test_a_version_for_a_newer_python_says_what_to_do(pthHome: Path, lstRuns: list[list[str]], tmp_path: Path) -> None:
    pthNew = make_app(tmp_path / "new", "3.0.0", NEEDS.replace("3.13", "3.99"))
    with pytest.raises(DownloadError, match="Get the full download"):
        bundle.take_in(pthNew, Task("Update"))
    assert lstRuns == []


def test_newer_packages_go_in_the_set_that_is_not_in_use(
    pthHome: Path, lstRuns: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle.prepare(Task("Packages"))
    assert start.usable(start.read_choice(USE)) == Choice("", "parts-a")
    as_running(Choice("", "parts-a"), pthHome, monkeypatch)
    assert bundle.parts_folder() == pthHome / "parts-a"
    bundle.prove()
    bundle.prepare(Task("Packages"))
    assert start.usable(start.read_choice(USE)) == Choice("", "parts-b")
    assert start.read_choice(BEFORE) == Choice("", "parts-a")


def test_packages_that_do_not_work_are_remembered(
    pthHome: Path, lstRuns: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_tupWords: object) -> None:
        """Nothing works with these."""
        raise DownloadError("no")

    monkeypatch.setattr(bundle, "_try_out", fail)
    with pytest.raises(DownloadError):
        bundle.prepare(Task("Packages"))
    assert start.read(pthHome / REFUSED) == "one==1.5"
    assert not (pthHome / "parts-a").exists()
    assert not bundle.waiting()


def test_a_start_that_never_finished_is_undone(pthHome: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make_app(pthHome / "app-2.0.1", "2.0.1")
    start.write_choice(BEFORE, Choice())
    start.write_choice(USE, Choice("app-2.0.1"))
    lstOpened: list[tuple[Choice, list[str]]] = []
    monkeypatch.setattr(start, "_open", lambda objChoice, lstWords: lstOpened.append((objChoice, list(lstWords))) or 0)
    monkeypatch.setattr(sys, "argv", ["app", "--minimized"])
    assert start.main() == 0
    assert (pthHome / TRIED).exists()
    # A second start right away is only a second window. Later it means that the first one never ran well.
    assert start.main() == 0
    os.utime(pthHome / TRIED, (1, 1))
    assert start.main() == 0
    assert start.main() == 0
    assert lstOpened == [
        (Choice("app-2.0.1"), ["--minimized"]),
        (Choice("app-2.0.1"), ["--minimized"]),
        (Choice(), ["--minimized", "--update-failed"]),
        (Choice(), ["--minimized"]),
    ]


def test_an_old_try_does_not_count_for_a_new_version(pthHome: Path) -> None:
    """Something was opened and never proved itself. The next version still gets a try of its own."""
    pthApp = make_app(pthHome / "app-2.0.1", "2.0.1")
    start.write_choice(BEFORE, Choice())
    start.write(pthHome / TRIED, "")
    os.utime(pthHome / TRIED, (1, 1))
    assert start.failed()
    bundle.switch(pthApp)
    assert not start.failed() and start.read_choice(USE).strApp == "app-2.0.1"


def test_an_error_while_opening_goes_back_at_once(pthHome: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make_app(pthHome / "app-2.0.1", "2.0.1")
    start.write_choice(BEFORE, Choice())
    start.write_choice(USE, Choice("app-2.0.1"))
    lstAgain: list[list[str]] = []

    def broken(_objChoice: Choice, _lstWords: list[str]) -> int:
        """The app cannot even begin."""
        raise ImportError("a part is missing")

    monkeypatch.setattr(start, "_open", broken)
    monkeypatch.setattr(start, "_again", lambda lstWords, strFailed: lstAgain.append([*lstWords, strFailed]))
    monkeypatch.setattr(sys, "argv", ["app"])
    assert start.main() == 1
    assert lstAgain == [["--update-failed"]]
    assert start.read_choice(USE) == Choice()
    assert "a part is missing" in start.read(pthHome / start.RECORD)


def test_small_jobs_only_use_what_was_installed(pthHome: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    start.write_choice(USE, Choice("app-9"))
    lstOpened: list[object] = []
    monkeypatch.setattr(start, "_open", lambda *tupGiven: lstOpened.append(tupGiven) or 0)
    monkeypatch.setattr(sys, "argv", ["app", "--fixed", "--keep"])
    assert start.main() == 0
    assert lstOpened == [(Choice(), ["--keep"])]


# Another Python on this computer


@pytest.fixture
def pthLibrary(pthHome: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Python 3.15.3 came along, and this computer has 3.16.0. Gives the library of that one."""
    pthLibrary = tmp_path / "python316.dll"
    pthLibrary.write_bytes(b"library")
    objFound = otherpython.Found((3, 16, 0), str(tmp_path / "python316"), str(pthLibrary))
    monkeypatch.setattr(otherpython, "builtin_version", lambda: (3, 15, 3))
    monkeypatch.setattr(
        otherpython, "newest", lambda tupFrom=(3, 14, 0): objFound if objFound.tupVersion >= tupFrom else None
    )
    monkeypatch.setattr(bundle, "starter", lambda: tmp_path / "starter")
    monkeypatch.setattr(start, "_elevated", lambda: False)
    monkeypatch.setattr(sys, "argv", ["app"])
    return pthLibrary


@pytest.fixture
def lstOpened(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, object]]:
    """What the start did: opened the app here, or handed over to the other Python."""
    lstOpened: list[tuple[str, object]] = []
    monkeypatch.setattr(start, "_open", lambda objChoice, _lstWords: lstOpened.append(("here", objChoice)) or 0)
    monkeypatch.setattr(start, "_hand_over", lambda lstWords: lstOpened.append(("there", list(lstWords))))
    return lstOpened


def open_with(objPatch: pytest.MonkeyPatch, *strWords: str) -> int:
    """Opens the program with these words."""
    objPatch.setattr(sys, "argv", ["app", *strWords])
    return start.main()


def test_a_newer_python_is_tested_and_then_used(
    pthHome: Path, pthLibrary: Path, lstRuns: list[list[str]], lstOpened: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its packages are its own, the test runs inside the program people open, and the next start hands over."""
    objOther = bundle.find_python()
    assert objOther is not None and bundle.tested(objOther) is None and not bundle.try_python(objOther, Task("Python"))
    lstGet, lstTry = lstRuns
    assert lstGet[lstGet.index("--python") + 1] == objOther.strProgram and "--only-binary=:all:" in lstGet
    assert lstTry[:5] == [start.USE_PYTHON, str(pthLibrary), objOther.strProgram, "--try", "-"]
    objNew = Choice("", "parts-a", "3.16.0")
    assert start.usable(start.read_choice(USE)) == objNew and bundle.waiting()
    assert open_with(monkeypatch, "--minimized") == 0 and open_with(monkeypatch, ON_PYTHON, "--minimized") == 0
    assert lstOpened == [("there", ["--minimized"]), ("here", objNew)]
    # It is known now, so nobody tests it every day.
    assert bundle.tested(bundle.find_python()) == objOther
    # An older one than the built-in one is only used when somebody chose the computer's own.
    monkeypatch.setattr(otherpython, "builtin_version", lambda: (3, 16, 0))
    assert bundle.find_python() is None and bundle.find_python(blnAny=True) is not None
    assert bundle.leave_python() and not bundle.leave_python() and start.read_choice(USE) == Choice()


def test_one_that_fails_is_not_used_and_not_tried_every_day(
    pthHome: Path, pthLibrary: Path, lstRuns: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_tupWords: object) -> None:
        """A page does not open."""
        start.write(pthHome / "test.log", "Traceback\nImportError: a part is missing\n")
        raise DownloadError("The app did not work with it, so it keeps what it has.")

    monkeypatch.setattr(bundle, "_try_out", fail)
    assert bundle.try_python(bundle.find_python(), Task("Python")) == "ImportError: a part is missing"
    assert start.read_choice(USE) == Choice() and not (pthHome / "parts-a").exists()
    assert bundle.tested(bundle.find_python()).strWhy == "ImportError: a part is missing"
    # Another version of that Python deserves another test.
    pthLibrary.write_bytes(b"a newer library")
    assert bundle.tested(bundle.find_python()) is None


def test_the_choice_of_a_python(
    bench: Bench, pthHome: Path, pthLibrary: Path, lstRuns: list[list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whoever chose the computer's own hears why it is not used. The daily look does not repeat a bad test."""
    monkeypatch.setattr(pieces, "is_finished", lambda: True)
    objPart, objChoice = piece_updates.PieceUpdates(bench.objEngine), bench.objEngine.settings.objPieceUpdate
    assert objPart.try_python() == (True, "Python 3.16.0 passed the test. The app uses it from the next start on.")
    assert objPart.try_python() == (True, "")
    objChoice.strPython = "own"
    assert objPart.try_python() == (True, "The app uses its built-in Python from the next start on.")
    objChoice.strPython = "computer"
    monkeypatch.setattr(bundle, "try_python", lambda objOther, _objTask: start.write_other(objOther) or "ImportError: no")
    blnGood, strWords = objPart.try_python()
    assert not blnGood and "so the built-in one is used. ImportError: no" in strWords
    monkeypatch.setattr(otherpython, "newest", lambda *_: None)
    assert objPart.try_python()[1].startswith("There is no Python on this computer")


def test_it_comes_back_to_its_own_python(
    pthHome: Path, pthLibrary: Path, lstRuns: list[list[str]], lstOpened: list, monkeypatch: pytest.MonkeyPatch
) -> None:
    """When it cannot be loaded, was changed since the test, or the app runs as a service or as administrator."""
    assert not bundle.try_python(bundle.find_python(), Task("Python"))
    open_with(monkeypatch, "--service")
    assert lstOpened == [("here", Choice())] and not (pthHome / TRIED).exists() and not bundle.waiting()
    monkeypatch.setattr(start, "_elevated", lambda: True)
    open_with(monkeypatch)
    assert lstOpened.pop() == ("here", Choice())
    monkeypatch.setattr(start, "_elevated", lambda: False)
    bytBefore = pthLibrary.read_bytes()
    pthLibrary.write_bytes(b"updated by its maker")
    assert start.usable(start.read_choice(USE)) == Choice()
    pthLibrary.write_bytes(bytBefore)
    start.write_other(start.replace(start.read_other(), strSeal=start.seal(str(pthLibrary))))
    assert start.usable(start.read_choice(USE)).strPython == "3.16.0"
    monkeypatch.setattr(start, "_open", lambda _objChoice, lstWords: lstOpened.append(("here", list(lstWords))) or 0)
    open_with(monkeypatch, NO_PYTHON)
    assert lstOpened.pop() == ("here", [start.PYTHON_FAILED]) and start.read_other().strWhy == "It could not be loaded."
    assert open_with(monkeypatch, NO_PYTHON, "--try", "-", "-", "--self-test", "x") == 1


def test_this_very_python_can_be_looked_at() -> None:
    """The questions to a Python work for real. One without a library, or an unfinished one, is no candidate."""
    objFound = otherpython.look_at(sys.executable)
    assert objFound is None or objFound.tupVersion == sys.version_info[:3]
    assert otherpython.look_at("/nowhere/python3.99") is None
    assert otherpython.newest((3, 99, 0)) is None
