"""One file for many computers: what goes along, what stays at home, and a computer that is left alone."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

import standin
from conftest import Bench
from xkpal.core import agreement, ini
from xkpal.core.paths import AppPaths
from xkpal.core.process import LaunchError, ServerProcess
from xkpal.core.service import setupfile
from xkpal.core.service.setupfile import SetupError
from xkpal.core.settings import SettingsStore


@pytest.fixture
def file(bench: Bench, tmp_path: Path) -> Path:
    """A setup file of the stand-in server."""
    objOptions = bench.objEngine.settings
    objOptions.objBackup.intKeepCount, objOptions.objBot.strServerId = 17, "55"
    objOptions.dicFeatures |= {"backups": True, "discord_bot": True}
    bench.objEngine.change_world_settings({"ExpRate": "3.000000", "ServerPassword": '"come in"', "AdminPassword": '"mine"'})
    dicFile = setupfile.written(
        bench.objEngine, str(tmp_path / "{computer}"), "Room {number}", blnInstall=False, blnStart=True, blnPanel=True
    )
    setupfile.save(dicFile, tmp_path / "class.json")
    return tmp_path / "class.json"


def test_a_computer_is_set_up(file: Path, tmp_path: Path) -> None:
    """Its name is in the folder and in the name of the server, and its admin password is its own."""
    strFile = file.read_text("utf-8")
    assert "mine" not in strFile and "come in" in strFile
    standin.build(tmp_path / "PC-07")
    objPaths, lstSaid = AppPaths(tmp_path / "there"), list[str]()
    assert setupfile.use(file, objPaths, lstSaid.append, "PC-07")
    assert lstSaid == ["Room 07 is set up."] and agreement.accepted(objPaths)
    objNow = SettingsStore(objPaths.settings).objValue
    assert objNow.objServer.strFolder == str(tmp_path / "PC-07") and objNow.objServer.blnStartWithApp
    assert objNow.objBackup.intKeepCount == 17 and objNow.dicFeatures["backups"] and objNow.dicFeatures["site"]
    assert not objNow.dicFeatures.get("discord_bot") and not objNow.objBot.strServerId
    pthWorld = next((tmp_path / "PC-07").rglob("PalWorldSettings.ini"))
    dicWorld = ini.load(pthWorld)
    assert dicWorld["ExpRate"].startswith("3") and dicWorld["ServerName"] == '"Room 07"'
    assert dicWorld["ServerPassword"] == '"come in"' and len(dicWorld["AdminPassword"]) > 12
    # Again changes nothing, so a script may do it at every start.
    bytBefore = pthWorld.read_bytes()
    assert setupfile.use(file, objPaths, lstSaid.append, "PC-07")
    assert "already" in lstSaid[-1] and pthWorld.read_bytes() == bytBefore


def test_a_computer_with_a_server_is_left_alone(file: Path, tmp_path: Path) -> None:
    """Another file does not take anything away from it."""
    objPaths = AppPaths(tmp_path / "there").ensure()
    objStore = SettingsStore(objPaths.settings)
    objStore.objValue.objServer.strFolder = "/srv/mine"
    objStore.save()
    with pytest.raises(SetupError, match="has a server already"):
        setupfile.use(file, objPaths, print, "PC-07")
    assert SettingsStore(objPaths.settings).objValue.objServer.strFolder == "/srv/mine"


@pytest.mark.parametrize("strFile", ["", "[]", '{"kind": "other"}', "{"])
def test_other_files_are_refused(tmp_path: Path, strFile: str) -> None:
    """Nothing is written for them."""
    (tmp_path / "x.json").write_text(strFile)
    with pytest.raises(SetupError, match="not a setup file"):
        setupfile.use(tmp_path / "x.json", AppPaths(tmp_path / "there"), print)
    assert not (tmp_path / "there").exists()


def test_a_folder_that_leads_nowhere(file: Path, tmp_path: Path) -> None:
    """It has to be a whole path."""
    dicFile = json.loads(file.read_text("utf-8"))
    dicFile["settings"]["server"]["folder"] = "server"
    file.write_text(json.dumps(dicFile))
    with pytest.raises(SetupError, match="names no folder"):
        setupfile.use(file, AppPaths(tmp_path / "there"), print, "PC-07")


def test_from_the_terminal(tmp_path: Path) -> None:
    """A file that is not there is said, and the code of the program tells a script about it."""
    prcDone = subprocess.run(
        [sys.executable, "-m", "xkpal", "--setup", str(tmp_path / "nothing.json")],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert prcDone.returncode == 1 and "cannot be read" in prcDone.stdout


def test_the_server_comes_too(file: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """It is installed without anybody, and its settings are written after that. Without success the file counts again."""
    dicFile = json.loads(file.read_text("utf-8")) | {"install": True}
    file.write_text(json.dumps(dicFile))
    objPaths, lstSaid = AppPaths(tmp_path / "there"), list[str]()

    def fail(_objSelf: ServerProcess, *_tupMore: object) -> None:
        """Steam does not answer."""
        raise LaunchError("Steam did not answer.")

    monkeypatch.setattr(ServerProcess, "install", fail)
    with pytest.raises(SetupError, match="Steam did not answer"):
        setupfile.use(file, objPaths, lstSaid.append, "PC-08")
    monkeypatch.setattr(ServerProcess, "install", lambda objSelf, *_tupMore: standin.build(objSelf.objLayout.pthRoot))
    assert setupfile.use(file, objPaths, lstSaid.append, "PC-08")
    assert lstSaid[-1] == "Room 08 is set up."
    assert SettingsStore(objPaths.settings).objValue.objServer.strFolder == str(tmp_path / "PC-08")
    assert ini.load(next((tmp_path / "PC-08").rglob("PalWorldSettings.ini")))["ServerName"] == '"Room 08"'
