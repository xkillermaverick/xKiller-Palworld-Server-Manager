"""Tests for older versions of the server: keeping one, going back, undoing a change that broke off, and Steam's answers."""

from __future__ import annotations

import json
import sys
import time
import zipfile
from pathlib import Path

import pytest
from PySide6.QtWidgets import QCheckBox, QPushButton

from conftest import spin, until
from xkpal.core import backup, saves, steamcmd, versionlist, versions
from xkpal.core.layout import ServerLayout
from xkpal.core.process import LaunchError
from xkpal.core.steamcmd import SteamCmd, SteamError
from xkpal.core.tasks import Cancelled, Task

OLD, NEW = ("100", "1111"), ("101", "2222")


@pytest.fixture(autouse=True)
def small_disk(monkeypatch):
    """The computer that runs the tests does not have to have room for a real server."""
    monkeypatch.setattr(versions, "_SPARE", 0)


def write(pthFile: Path, strText: str) -> Path:
    """Writes a small file with its folders."""
    pthFile.parent.mkdir(parents=True, exist_ok=True)
    pthFile.write_text(strText, encoding="utf-8")
    return pthFile


def make_server(pthRoot: Path, tupVersion: tuple[str, str], *, blnWindows: bool = False) -> ServerLayout:
    """Lays out the files of a server, with what an owner puts between them."""
    objLayout = ServerLayout(pthRoot, blnWindows)
    strMark = f"game {tupVersion[0]}"
    for pthFile in (
        objLayout.launcher,
        objLayout.console_binary,
        objLayout.paks / "Pal-Server.pak",
        pthRoot / "Engine/Content/Slate.txt",
        pthRoot / "Pal/Plugins/Own/Own.uplugin",
        pthRoot / "DefaultPalWorldSettings.ini",
        objLayout.binaries / "libsteam_api.so",
    ):
        write(pthFile, strMark)
    strSystem = "Win64" if blnWindows else "Linux"
    write(pthRoot / f"Manifest_NonUFSFiles_{strSystem}.txt", f"Pal/Binaries/{strSystem}/game.bin\t2026\n")
    write(objLayout.binaries / "game.bin", strMark)
    write(objLayout.binaries / "UE4SS.dll", "loader")
    write(objLayout.binaries / "PalDefender/Config.json", "guard")
    write(objLayout.paks / "MyMod.pak", "mod")
    write(objLayout.paks / "LogicMods/Other.pak", "mod")
    write(objLayout.saved / "SaveGames/0/A/Level.sav", "world")
    write(pthRoot / "Engine/Saved/log.txt", "log")
    versions.write_record(objLayout, *tupVersion)
    return objLayout


def look(objLayout: ServerLayout) -> dict[str, str]:
    """Every file of a server with its text, without the older versions."""
    return {
        pthFile.relative_to(objLayout.pthRoot).as_posix(): pthFile.read_text(encoding="utf-8")
        for pthFile in sorted(objLayout.pthRoot.rglob("*"))
        if pthFile.is_file() and versions.FOLDER not in pthFile.parts
    }


def update(objLayout: ServerLayout) -> None:
    """Does what Steam does: new files over the old ones, one more, and one fewer."""
    for strFile, strText in look(objLayout).items():
        if strText == "game 100":
            (objLayout.pthRoot / strFile).write_text("game 101", encoding="utf-8")
    write(objLayout.pthRoot / "Engine/Content/Only new.txt", "game 101")
    (objLayout.pthRoot / "Pal/Plugins/Own/Own.uplugin").unlink()
    versions.write_record(objLayout, *NEW)


