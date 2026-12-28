"""Microsoft's parts for the server: what is missing, where the installer comes from, and what is never opened."""

from __future__ import annotations

import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import spin, words
from xkpal.core import administrator, runtimes
from xkpal.core.download import DownloadError
from xkpal.core.engine import runtimejobs
from xkpal.core.layout import ServerLayout
from xkpal.core.runtimes import VISUAL, RuntimeProblem
from xkpal.core.tasks import Task


def program(intMajor: int, intMinor: int, intBuild: int) -> bytes:
    """The beginning of a program that says which version it is."""
    bytFirst = bytes(500) + bytes.fromhex("bd04effe") + struct.pack("<I", 65536)
    return bytFirst + struct.pack("<II", intMajor << 16 | intMinor, intBuild << 16) + bytes(100)


def made_with(intMajor: int, intMinor: int) -> bytes:
    """The beginning of a program that says what it was made with."""
    bytHead = b"MZ" + bytes(58) + struct.pack("<I", 128) + bytes(64) + b"PE\0\0" + bytes(20)
    return bytHead + struct.pack("<HBB", 0x20B, intMajor, intMinor) + bytes(300)


class Computer:
    """A Windows computer that only consists of the few files this is about."""

    def __init__(self, pthFolder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Lays out Windows without the part, and a server that needs version 14.44."""
        self.pthSystem = pthFolder / "Windows" / "System32"
        self.pthSystem.mkdir(parents=True)
        self.objLayout = ServerLayout(pthFolder / "server", True)
        self.objLayout.console_binary.parent.mkdir(parents=True)
        self.objLayout.console_binary.write_bytes(made_with(14, 44))
        self.pthBeside = pthFolder / "server" / "_CommonRedist" / "vcredist" / "2022" / "VC_redist.x64.exe"
        self.pthBeside.parent.mkdir(parents=True)
        self.lstRun: list[list[str]] = []
        self.tupNewest, self.strMaker, self.blnOnline, self.blnAgree = (14, 52, 7), "Microsoft Corporation", True, True
        monkeypatch.setenv("SYSTEMROOT", str(self.pthSystem.parent))
        monkeypatch.setattr(runtimes, "WINDOWS", True)
        monkeypatch.setattr(runtimejobs, "WINDOWS", True)
        monkeypatch.setattr(runtimes, "signed_by", lambda _pthProgram, strMaker: strMaker == self.strMaker)
        monkeypatch.setattr(runtimes, "fetch_bytes", self._first_part)
        monkeypatch.setattr(runtimes, "download", self._download)
        monkeypatch.setattr(administrator, "all_rights", lambda: False)
        monkeypatch.setattr(administrator, "may_ask", lambda: True)
        monkeypatch.setattr(administrator, "run_as_administrator", self._run)

    def have(self, *tupVersion: int) -> None:
        """Puts this version into Windows."""
        for strFile in VISUAL.tupFiles:
            (self.pthSystem / strFile).write_bytes(program(*tupVersion))

    def _first_part(self, _strUrl: str, **_dicMore: object) -> bytes:
        """What Microsoft sends when only the beginning is asked for."""
        if not self.blnOnline:
            raise DownloadError("Could not reach aka.ms.")
        return program(*self.tupNewest)

    def _download(self, strUrl: str, pthTarget: Path, _objTask: Task, **_dicMore: object) -> Path:
        """Microsoft's installer arrives."""
        pthTarget.parent.mkdir(parents=True, exist_ok=True)
        pthTarget.write_bytes(self._first_part(strUrl))
        return pthTarget

    def _run(self, lstCommand: list[str]) -> None:
        """Windows asks, then the installer brings its own version."""
        if not self.blnAgree:
            raise administrator.NotAllowed("Nothing was changed.")
        self.lstRun.append(lstCommand)
        self.have(*runtimes.version_of(Path(lstCommand[0])))

    def add(self, pthWork: Path) -> None:
        """Installs the part."""
        runtimes.add(VISUAL, self.objLayout, pthWork, Task("Test"))


@pytest.fixture
def computer(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Computer:
    """A computer without Microsoft's part."""
    return Computer(tmp_path, monkeypatch)


def test_it_knows_what_is_missing(computer: Computer) -> None:
    """A missing file counts, and so does a version older than the one the server was made with."""
    assert runtimes.missing(VISUAL, computer.objLayout)
    computer.have(14, 29, 30153)
    assert runtimes.version_here() == (14, 29, 30153)
    assert runtimes.missing(VISUAL, computer.objLayout)
    computer.have(14, 44, 1)
    assert not runtimes.missing(VISUAL, computer.objLayout)
    (computer.pthSystem / "vcruntime140_1.dll").unlink()
    assert runtimes.missing(VISUAL, computer.objLayout)


def test_the_newest_one_is_installed(computer: Computer, tmp_path: Path) -> None:
    """The one beside the server is older, so Microsoft's own is used and deleted after."""
    computer.pthBeside.write_bytes(program(14, 50, 1))
    computer.add(tmp_path / "work")
    assert computer.lstRun == [[str(tmp_path / "work" / "visual.exe"), "/install", "/quiet", "/norestart"]]
    assert runtimes.version_here() == (14, 52, 7)
    assert not list((tmp_path / "work").iterdir())


@pytest.mark.parametrize(("tupBeside", "blnOnline"), [((14, 52, 7), True), ((14, 50, 1), False)])
def test_the_one_beside_the_server_is_used(
    computer: Computer, tmp_path: Path, tupBeside: tuple[int, ...], blnOnline: bool
) -> None:
    """Nothing is downloaded twice, and it works without the internet."""
    computer.pthBeside.write_bytes(program(*tupBeside))
    computer.blnOnline = blnOnline
    computer.add(tmp_path / "work")
    assert computer.lstRun[0][0] == str(computer.pthBeside)
    assert computer.pthBeside.is_file()


def test_only_microsofts_own_is_opened(computer: Computer, tmp_path: Path) -> None:
    """Anything with another signature is deleted without being opened."""
    computer.strMaker = "Somebody Else"
    with pytest.raises(RuntimeProblem, match="not from Microsoft"):
        computer.add(tmp_path / "work")
    assert not computer.lstRun
    assert not list((tmp_path / "work").iterdir())


def test_it_says_why_it_did_not_work(computer: Computer, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The user can say no, may not be allowed to, or has to restart the computer first."""
    computer.blnAgree = False
    with pytest.raises(RuntimeProblem, match="Nothing was changed"):
        computer.add(tmp_path / "work")
    monkeypatch.setattr(administrator, "run_as_administrator", lambda _lstCommand: None)
    with pytest.raises(RuntimeProblem, match="Restart this computer"):
        computer.add(tmp_path / "work")
    monkeypatch.setattr(administrator, "may_ask", lambda: False)
    with pytest.raises(RuntimeProblem, match="Only an administrator"):
        computer.add(tmp_path / "work")


def test_the_server_gets_it_before_it_starts(computer: Computer, bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """A server that lacks it asks for it, and says plainly why it cannot start without it."""
    objEngine = bench.objEngine
    monkeypatch.setattr(type(objEngine.objLayout), "blnWindows", True, raising=False)
    computer.blnAgree = False
    with pytest.raises(Exception, match="The server needs Microsoft Visual C"):
        objEngine._need_runtime(Task("Test"), computer.objLayout)
    computer.blnAgree = True
    objEngine._need_runtime(Task("Test"), computer.objLayout)
    assert runtimes.version_here() == (14, 52, 7)
    objEngine._need_runtime(Task("Test"), computer.objLayout)
    assert len(computer.lstRun) == 1


def test_the_window_offers_it(computer: Computer, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """The first page says what is missing, with one button that installs it."""
    from xkpal.ui.pages import updates

    objEngine = window.objEngine
    monkeypatch.setattr(updates, "WINDOWS", True)
    monkeypatch.setattr(objEngine, "objLayout", computer.objLayout)
    monkeypatch.setattr(type(computer.objLayout), "installed", True)
    window.open("dashboard")
    wgtPage = window.page
    wgtPage.refresh()
    assert "The server needs Microsoft Visual C++ to start." in words(wgtPage)
    window.open("updates")
    assert "The server cannot start without it." in words(window.page)
    objEngine.add_runtime(VISUAL)
    spin(lambda: not objEngine.busy and not objEngine.runtime_missing)
    window.page.refresh()
    assert "Version 14.52.7" in words(window.page)


@pytest.mark.skipif(
    sys.platform != "win32" or not os.environ.get("GITHUB_ACTIONS"), reason="changes the real Windows it runs on"
)
def test_on_a_real_windows(tmp_path: Path) -> None:
    """Takes Microsoft's part away if it is there, and installs the newest one again."""
    objTask = Task("Trying")
    pthInstaller = runtimes._installer(VISUAL, None, tmp_path, objTask)
    subprocess.run([str(pthInstaller), "/uninstall", "/quiet", "/norestart"], check=False, timeout=300)
    tupBefore = runtimes.version_here()
    runtimes.add(VISUAL, None, tmp_path, objTask)
    tupAfter = runtimes.version_here()
    print(f"{tupBefore} became {tupAfter}")
    assert not runtimes.missing(VISUAL)
    assert tupAfter[:3] >= runtimes.newest()[:3]
