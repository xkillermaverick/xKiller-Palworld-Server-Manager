"""How the finished program chooses what to open, and how it comes back when something new does not work."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from xkpal import start
from xkpal.core import bundle
from xkpal.core.download import DownloadError
from xkpal.core.tasks import Task
from xkpal.start import BEFORE, MADE_FOR, REFUSED, TRIED, USE, Choice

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
    monkeypatch.setattr(start, "_again", lstAgain.append)
    monkeypatch.setattr(sys, "argv", ["app"])
    assert start.main() == 1
    assert lstAgain == [[]]
    assert start.read_choice(USE) == Choice()
    assert "a part is missing" in start.read(pthHome / start.RECORD)


def test_small_jobs_only_use_what_was_installed(pthHome: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    start.write_choice(USE, Choice("app-9"))
    lstOpened: list[object] = []
    monkeypatch.setattr(start, "_open", lambda *tupGiven: lstOpened.append(tupGiven) or 0)
    monkeypatch.setattr(sys, "argv", ["app", "--fixed", "--keep"])
    assert start.main() == 0
    assert lstOpened == [(Choice(), ["--keep"])]