@pytest.mark.parametrize("blnWindows", [False, True])
def test_a_version_is_kept_without_anything_of_the_owner(tmp_path, blnWindows):
    """Worlds, settings, mods and add-ons are not part of a version."""
    objLayout = make_server(tmp_path / "server", OLD, blnWindows=blnWindows)
    assert versions.identify(objLayout) == versions.Version(*OLD)
    pthKept = versions.keep(objLayout, Task("Keep"))
    assert pthKept is not None
    dicKept = look(ServerLayout(pthKept, blnWindows)) or {
        pthFile.relative_to(pthKept).as_posix(): pthFile.read_text(encoding="utf-8")
        for pthFile in pthKept.rglob("*")
        if pthFile.is_file()
    }
    assert not set(dicKept.values()) & {"loader", "guard", "mod", "world", "log"}
    assert sum(strText == "game 100" for strText in dicKept.values()) == 8
    assert versions.keep(objLayout, Task("Keep")) is None, "a second time there is nothing to do"


def test_going_back_and_forth(tmp_path):
    """Both versions stay whole, and what belongs to the owner never moves."""
    objLayout, objLog = make_server(tmp_path / "server", OLD), versions.VersionLog(tmp_path / "versions.json")
    dicOld = look(objLayout)
    versions.keep(objLayout, Task("Keep"))
    update(objLayout)
    dicNew = look(objLayout)
    versions.swap(objLayout, versions.kept(objLayout, objLog)[0])
    assert look(objLayout) == dicOld
    assert [objKept.objVersion.strBuild for objKept in versions.kept(objLayout, objLog)] == ["101"]
    versions.swap(objLayout, versions.kept(objLayout, objLog)[0])
    assert look(objLayout) == dicNew


@pytest.mark.parametrize("intMoves", range(0, 21, 2))
def test_a_change_that_breaks_off_is_undone(tmp_path, monkeypatch, intMoves):
    """The power goes after some of the files moved. The next start of the app puts everything back."""
    objLayout, objLog = make_server(tmp_path / "server", OLD), versions.VersionLog(tmp_path / "versions.json")
    versions.keep(objLayout, Task("Keep"))
    update(objLayout)
    dicBefore = look(objLayout)
    objKept = versions.kept(objLayout, objLog)[0]
    fncReal, intDone = versions.move_file, 0

    def move(pthFrom: Path, pthTo: Path) -> None:
        """Moves a few files, and then the power is gone."""
        nonlocal intDone
        if intDone == intMoves:
            raise KeyboardInterrupt
        intDone += 1
        fncReal(pthFrom, pthTo)

    monkeypatch.setattr(versions, "move_file", move)
    try:
        versions.swap(objLayout, objKept)
    except KeyboardInterrupt:
        monkeypatch.setattr(versions, "move_file", fncReal)
        assert versions.put_right(objLayout)
        assert look(objLayout) == dicBefore
        assert versions.kept(objLayout, objLog)[0].objVersion.strBuild == "100"
        assert not versions.put_right(objLayout)
    else:
        assert intMoves > 16, "every file was moved"


def test_a_file_that_is_in_use_changes_nothing(tmp_path, monkeypatch):
    """The server stays as it was, and the reason is said."""
    objLayout, objLog = make_server(tmp_path / "server", OLD), versions.VersionLog(tmp_path / "versions.json")
    versions.keep(objLayout, Task("Keep"))
    update(objLayout)
    dicBefore, fncReal = look(objLayout), versions.move_file

    def move(pthFrom: Path, pthTo: Path) -> None:
        """One file cannot be moved."""
        if pthFrom == objLayout.pthRoot / "Engine/Content/Slate.txt":
            raise PermissionError(13, "It is in use")
        fncReal(pthFrom, pthTo)

    monkeypatch.setattr(versions, "move_file", move)
    with pytest.raises(versions.VersionError, match="It is in use"):
        versions.swap(objLayout, versions.kept(objLayout, objLog)[0])
    assert look(objLayout) == dicBefore


def test_no_room_and_no_record_are_said(tmp_path, monkeypatch):
    """Nothing half done stays behind."""
    objLayout = make_server(tmp_path / "server", OLD)
    monkeypatch.setattr(versions, "_SPARE", 1024**6)
    with pytest.raises(versions.VersionError, match="not enough free space"):
        versions.keep(objLayout, Task("Keep"))
    assert not list(versions.folder(objLayout).iterdir())
    (objLayout.pthRoot / versions.RECORD).unlink()
    with pytest.raises(versions.VersionError, match="record"):
        versions.keep(objLayout, Task("Keep"))


