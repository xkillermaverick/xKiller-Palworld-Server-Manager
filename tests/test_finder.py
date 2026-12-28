"""Finding servers and SteamCMD that are already on the computer."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

import pytest

from conftest import spin, until, words
from xkpal.core import finder
from xkpal.core.finder import Findings, folders, traces
from xkpal.core.layout import LINUX, WINDOWS, ServerLayout
from xkpal.core.tasks import Cancelled, Task


def make_server(pthFolder: Path, *, dblPlayed: float = 0.0) -> Path:
    """Puts the two files of a server in a folder, and a world when a time is given."""
    objLayout = ServerLayout(pthFolder)
    for pthFile in (objLayout.launcher, objLayout.console_binary):
        pthFile.parent.mkdir(parents=True, exist_ok=True)
        pthFile.write_bytes(b"x")
    if dblPlayed:
        pthWorld = objLayout.worlds / "ABC" / "Level.sav"
        pthWorld.parent.mkdir(parents=True)
        pthWorld.write_bytes(b"x")
        os.utime(pthWorld, (dblPlayed, dblPlayed))
    return pthFolder


def make_steamcmd(pthFolder: Path) -> Path:
    """Puts a SteamCMD in a folder."""
    pthFolder.mkdir(parents=True, exist_ok=True)
    pthProgram = pthFolder / ("steamcmd.exe" if WINDOWS else "steamcmd.sh")
    pthProgram.write_bytes(b"x")
    pthProgram.chmod(0o755)
    return pthFolder


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A computer with nothing on it but a home folder."""
    pthHome = tmp_path / "home"
    pthHome.mkdir()
    monkeypatch.setattr(folders, "_starts", lambda: [pthHome])
    monkeypatch.setattr(folders, "drives", list)
    monkeypatch.setattr(folders.Path, "home", lambda: pthHome)
    monkeypatch.setattr(finder, "steam_libraries", list)
    monkeypatch.setattr(traces, "running", lambda: iter(()))
    monkeypatch.setattr(traces, "MEMORY", ())
    if WINDOWS:
        monkeypatch.setattr(finder, "signed_by", lambda _pthProgram, strMaker: strMaker == "Valve")
    return pthHome


def places(objFindings: Findings) -> list[Path]:
    """Only the folders of the servers."""
    return [objPlace.pthFolder for objPlace in objFindings.lstServers]


def test_the_usual_folders_are_known(home: Path) -> None:
    lstMade = [
        make_server(home / "palworld"),
        make_server(home / "Games" / "Pal"),
        make_server(home / ".ampdata" / "instances" / "Palworld01" / "palworld" / "2394010"),
        make_server(home / "WindowsGSM" / "servers" / "1" / "serverfiles"),
        make_server(home / "steamcmd" / "steamapps" / "common" / "PalServer"),
    ]
    make_steamcmd(home / "steamcmd")
    objFindings = finder.look()
    assert sorted(places(objFindings)) == sorted(lstMade)
    assert objFindings.lstSteamCmd == [home / "steamcmd"]
    dicWhere = {objPlace.pthFolder: objPlace.strWhere for objPlace in objFindings.lstServers}
    assert [dicWhere[pthFolder] for pthFolder in lstMade] == ["", "", "AMP", "WindowsGSM", ""]


def test_half_a_server_and_copies_do_not_count(home: Path) -> None:
    pthServer = make_server(home / "palworld")
    make_server(pthServer / "test-run" / "copy")
    make_server(pthServer / "kept-versions" / "1.0")
    (home / "server" / "x").mkdir(parents=True)
    (home / "server" / ServerLayout(home).launcher.name).write_bytes(b"x")
    assert places(finder.look()) == [pthServer]
    assert places(finder.look_everywhere(Task("Searching"))) == [pthServer]


