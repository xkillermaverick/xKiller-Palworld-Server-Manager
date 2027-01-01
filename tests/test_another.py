"""One more server like this one: what comes along, what stays, and that the two never get in each other's way."""

from __future__ import annotations

import socket
from pathlib import Path

import psutil
import pytest
from PySide6.QtWidgets import QLineEdit

from conftest import Bench, spin, until
from xkpal.core import another, ini, saves, sizing, ways
from xkpal.core.layout import WINDOWS
from xkpal.core.linked import neighbours
from xkpal.core.needs import GB
from xkpal.core.paths import AppPaths, profiles
from xkpal.core.process import LaunchError
from xkpal.core.settings import SettingsStore
from xkpal.core.worldconfig import WorldConfig
from xkpal.ui import serverlist
from xkpal.ui.forms import Choice
from xkpal.ui.widgets import Ask


@pytest.fixture(autouse=True)
def own_place(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """The server of the test is the first one on this computer, and everything stays in the folder of the test."""
    monkeypatch.setenv("XKPAL_DATA", str(bench.objEngine.objPaths.pthRoot))


@pytest.fixture
def opened(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The windows that would have been opened."""
    lstOpened: list[str] = []
    monkeypatch.setattr(neighbours, "open_window", lambda strProfile, **_varMore: lstOpened.append(strProfile))
    return lstOpened


def values(pthFolder: Path, bench: Bench) -> dict[str, str]:
    """The world settings in a server's folder."""
    objLayout = ways.layout(pthFolder, bench.objEngine.settings.objServer.objWay)
    return WorldConfig(objLayout, pthFolder / "nothing.json").raw()


def test_it_brings_everything_but_the_people(bench: Bench, tmp_path: Path, opened: list[str]) -> None:
    """Files, mods, settings and limits come along. The world, the passwords and the bots do not."""
    objEngine = bench.objEngine
    objLayout, objSettings = objEngine.objLayout, objEngine.settings
    pthMod = objLayout.paks / "~mods" / "Nice_P.pak"
    pthMod.parent.mkdir(parents=True, exist_ok=True)
    pthMod.write_bytes(b"a mod")
    (objLayout.worlds / ("A" * 32)).mkdir(parents=True)
    (objLayout.worlds / ("A" * 32) / "Level.sav").write_bytes(b"a world")
    saves.set_active_world(objLayout, "A" * 32)
    objEngine.change_world_settings({"ExpRate": "3.000000", "ServerPassword": ini.quote("friends")})
    until(lambda: not objEngine.busy)
    objSettings.objMemory.dblLimitGb, objSettings.objServer.objLaunch.intCores = 9.0, 2
    objSettings.objBackup.strCopyTo, objSettings.objServer.strHeld = str(tmp_path / "copies"), "Not paid."
    objSettings.dicFeatures |= {"memory_guard": True, "discord_bot": True}
    (objEngine.objPaths.pthRoot / "mods.json").write_text(f'[{{"server": "{objLayout.pthRoot}", "files": ["x"]}}]')
    pthNew = tmp_path / "second"
    objTask = objEngine.make_another("Hard mode!", pthNew)
    assert objTask.objFinished.wait(60) and not objTask.strProblem
    assert opened == ["Hard mode"] == profiles()
    objPaths = AppPaths.default("Hard mode")
    objNew = SettingsStore(objPaths.settings).objValue
    assert objNew.objServer.strFolder == str(pthNew) and objNew.objServer.strHeld == ""
    assert objNew.objMemory.dblLimitGb == 9 and objNew.objServer.objLaunch.intCores == 2
    assert objNew.objBackup.strCopyTo == "" and objNew.dicFeatures["memory_guard"]
    assert "discord_bot" not in objNew.dicFeatures
    dicOld, dicNew = values(objLayout.pthRoot, bench), values(pthNew, bench)
    assert dicNew["ExpRate"] == dicOld["ExpRate"] and ini.unquote(dicNew["ServerPassword"]) == "friends"
    assert ini.unquote(dicNew["ServerName"]) == "Hard mode!"
    assert dicNew["AdminPassword"] != dicOld["AdminPassword"] and dicNew["RESTAPIPort"] != dicOld["RESTAPIPort"]
    assert objNew.objServer.objLaunch.intPort != objSettings.objServer.objLaunch.intPort
    assert (pthNew / pthMod.relative_to(objLayout.pthRoot)).read_bytes() == b"a mod"
    objThere = ways.layout(pthNew, objNew.objServer.objWay)
    assert objThere.installed and not saves.list_worlds(objThere) and saves.active_world(objThere) != "A" * 32
    assert str(pthNew) in (objPaths.pthRoot / "mods.json").read_text()
    # The third one gets other ports than both of them.
    assert not {*another.free_ports(objSettings.objServer).values()} & {*another._ports_of(objNew.objServer).values()}


def test_a_port_of_another_program_is_left_alone(bench: Bench) -> None:
    """The next block is taken instead."""
    objServer = bench.objEngine.settings.objServer
    intFirst = another.free_ports(objServer)["game"]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sckOther:
        sckOther.bind(("", intFirst))
        assert another.free_ports(objServer)["game"] != intFirst


def test_nothing_is_left_of_one_that_did_not_work(
    bench: Bench, tmp_path: Path, opened: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Neither its folder nor its place in the app."""

    def fail(*_varAll: object) -> None:
        """The disk is full at the worst moment."""
        raise OSError("No space left on device")

    monkeypatch.setattr(saves, "set_active_world", fail)
    objTask = bench.objEngine.make_another("Second", tmp_path / "second")
    assert objTask.objFinished.wait(60) and objTask.strProblem
    assert not (tmp_path / "second").exists() and not profiles() and not opened


def test_names_and_folders_are_looked_at_first(bench: Bench, tmp_path: Path) -> None:
    """Nothing is ever put on top of something else."""
    (tmp_path / "full").mkdir()
    (tmp_path / "full" / "important.txt").write_text("keep me")
    neighbours.add("Taken")
    for strName, strFolder in (("???", "new"), ("taken", "new"), ("Second", "full")):
        with pytest.raises(LaunchError):
            bench.objEngine.make_another(strName, tmp_path / strFolder)
    assert (tmp_path / "full" / "important.txt").read_text() == "keep me"


def test_the_question_suggests_a_folder(bench: Bench, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """It follows the name, until somebody types another one. Starting with nothing needs none."""

    def answer(objDialog: Ask) -> int:
        """Fills the question in."""
        txtName, txtFolder = objDialog.findChildren(QLineEdit)
        txtName.setText("Hard mode!")
        objDialog.findChildren(Choice)[0].setCurrentIndex(intStart)
        assert txtFolder.text() == str(bench.objEngine.objLayout.pthRoot.parent / "Hard mode")
        return Ask.DialogCode.Accepted

    monkeypatch.setattr(Ask, "exec", answer)
    intStart = 0
    assert serverlist.ask_another(window) == ("Hard mode!", "")
    intStart = 1
    assert serverlist.ask_another(window) == ("Hard mode!", str(bench.objEngine.objLayout.pthRoot.parent / "Hard mode"))


def test_room_for_more(bench: Bench, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every server that is here already needs its part, and a small computer is full."""
    objEngine = bench.objEngine
    dblNeed = sizing.size_up(objEngine).dblBusy
    dblSystem = sizing.Computer(0, 4, WINDOWS).room(False, 1) + (3.0 if WINDOWS else 1.5)

    def with_room_for(dblServers: float) -> int:
        """What a computer of this size could carry besides the one server it has."""
        objMemory = psutil.virtual_memory()._replace(total=int((dblSystem + dblNeed * dblServers) * GB))
        monkeypatch.setattr(psutil, "virtual_memory", lambda: objMemory)
        return sizing.room_left(objEngine)

    assert [with_room_for(dblOne) for dblOne in (0.5, 1.5, 4.2)] == [0, 0, 3]
    window.open("servers")
    spin(lambda: not window.page.pnlRoom.isHidden())