def test_stopping_the_copy_leaves_nothing(tmp_path):
    """Cancelling is possible at any time."""
    objLayout, objTask = make_server(tmp_path / "server", OLD), Task("Keep")
    objTask.cancel()
    versions.clone_file, fncReal = lambda *_: False, versions.clone_file
    try:
        with pytest.raises(Cancelled):
            versions.keep(objLayout, objTask)
    finally:
        versions.clone_file = fncReal
    assert not list(versions.folder(objLayout).iterdir())


def test_only_the_newest_few_stay(tmp_path):
    """One that was fetched on purpose is not counted."""
    objLayout, objLog = make_server(tmp_path / "server", OLD), versions.VersionLog(tmp_path / "versions.json")
    for intBuild in range(100, 104):
        versions.write_record(objLayout, str(intBuild), str(intBuild))
        objLog.note(objLayout, f"1.0.{intBuild}", "A", float(intBuild))
        versions.keep(objLayout, Task("Keep"))
    pthCame = make_server(tmp_path / "download", ("", "")).pthRoot
    versions.take_in(objLayout, pthCame, "777")
    assert not pthCame.exists()
    versions.thin(objLayout, objLog, 2)
    assert [objKept.pthFolder.name for objKept in versions.kept(objLayout, objLog)] == ["103", "102", "m777"]


def test_the_log_remembers_worlds(tmp_path):
    """It knows which world was played with which version, also after the app was closed."""
    objLayout, pthLog = make_server(tmp_path / "server", OLD), tmp_path / "versions.json"
    objLog = versions.VersionLog(pthLog)
    objLog.note(objLayout, "v1.0.5", "A", 10.0)
    objLog.note(objLayout, "v1.0.5", "A", 20.0)
    versions.write_record(objLayout, *NEW)
    objLog.note(objLayout, "v1.1.0", "A", 30.0)
    objLog = versions.VersionLog(pthLog)
    assert [objRow.title for objRow in objLog.rows()] == ["Version 1.1.0", "Version 1.0.5"]
    assert objLog.played_with("A") == "1.1.0" and not objLog.played_with("B")
    assert objLog.played_until("A", "1.0.5") == (10.0, 30.0)
    assert objLog.played_until("A", "1.1.0") is None


def test_a_log_that_broke_counts_as_empty(tmp_path):
    """A damaged file never stops the app."""
    for strText in ("{", '{"versions": [3], "turns": 5}', "[]"):
        pthLog = write(tmp_path / "versions.json", strText)
        assert not versions.VersionLog(pthLog).played_with("A")


def test_which_version_is_newer():
    """The last number is not always known, and a day is not a number."""
    assert versions.newer("1.1.1.106792", "1.1.0") and versions.newer("1.10.0", "1.9.4")
    assert not versions.newer("1.1.0", "1.1.0.105000") and not versions.newer("1.0.5", "1.1.0")
    assert not versions.newer("1.1.0", "from 7 September 2026")
    assert versionlist.name_of("1836396121091905196") == "1.0.5" and not versionlist.name_of("1")


# Steam

STEAM = """
import sys, pathlib
strFolder, strAnswer = sys.argv[1], sys.argv[2]
print("Loading Steam API...OK")
if strAnswer == "unknown":
    print("Logging in user 'maverick' to Steam Public...Cached credentials not found."); print("password:")
elif strAnswer == "license":
    print("Depot download failed : missing license for depot (No subscription)")
else:
    pthDepot = pathlib.Path(strFolder, "steamapps", "content", "app_2394010", "depot_2394012")
    pthDepot.mkdir(parents=True); (pthDepot / "PalServer.sh").write_text("x")
    print("Downloading depot 2394012 (118 files, 4210 MB) ..."); print(f'Depot download complete : "{pthDepot}" (118 files)')
"""


