"""The program of a game server on every system: it writes to its log, hears what is typed, and closes when it is asked."""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from xkpal.core.games.catalog import Game
from xkpal.core.games.console import fresh
from xkpal.core.games.runner import Runner
from xkpal.core.layout import WINDOWS

# Says what it hears, and writes its world down when somebody presses Ctrl+C. It reads beside its main work, as servers
# do: on Windows a program that only waits for a line hears Ctrl+C no sooner than with the next line.
_SCRIPT = """
import os, sys, threading, time
from pathlib import Path
def read():
    for strLine in sys.stdin:
        print("heard", strLine.strip(), flush=True)
        if strLine.strip() == "go":
            os._exit(7)
threading.Thread(target=read, daemon=True).start()
print("ready", sys.argv[1], flush=True)
try:
    while True:
        time.sleep(0.1)
except KeyboardInterrupt:
    Path(sys.argv[1]).write_text("saved", "utf-8")
    os._exit(0)
"""


def _wait(fncIs: Callable[[], object]) -> bool:
    """Waits a while until something is so."""
    dblEnd = time.monotonic() + 20
    while time.monotonic() < dblEnd:
        if fncIs():
            return True
        time.sleep(0.05)
    return False


def _make(pthHere: Path, **dicMore: object) -> Runner:
    """A server whose program is Python."""
    pthPython = Path(sys.executable)
    objGame = Game({"id": "sample", "name": "Sample", "win": pthPython.name, "linux": pthPython.name, **dicMore})
    (pthHere / "server.py").write_text(_SCRIPT, "utf-8")
    return Runner(objGame, pthPython.parent, pthHere / "own")


@pytest.fixture
def started(tmp_path: Path) -> Iterator[Runner]:
    """One that runs."""
    if sys.platform == "darwin":
        pytest.skip("No server here has a program for a Mac")
    objRunner = _make(tmp_path)
    objRunner.start(["-u", str(tmp_path / "server.py"), str(tmp_path / "world.txt")], {"SAMPLE": "yes"})
    yield objRunner
    objRunner.end()


def test_it_says_hears_and_closes(started: Runner, tmp_path: Path) -> None:
    """All of it goes through a file and a pipe, without any window."""
    lstAll: list[str] = []
    assert _wait(lambda: lstAll.extend(started.hear()) or any("ready" in strLine for strLine in lstAll))
    assert started.press("hello there")
    assert _wait(lambda: lstAll.extend(started.hear()) or "heard hello there" in lstAll)
    assert started.usage().intMemory > 0
    assert started.running
    started.ask_to_end()
    assert started.wait_gone(20), "Ctrl+C closes it"
    assert (tmp_path / "world.txt").read_text("utf-8") == "saved"
    assert not started.press("nobody there")


def test_how_it_ended_is_known(started: Runner) -> None:
    """The number it gave back."""
    assert _wait(lambda: any("ready" in strLine for strLine in started.hear()))
    started.press("go")
    assert started.wait_gone(20)
    assert started.exit_code == 7


def test_another_start_of_the_app_finds_it(started: Runner, tmp_path: Path) -> None:
    """The app was closed meanwhile. What the server said before is not new any more."""
    assert _wait(lambda: any("ready" in strLine for strLine in started.hear()))
    objAgain = _make(tmp_path)
    assert objAgain.running
    assert objAgain.hear() == []
    assert any("ready" in strLine for strLine in objAgain.last())
    objAgain.end()
    assert _wait(lambda: not objAgain.running)
    assert not _make(tmp_path).running


@pytest.mark.skipif(not WINDOWS, reason="Only Windows has such consoles")
def test_a_server_that_only_knows_its_console(tmp_path: Path) -> None:
    """The old servers of Halo paint on a console and read keys. Nobody sees that console, and the app uses it."""
    objRunner = _make(tmp_path, screen=True)
    objRunner.start(["-u", str(tmp_path / "server.py"), str(tmp_path / "world.txt")], {})
    try:
        lstAll: list[str] = []
        assert _wait(lambda: lstAll.extend(objRunner.hear()) or any("ready" in strLine for strLine in lstAll))
        assert objRunner.press("sv_status")
        assert _wait(lambda: lstAll.extend(objRunner.hear()) or any("heard sv_status" in strLine for strLine in lstAll))
        # Other programs still start, with and without an answer.
        assert subprocess.run([sys.executable, "-c", "print(1)"], capture_output=True, check=True).stdout.strip() == b"1"
        assert subprocess.run([sys.executable, "-c", "print(1)"], stdout=subprocess.PIPE, check=True).stdout.strip() == b"1"
        objRunner.ask_to_end()
        assert objRunner.wait_gone(20)
    finally:
        objRunner.end()


def test_only_new_lines_of_a_console_count() -> None:
    """What was there moves up, and what is new stands below it."""
    assert fresh([], ["a", "b"]) == ["a", "b"]
    assert fresh(["a", "b"], ["a", "b"]) == []
    assert fresh(["a", "b"], ["a", "b", "c"]) == ["c"]
    assert fresh(["a", "b", "c"], ["c", "d"]) == ["d"]
    assert fresh(["a"], ["x", "y"]) == ["x", "y"]