def test_the_one_played_last_comes_first(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pthOld, pthNew = make_server(home / "pal1", dblPlayed=1000), make_server(home / "pal2", dblPlayed=2000)
    pthNow = make_server(home / "elsewhere" / "deep" / "a")
    assert places(finder.look()) == [pthNew, pthOld]
    # A program that runs is asked where it is, however odd its folder.
    monkeypatch.setattr(traces, "running", lambda: iter([(ServerLayout(pthNow).console_binary, finder.RUNNING)]))
    assert places(finder.look()) == [pthNow, pthNew, pthOld]
    assert finder.look().lstServers[0].strWhere == finder.RUNNING


def test_the_long_search_finds_any_name_and_can_be_stopped(home: Path) -> None:
    pthOdd = make_server(home / "a" / "b" / "c" / "d")
    assert not places(finder.look())
    assert places(finder.look_everywhere(Task("Searching"))) == [pthOdd]
    for intNumber in range(600):
        (home / f"empty{intNumber}").mkdir()
    objTask = Task("Searching")
    objTask.cancel()
    with pytest.raises(Cancelled):
        finder.look_everywhere(objTask)


def test_one_folder_counts_once(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pthServer = make_server(home / "palworld")
    if not WINDOWS:
        (home / "server").symlink_to(pthServer)
    monkeypatch.setattr(
        traces, "MEMORY", (lambda: [(home / "server", ""), (pthServer / "Pal", ""), (Path("relative"), "")],)
    )
    assert places(finder.look()) == [pthServer]


def test_a_source_that_fails_is_left_out(home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> list[tuple[Path, str]]:
        """A source that cannot be read."""
        raise PermissionError("no")

    pthServer = make_server(home / "odd" / "one")
    monkeypatch.setattr(traces, "MEMORY", (broken, lambda: [(pthServer, "")]))
    assert places(finder.look()) == [pthServer]


def test_only_a_safe_steamcmd_is_used(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pthOwn = make_steamcmd(home / "server" / "steamcmd")
    assert finder.look(pthOwn.parent).lstSteamCmd == []
    assert finder.look().lstSteamCmd == [pthOwn]
    if WINDOWS:
        monkeypatch.setattr(finder, "signed_by", lambda *_: False)
    else:
        (pthOwn / "steamcmd.sh").chmod(0o777)
    assert finder.look().lstSteamCmd == []
    # AMP keeps its own, and updates with it while nobody looks.
    make_steamcmd(home / ".ampdata" / "instances" / "x" / "steamcmd")
    assert finder.look().lstSteamCmd == []


@pytest.mark.parametrize(
    ("strText", "strPath"),
    [
        (r'"D:\My Games\PalServer\PalServer.exe" -port=8211', r"D:\My Games\PalServer\PalServer.exe"),
        (r"start D:\My Games\Pal\PalServer.exe -port=8211", r"D:\My Games\Pal\PalServer.exe"),
        (r"steamcmd +force_install_dir E:\pal +app_update 2394010", r"E:\pal"),
        ('steamcmd.sh +force_install_dir "/srv/my pal" +app_update 2394010', "/srv/my pal"),
        (
            "ExecStart=/home/steam/Steam/steamapps/common/PalServer/PalServer.sh -port",
            "/home/steam/Steam/steamapps/common/PalServer/PalServer.sh",
        ),
        ("WorkingDirectory=/opt/palworld", "/opt/palworld"),
        (r"C:\\steamcmd\\steamcmd.exe", r"C:\steamcmd\steamcmd.exe"),
    ],
)
def test_paths_are_read_from_scripts(strText: str, strPath: str) -> None:
    assert Path(strPath) in list(traces.paths_in(strText))


def test_other_programs_are_left_alone() -> None:
    assert not list(traces.paths_in(r'"C:\Program Files\Valheim\valheim_server.exe"'))


def test_shortcuts_and_scripts_lead_to_the_server(tmp_path: Path) -> None:
    pthDesk = tmp_path / "Desktop"
    pthDesk.mkdir()
    strTarget = r"D:\Servers\Pal\PalServer.exe"
    (pthDesk / "a.lnk").write_bytes(b"L\x00\x00\x00\x01" + strTarget.encode("utf-16-le") + b"\x00\x00")
    (pthDesk / "b.bat").write_text("cd /d %~dp0\nPalServer.exe -port=8211\n")
    (pthDesk / "c.txt").write_text(strTarget)
    lstFound = [pthFound for pthFound, _ in traces._files([pthDesk, tmp_path / "gone"], (".lnk", ".bat"))]
    assert Path(strTarget) in lstFound and pthDesk in lstFound


@pytest.mark.skipif(not LINUX, reason="how Linux names programs")
def test_a_running_server_is_seen(tmp_path: Path) -> None:
    pthProgram = tmp_path / "PalServer-Linux-Shipping"
    pthProgram.write_text("#!/bin/sh\nread strLine\n", encoding="utf-8")
    pthProgram.chmod(0o755)
    prcServer = subprocess.Popen([pthProgram], cwd=tmp_path, stdin=subprocess.PIPE)
    try:
        until(lambda: (tmp_path, finder.RUNNING) in list(traces.running()))
    finally:
        prcServer.kill()
        prcServer.wait()


@pytest.mark.skipif(not WINDOWS, reason="what Windows remembers")
def test_windows_answers_every_question() -> None:
    from xkpal.core.layout import of_windows
    from xkpal.core.signer import signed_by, signer

    for fncTurn in traces.MEMORY:
        list(fncTurn())
    assert signed_by(Path(of_windows(r"WindowsPowerShell\v1.0\powershell.exe")), "Microsoft")
    assert signer(Path(__file__)) == ""
    assert folders.drives()


@pytest.mark.skipif(WINDOWS, reason="for the others")
def test_the_system_answers_every_question() -> None:
    for fncTurn in traces.MEMORY:
        list(fncTurn())
    assert folders.drives() or LINUX


def test_the_first_page_shows_what_was_found(home: Path, window: Any) -> None:
    from xkpal.ui.pages.setup import Setup

    pthServer, pthSteam = make_server(home / "deep" / "er", dblPlayed=1000), make_steamcmd(home / "steamcmd")
    wgtPage = Setup(window)
    spin(lambda: "No Palworld server was found." in words(wgtPage))
    assert f"Uses the SteamCMD in {pthSteam}." in words(wgtPage)
    wgtPage.pnlFound.btnMore.click()
    spin(lambda: str(pthServer) in words(wgtPage))
    spin(lambda: wgtPage.pnlFound.objSearch is None)
    assert "Last played" in words(wgtPage) and "Search everywhere" in words(wgtPage)
    # The second time there is nothing new, and it says so.
    wgtPage.pnlFound.btnMore.click()
    spin(lambda: "Every folder was searched. Nothing more was found." in words(wgtPage))
    assert words(wgtPage).count(str(pthServer)) == 1
    wgtPage.deleteLater()


def test_the_long_search_stops_when_nobody_waits(home: Path, window: Any) -> None:
    from xkpal.ui.pages.setup import Setup

    for intNumber in range(3000):
        (home / f"empty{intNumber}").mkdir()
    wgtPage = Setup(window)
    spin(lambda: "Search everywhere" in words(wgtPage))
    wgtPage.pnlFound.btnMore.click()
    objSearch = wgtPage.pnlFound.objSearch
    wgtPage.pnlFound.stop()
    spin(lambda: wgtPage.pnlFound.objSearch is None)
    assert objSearch.cancelled and "Search everywhere" in words(wgtPage)
    wgtPage.deleteLater()