def ask_steam(monkeypatch, pthFolder: Path, strAnswer: str) -> Path:
    """Asks a stand-in for SteamCMD for an older version."""
    objSteam = SteamCmd(pthFolder)
    monkeypatch.setattr(SteamCmd, "ensure", lambda _objSelf, _objTask: None)
    monkeypatch.setattr(SteamCmd, "_command", lambda *_: [sys.executable, "-c", STEAM, str(pthFolder), strAnswer])
    return objSteam.fetch_older("maverick", 2394012, "123", Task("Fetch"), lambda _strLine: None)


def test_what_steam_answers(tmp_path, monkeypatch):
    """Each refusal says what to do."""
    assert (ask_steam(monkeypatch, tmp_path, "fine") / "PalServer.sh").is_file()
    with pytest.raises(SteamError, match="does not own Palworld"):
        ask_steam(monkeypatch, tmp_path, "license")
    with pytest.raises(SteamError, match="Sign in first"):
        ask_steam(monkeypatch, tmp_path, "unknown")


@pytest.mark.parametrize("strAccount", ["", "a b", "anonymous", "x;+quit", "+login", "name@mail.com"])
def test_an_account_name_is_only_a_name(strAccount):
    """It becomes a part of a command."""
    with pytest.raises(SteamError):
        steamcmd.tidy_account(strAccount)


# From one server to the next


def test_the_next_server_takes_it_from_the_first(tmp_path):
    """The game comes from there, and everything of the owner stays. The old version is kept for going back."""
    objFirst, objNext = make_server(tmp_path / "first", NEW), make_server(tmp_path / "next", OLD)
    write(objFirst.paks / "Only theirs.pak", "mod of the first")
    write(objFirst.saved / "SaveGames/0/B/Level.sav", "world of the first")
    write(objFirst.pthRoot / "linux64/steamclient.so", "Steam itself")
    dicBefore = look(objFirst)
    versions.bring(objFirst, objNext, Task("Update"))
    dicNow = look(objNext)
    assert versions.identify(objNext) == versions.Version(*NEW)
    assert "game 100" not in dicNow.values() and "game 101" in dicNow.values()
    assert dicNow["linux64/steamclient.so"] == "Steam itself"
    assert not [strFile for strFile, strText in dicNow.items() if "of the first" in strText]
    assert dicNow["Pal/Saved/SaveGames/0/A/Level.sav"] == "world" and dicNow["Pal/Content/Paks/MyMod.pak"] == "mod"
    assert [pthOne.name for pthOne in versions.folder(objNext).iterdir()] == [OLD[0]]
    assert look(objFirst) == dicBefore


def test_a_new_server_starts_with_it(tmp_path):
    """An empty folder gets the game and nothing else, and nothing half done stays there."""
    objFirst, objFresh = make_server(tmp_path / "first", NEW), ServerLayout(tmp_path / "fresh", False)
    versions.bring(objFirst, objFresh, Task("Install"))
    assert versions.whole(objFresh)
    assert set(look(objFresh).values()) >= {"game 101"} and "mod" not in look(objFresh).values()
    assert not list(versions.folder(objFresh).iterdir())


def test_a_server_that_changes_meanwhile_is_not_taken(tmp_path, monkeypatch):
    """Steam works on the first one while it is copied. Then the next one stays as it was."""
    objFirst, objNext = make_server(tmp_path / "first", NEW), make_server(tmp_path / "next", OLD)
    dicBefore, fncKeep = look(objNext), versions.keep

    def keep(objLayout, *varMore):
        """Copies it, and then Steam begins with the first one."""
        fncKeep(objLayout, *varMore)
        pthRecord = objLayout.manifest()
        pthRecord.write_text(pthRecord.read_text().replace('"StateFlags"\t\t"4"', '"StateFlags"\t\t"1026"'))

    monkeypatch.setattr(versions, "keep", keep)
    with pytest.raises(versions.VersionError, match="changed at the same time"):
        versions.bring(objFirst, objNext, Task("Update"))
    assert not versions.whole(objFirst)
    assert look(objNext) == dicBefore and not list(versions.folder(objNext).iterdir())


