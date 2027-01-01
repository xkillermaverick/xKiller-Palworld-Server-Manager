"""The fence around the server of another game: it plays as before, and reaches nothing else."""

from __future__ import annotations

import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from test_games_runner import _make, _wait
from test_games_server import _run, games, mine  # noqa: F401 - the fixtures are used by their names
from test_games_server import _wait as _turns
from xkpal.core.games import fence
from xkpal.core.games.server import OFF
from xkpal.core.layout import LINUX, WINDOWS
from xkpal.core.ways.sandbox import Bubble

# The stand-in runs with this Python, which has to be seen behind the fence too.
_SEEN = Path(sys.executable).resolve().is_relative_to("/usr") if LINUX else False
_fncBubble = pytest.mark.skipif(not LINUX or bool(Bubble(Path.cwd(), []).problem()), reason="needs Bubblewrap")


@_fncBubble
def test_it_sees_only_its_own_folder(tmp_path: Path) -> None:
    """Nothing beside its folder is there, and what it writes into its home stays."""
    pthRoot = tmp_path / "server"
    pthRoot.mkdir()
    (tmp_path / "secret.txt").write_text("nobody's business", "utf-8")
    strDo = f'cat "{tmp_path}/secret.txt"; echo saved > "$HOME/world"; echo here > mine; echo "$MORE"'
    for _intTime in range(2):
        objDone = subprocess.run(
            fence.wrap(["/bin/sh", "-c", strDo], pthRoot, {"MORE": "words"}),
            cwd=pthRoot,
            capture_output=True,
            text=True,
            check=False,
        )
        assert "nobody's" not in objDone.stdout
        assert objDone.stdout.strip() == "words"
        assert (pthRoot / "mine").read_text("utf-8") == "here\n"
        assert (pthRoot / ".home" / "world").read_text("utf-8") == "saved\n"


@_fncBubble
def test_a_world_outside_of_the_folder_is_not_hidden(tmp_path: Path) -> None:
    """The game would begin a new one."""
    pthRoot = tmp_path / "server"
    (pthRoot / "world").mkdir(parents=True)
    assert not fence.problem("server", pthRoot, pthRoot / "world")
    assert not fence.problem("server", pthRoot, None)
    assert "outside" in fence.problem("server", pthRoot, tmp_path / "world")


@_fncBubble
@pytest.mark.skipif(not _SEEN, reason="needs a Python of the system")
def test_a_server_behind_the_fence_plays_as_before(mine) -> None:  # noqa: F811
    """It hears, it is seen as itself and not as the fence, and closes when it is asked."""
    shutil.copyfile(Path(__file__).with_name("standin_game.py"), mine.root / "standin.py")
    (mine.root / "java" / "bin" / "java").write_text(
        f'#!/bin/sh\nexec "{Path(sys.executable).resolve()}" -u "{mine.root}/standin.py" "$@"\n', "utf-8"
    )
    mine.objOwn.blnSandbox = True
    _run(mine)
    assert mine.objRunner.process.name() != "bwrap"
    time.sleep(1.2)
    assert not mine.strStrange, "the server itself is no stranger"
    mine.objRunner.press("join Olive")
    assert _turns(mine, lambda: mine.players == 1)
    mine.want(False)
    assert _turns(mine, lambda: mine.strState == OFF and mine.objTask is None)
    assert (mine.root / "world" / "level.dat").exists()


@pytest.mark.skipif(not WINDOWS, reason="Only Windows has it")
def test_on_windows_it_can_start_nothing(tmp_path: Path) -> None:
    """A command line does not open, and the server itself goes on."""
    objRunner = _make(tmp_path)
    (tmp_path / "server.py").write_text(
        "import subprocess, sys, time\nprint('ready', flush=True)\nsys.stdin.readline()\n"
        "try:\n    subprocess.run(['cmd', '/c', 'exit'])\n    print('opened', flush=True)\n"
        "except OSError:\n    print('refused', flush=True)\ntime.sleep(60)\n",
        "utf-8",
    )
    objRunner.start(["-u", str(tmp_path / "server.py")], {}, blnSandbox=True)
    lstAll: list[str] = []
    try:
        assert _wait(lambda: lstAll.extend(objRunner.hear()) or "ready" in lstAll)
        objRunner.press("go")
        assert _wait(lambda: lstAll.extend(objRunner.hear()) or "refused" in lstAll or "opened" in lstAll)
        assert "refused" in lstAll
        assert objRunner.running
    finally:
        objRunner.end()
    assert fence.problem("run.bat", tmp_path, None)
    assert not fence.problem("java/bin/java.exe", tmp_path, None)