@pytest.mark.parametrize("blnOn", [True, False])
def test_steam_sends_a_version_once(bench, monkeypatch, tmp_path, blnOn):
    """The engine finds the other server by its settings, and Steam still has the last word."""
    objEngine, objOther = bench.objEngine, make_server(tmp_path / "other", NEW)
    objOther = ServerLayout(objOther.pthRoot, objEngine.objLayout.blnWindows)
    make_server(objOther.pthRoot, NEW, blnWindows=objOther.blnWindows)
    monkeypatch.setenv("XKPAL_DATA", str(tmp_path / "data"))
    write(tmp_path / "data/servers/Second/settings.json", json.dumps({"server": {"folder": str(objOther.pthRoot)}}))
    versions.write_record(objEngine.objLayout, *OLD)
    objEngine.settings.objServerUpdate.blnFromHere = blnOn
    grow_up(bench, monkeypatch)
    lstBefore = []
    fncInstall = type(objEngine.objProcess).install
    monkeypatch.setattr(
        type(objEngine.objProcess),
        "install",
        lambda *varWhat: (lstBefore.append(objEngine.objLayout.installed_build()), fncInstall(*varWhat)),
    )
    objTask = objEngine.install_server()
    assert objTask.objFinished.wait(60) and not objTask.strProblem
    assert lstBefore == ["101" if blnOn else "100"]
    assert (objEngine.objLayout.pthRoot / "Engine/Content/Slate.txt").is_file() == blnOn
    assert [objKept.pthFolder.name for objKept in versions.kept(objEngine.objLayout, objEngine.objVersions)] == ["100"]


# The whole way


def grow_up(bench, monkeypatch, strNew: str = "101"):
    """Lets the engine install a newer server, the way Steam would."""

    def install(_objWorker, _objSteam, objTask, _fncLine) -> None:
        """Writes the new build into Steam's record."""
        versions.write_record(bench.objEngine.objLayout, strNew, strNew)

    monkeypatch.setattr(SteamCmd, "latest_build", lambda _objSteam, _objTask: strNew)
    monkeypatch.setattr(type(bench.objEngine.objProcess), "install", install)


def test_an_update_keeps_the_old_version_and_the_way_back(bench, monkeypatch):
    """From the update to the old version and the old world, with a server that runs."""
    objEngine = bench.objEngine
    objLayout = objEngine.objLayout
    versions.write_record(objLayout, "100", "100")
    grow_up(bench, monkeypatch)
    bench.up()
    strWorldId = saves.active_world(objLayout)
    until(lambda: objEngine.objVersions.played_with(strWorldId))
    objEngine.install_server()
    bench.ready()
    lstKept = versions.kept(objLayout, objEngine.objVersions)
    assert [objKept.pthFolder.name for objKept in lstKept] == ["100"]
    assert objLayout.installed_build() == "101"
    pthLevel = objLayout.worlds / strWorldId / "Level.sav"
    objBefore = next(objOne for objOne in backup.list_backups(objEngine.backup_folder) if objOne.strReason == "update")
    lstWorlds = []
    fncStart = objEngine._bring_up
    monkeypatch.setattr(
        objEngine, "_bring_up", lambda *varWhat: (lstWorlds.append(pthLevel.read_bytes()), fncStart(*varWhat))
    )
    objEngine.use_version(lstKept[0], objBefore)
    bench.ready()
    assert objLayout.installed_build() == "100"
    with zipfile.ZipFile(objBefore.pthLocation) as filOld:
        strLevel = next(strName for strName in filOld.namelist() if strName.endswith("Level.sav"))
        assert lstWorlds == [filOld.read(strLevel)]
    assert objEngine.settings.objServerUpdate.blnStay
    assert "version" in {objBackup.strReason for objBackup in backup.list_backups(objEngine.backup_folder)}
    with pytest.raises(LaunchError, match="stays on the one it has"):
        objEngine.install_server()


def test_the_page_offers_the_old_world(bench, window, monkeypatch, answers):
    """Choosing an older version asks about the world, when a newer one saved it."""
    bench.up()
    bench.objEngine.stop_server()
    until(lambda: not bench.objEngine.busy)
    objEngine = window.objEngine
    objLayout = objEngine.objLayout
    strWorldId = saves.active_world(objLayout)
    versions.write_record(objLayout, "100", "100")
    objEngine.objVersions.note(objLayout, "1.0.0", strWorldId, time.time() - 5000)
    versions.keep(objLayout, Task("Keep"))
    backup.create(objLayout, objEngine.backup_folder, "update", Task("Backup"))
    objMade = backup.list_backups(objEngine.backup_folder)[0]
    versions.write_record(objLayout, "101", "101")
    objEngine.objVersions.note(objLayout, "1.1.0", strWorldId, time.time() + 5)
    objKept = versions.kept(objLayout, objEngine.objVersions)[0]
    assert objEngine.world_for(objKept) == (True, objMade)
    window.open("updates:Palworld versions")
    pnlOlder = window.page.pnlOlder
    spin(lambda: pnlOlder.pnlKept.findChildren(QPushButton))
    assert "1.1.0" in pnlOlder.wgtNow.lblName.text()
    lstUsed = []
    monkeypatch.setattr(objEngine, "use_version", lambda *varWhat: lstUsed.append(varWhat))

    def with_world(frmAsk) -> bool:
        """Leaves the old world chosen."""
        assert frmAsk.findChild(QCheckBox).isChecked()
        return True

    def without_world(frmAsk) -> bool:
        """Keeps the world as it is now."""
        frmAsk.findChild(QCheckBox).setChecked(False)
        return True

    answers.extend((with_world, without_world, lambda _frmAsk: False))
    btnUse = next(btnOne for btnOne in pnlOlder.pnlKept.findChildren(QPushButton) if btnOne.text() == "Use")
    for _ in range(3):
        btnUse.click()
    assert lstUsed == [(objKept, objMade), (objKept, None)]
    # Undoing the update asks nothing, and takes the world that fits.
    objEngine.undo_update()
    assert lstUsed[2:] == [(objKept, objMade)]
    monkeypatch.setattr(versions, "kept", lambda *_varWhat: [])
    with pytest.raises(LaunchError, match="no older version"):
        objEngine.undo_update()


def test_steam_gets_the_whole_path_and_a_finished_download_without_a_server_is_explained(tmp_path, monkeypatch):
    """SteamCMD reads a short path from its own folder, so the server landed where nobody looked for it."""
    monkeypatch.chdir(tmp_path)
    lstSeen: list[list[str]] = []

    def answer(_objSteam: SteamCmd, lstArguments: list[str], *_: object) -> tuple[int, list[str]]:
        """Says that it worked, and writes nothing."""
        lstSeen.append(lstArguments)
        return 0, ["Success! App '2394010' fully installed."]

    monkeypatch.setattr(SteamCmd, "ensure", lambda _objSelf, _objTask: None)
    monkeypatch.setattr(SteamCmd, "_run", answer)
    monkeypatch.setattr(Task, "sleep", lambda _objTask, _dblSeconds: None)
    monkeypatch.setattr(steamcmd, "MINIMUM_FREE", 0)
    with pytest.raises(SteamError, match="files of the server are missing"):
        SteamCmd(tmp_path / "steam").install(ServerLayout(Path("server"), False), Task("Install"), lambda _strLine: None)
    assert str(tmp_path / "server") in lstSeen[0]
    lstOffline = ["[----] !!! Fatal Error: Steamcmd needs to be online to update."]
    monkeypatch.setattr(SteamCmd, "_run", lambda *_: (1, lstOffline))
    with pytest.raises(SteamError, match="cannot reach the internet"):
        SteamCmd(tmp_path / "steam").install(ServerLayout(Path("server"), False), Task("Install"), lambda _strLine: None)
