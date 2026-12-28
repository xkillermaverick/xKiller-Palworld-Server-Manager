"""The watch over what belongs to the server and to the app: what is told, and above all what is not."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from conftest import Bench, spin, until, words
from xkpal.core import backup, ownwork, saves
from xkpal.core.events import Kind
from xkpal.core.files import write_atomic
from xkpal.core.parts import watch
from xkpal.core.watching import areas, belongings, looks, openings, programs
from xkpal.core.watching.belongings import Belongings
from xkpal.core.watching.programs import PARTLY, Programs, print_of
from xkpal.core.worlds.savefile import START

ALL = tuple(looks.LOOKS)
WORLD_ID = "A" * 32


@pytest.fixture(autouse=True)
def _quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nobody else is writing here, so there is nothing to wait for."""
    monkeypatch.setattr(belongings, "_SETTLE", 0.0)


@pytest.fixture
def home(bench: Bench) -> Bench:
    """A server with a world of two characters, a ban and two backups, all of it looked at once."""
    objLayout = bench.objEngine.objLayout
    bench.objEngine.change_world_settings({"ExpRate": "1.000000"})
    pthWorld = objLayout.worlds / WORLD_ID
    (pthWorld / "Players").mkdir(parents=True)
    (pthWorld / "Level.sav").write_bytes(START + b"x" * 5000)
    for strName in ("1" * 32, "2" * 32):
        (pthWorld / "Players" / f"{strName}.sav").write_bytes(START)
    saves.set_active_world(objLayout, WORLD_ID)
    objLayout.ban_list.parent.mkdir(parents=True, exist_ok=True)
    objLayout.ban_list.write_text("steam_1,5\nsteam_2,6\n", encoding="utf-8")
    bench.objEngine.backup_folder.mkdir(parents=True, exist_ok=True)
    for strName in ("one.zip", "two.zip"):
        (bench.objEngine.backup_folder / strName).write_bytes(b"PK" * 50)
    assert look(bench) == []
    return bench


def look(bench: Bench, *strParts: str, blnRunning: bool = False) -> list[str]:
    """One look, as the titles of what it found."""
    objLooked = record(bench).look(bench.objEngine, strParts or ALL, blnRunning=blnRunning)
    return [objDoubt.strTitle for objDoubt in objLooked]


def record(bench: Bench) -> Belongings:
    """The record of this server."""
    return Belongings(bench.objEngine.objPaths.belongings)


def world_of(bench: Bench) -> Path:
    """The folder of the world the server loads."""
    return bench.objEngine.objLayout.worlds / WORLD_ID


# Nothing to say


def test_what_the_app_does_itself_is_never_told(home: Bench) -> None:
    """Settings, bans, worlds, backups and accounts, all changed by the app."""
    objEngine = home.objEngine
    objEngine.change_world_settings({"ExpRate": "3.000000", "AdminPassword": '"another-Pass-1"'})
    objEngine.save_settings()
    objEngine.objSecrets.set("something", "secret")
    ownwork.removed("ban:steam_1")
    objEngine.objLayout.ban_list.write_text("steam_2,6\n", encoding="utf-8")
    backup.remove(objEngine.backup_folder / "one.zip")
    strOther = "B" * 32
    (objEngine.objLayout.worlds / strOther).mkdir()
    saves.set_active_world(objEngine.objLayout, strOther)
    assert look(home) == []
    assert look(home) == [] and record(home).known().lstDoubts == []


def test_the_server_may_write_its_settings_in_its_own_way(home: Bench) -> None:
    """It writes 1 as 1.000000 and adds what an update brought. Neither is a change."""
    objLayout = home.objEngine.objLayout
    strText = objLayout.world_settings.read_text(encoding="utf-8")
    assert "ExpRate=1.000000" in strText
    strText = strText.replace("ExpRate=1.000000", "ExpRate=1.0").replace("ServerName=", "BrandNew=5,ServerName=")
    objLayout.world_settings.write_text(strText, encoding="utf-8")
    assert look(home, looks.SETTINGS) == []


def test_a_change_while_the_app_is_closed_is_seen_later(home: Bench) -> None:
    """The record outlives the app, and so do its own notes."""
    pthSettings = home.objEngine.objPaths.settings
    pthSettings.write_text(pthSettings.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    assert look(home, looks.OWN) == ["This app's settings were changed outside this app"]
    write_atomic(pthSettings, b"{}")
    assert look(home, looks.OWN) == []


# Settings and bans


def test_a_setting_from_outside_is_told_with_both_values(home: Bench) -> None:
    """A password only as changed, never with what it is."""
    objLayout = home.objEngine.objLayout
    strText = objLayout.world_settings.read_text(encoding="utf-8")
    strPassword = home.objEngine.objWorld.connection().strPassword
    strText = strText.replace("ExpRate=1.000000", "ExpRate=9.000000").replace(strPassword, "stolen-now-77")
    objLayout.world_settings.write_text(strText, encoding="utf-8")
    assert len(look(home, looks.SETTINGS)) == 2
    objSeen = record(home).known()
    dicWords = {objDoubt.strPage: objDoubt.strWords for objDoubt in objSeen.lstDoubts}
    assert "from 1 to 9" in dicWords["world:ExpRate"] and "set a new one" in dicWords["world:AdminPassword"]
    strRecord = home.objEngine.objPaths.belongings.read_text(encoding="utf-8")
    assert "stolen-now-77" not in strRecord and strPassword not in strRecord
    assert look(home, looks.SETTINGS) == []


def test_settings_that_are_gone(home: Bench) -> None:
    """Without the file the server runs with the standard ones and without a password."""
    home.objEngine.objLayout.world_settings.unlink()
    assert look(home, looks.SETTINGS) == ["The world settings are gone"]


def test_bans_that_somebody_lifted(home: Bench) -> None:
    """New bans are fine. Many that go at once are one line."""
    pthBans = home.objEngine.objLayout.ban_list
    pthBans.write_text("steam_2,6\n" + "".join(f"steam_9{intOne},1\n" for intOne in range(8)), encoding="utf-8")
    assert look(home, looks.BANS) == ["The ban of steam_1 was lifted outside this app"]
    pthBans.write_text("", encoding="utf-8")
    assert look(home, looks.BANS) == ["9 bans were lifted outside this app"]


# The world


def test_a_world_that_is_gone_damaged_or_small(home: Bench) -> None:
    """Each is told once, and never while the game may be writing it."""
    pthLevel = world_of(home) / "Level.sav"
    objRecord = record(home)
    bytGood = pthLevel.read_bytes()
    pthLevel.write_bytes(b"\0" * 5000)
    assert objRecord.look(home.objEngine, [looks.WORLD], blnRunning=True) == []
    lstFound = objRecord.look(home.objEngine, [looks.WORLD], blnRunning=True)
    assert [objDoubt.strTitle for objDoubt in lstFound] == ["The world's save looks damaged"]
    assert objRecord.look(home.objEngine, [looks.WORLD], blnRunning=True) == []
    pthLevel.write_bytes(START + b"x" * 100)
    assert look(home, looks.WORLD) == ["The world became much smaller"]
    pthLevel.unlink()
    assert look(home, looks.WORLD) == ["The world's save is gone"]
    record(home).settle()
    assert look(home, looks.WORLD) == [] and look(home, looks.WORLD) == []
    pthLevel.write_bytes(bytGood)
    assert look(home, looks.WORLD) == []


def test_characters_that_disappear_and_a_program_beside_them(home: Bench) -> None:
    """Both stay on the list until somebody says that it is fine."""
    (world_of(home) / "Players" / f"{'1' * 32}.sav").unlink()
    (world_of(home) / "helper.exe").write_bytes(b"anything")
    assert look(home, looks.WORLD) == [
        "1 character disappeared from the world",
        "helper.exe does not belong in the world",
    ]
    assert look(home, looks.WORLD) == []
    record(home).settle()
    assert look(home, looks.WORLD) == [] and look(home, looks.WORLD) == []


def test_another_world_from_outside(home: Bench) -> None:
    """Somebody edited the file that names the world."""
    pthUser = home.objEngine.objLayout.user_settings
    pthUser.write_text(pthUser.read_text(encoding="utf-8").replace(WORLD_ID, "C" * 32), encoding="utf-8")
    assert look(home, looks.WORLD) == ["The server loads another world now"]


# Backups


def test_backups_that_go_or_change(home: Bench) -> None:
    """An hour more or less is only the clock of the drive, and a drive that is away is no theft."""
    pthFolder = home.objEngine.backup_folder
    objDetails = (pthFolder / "one.zip").stat()
    os.utime(pthFolder / "one.zip", (objDetails.st_atime, objDetails.st_mtime + 3600))
    assert look(home, looks.BACKUPS) == []
    pthAway = pthFolder.with_name("away")
    pthFolder.rename(pthAway)
    assert look(home, looks.BACKUPS) == []
    pthAway.rename(pthFolder)
    assert look(home, looks.BACKUPS) == []
    (pthFolder / "one.zip").unlink()
    (pthFolder / "two.zip").write_bytes(b"something else")
    assert look(home, looks.BACKUPS) == ["1 backup disappeared", "1 backup changed afterwards"]


# The app itself


def test_accounts_and_plugins_of_the_site(home: Bench) -> None:
    """Somebody gives themselves an account, and a page appears."""
    pthSite = home.objEngine.objPaths.pthRoot / "site"
    pthSite.mkdir(exist_ok=True)
    write_atomic(pthSite / "people.json", b'{"members": []}')
    assert look(home) == []
    (pthSite / "people.json").write_text(json.dumps({"members": ["me"]}), encoding="utf-8")
    (pthSite / "plug-ins" / "map").mkdir(parents=True)
    (pthSite / "plug-ins" / "map" / "page.html").write_text("hello", encoding="utf-8")
    assert look(home) == [
        "The accounts of the control panel were changed outside this app",
        "The plug-in map was not added by this app",
    ]
    (pthSite / "plug-ins" / "map" / "page.html").write_text("other", encoding="utf-8")
    assert look(home) == ["The plug-in map was changed outside this app"]


def test_a_part_that_was_off_begins_again(home: Bench) -> None:
    """Nobody knows what happened meanwhile, so it is learned."""
    assert look(home, looks.WORLD) == []
    (home.objEngine.backup_folder / "one.zip").unlink()
    assert look(home) == [] and look(home) == []


def test_damaged_notes_and_records_count_as_none(home: Bench) -> None:
    """The watch learns again, and says nothing wrong."""
    objPaths = home.objEngine.objPaths
    (objPaths.pthRoot / "own-work.json").write_text('{"turns": 5, "files": []}', encoding="utf-8")
    objPaths.belongings.write_text("[1]", encoding="utf-8")
    assert look(home) == []


# Program files


def test_new_kinds_of_files_are_learned_silently(tmp_path: Path) -> None:
    """A record from before scripts and packages counted does not call all of them new."""
    pthRoot, pthRecord = tmp_path / "server", tmp_path / "watched.json"
    pthRoot.mkdir()
    (pthRoot / "game.so").write_text("1")
    objOld = Programs(pthRecord, (".so",))
    objOld.look(pthRoot, "1", {}, blnThorough=True)
    dicRow = json.loads(pthRecord.read_text(encoding="utf-8"))
    del dicRow["kinds"]
    pthRecord.write_text(json.dumps(dicRow), encoding="utf-8")
    (pthRoot / "main.lua").write_text("print(1)")
    assert Programs(pthRecord).look(pthRoot, "1", {}, blnThorough=True) == []
    (pthRoot / "other.lua").write_text("print(2)")
    assert [objOne.strFile for objOne in Programs(pthRecord).look(pthRoot, "1", {}, blnThorough=True)] == ["other.lua"]


def test_only_the_servers_own_places_are_left_out(tmp_path: Path) -> None:
    """A copy for a test, kept versions and saves say nothing. A mod's folder with such a name hides nothing."""
    for strFolder in ("test-run/Pal", "kept-versions/1", "Pal/Saved", "steamapps", "Pal/Mods/saved", "Pal/test-run"):
        (tmp_path / strFolder).mkdir(parents=True)
        (tmp_path / strFolder / "one.dll").write_bytes(b"MZ")
    lstSeen = sorted(pthFile.relative_to(tmp_path).as_posix() for pthFile in programs.files(tmp_path))
    assert lstSeen == ["Pal/Mods/saved/one.dll", "Pal/test-run/one.dll"]


def test_very_large_files_are_read_in_parts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The beginning, the end and places in between count."""
    monkeypatch.setattr(programs, "_WHOLE", 1000)
    monkeypatch.setattr(programs, "_PIECE", 100)
    pthFile = tmp_path / "game.pak"
    bytAll = bytearray(os.urandom(20_000))
    pthFile.write_bytes(bytAll)
    strBefore = print_of(pthFile, len(bytAll))
    assert strBefore.startswith(PARTLY) and strBefore == print_of(pthFile, len(bytAll))
    bytAll[-1] ^= 1
    pthFile.write_bytes(bytAll)
    assert print_of(pthFile, len(bytAll)) != strBefore


# What stands open, and what is protected


def test_missing_backups_and_a_full_disk_stand_open(home: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both take away the way back after an attack."""
    lstTitles = [objOne.strTitle for objOne in openings.find(home.objEngine)]
    assert "Automatic backups are off" in lstTitles
    home.enable("backups")
    monkeypatch.setattr(openings, "LITTLE_ROOM", 1 << 60)
    lstTitles = [objOne.strTitle for objOne in openings.find(home.objEngine)]
    assert "All backups are in one place" in lstTitles and "The disk is nearly full" in lstTitles


def test_every_part_can_be_turned_on(bench: Bench) -> None:
    """The list says what is on, what is off and what is not needed."""
    objEngine = bench.objEngine
    for objArea in areas.AREAS:
        if objArea.state(objEngine) is areas.State.OFF:
            objArea.turn_on(objEngine)
        assert objArea.state(objEngine) in (areas.State.ON, areas.State.NOT_HERE), objArea.strTitle
    objEngine.settings.objWatch.blnWorld = False
    assert [objArea.strTitle for objArea in areas.AREAS if objArea.state(objEngine) is areas.State.OFF] == ["The world"]


# With the running app


def test_the_page_tells_and_forgets(bench: Bench, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """Turned on from the list, it tells of a change while the server is stopped, and takes it off when it is fine."""
    from PySide6.QtWidgets import QPushButton

    monkeypatch.setattr(watch, "EVERY", 0.1)
    monkeypatch.setattr(watch, "MINUTE", 0.1)
    bench.objEngine.change_world_settings({"ExpRate": "1.000000"})
    window.open("protection")
    pnlWatch = window.page.pnlWatch
    spin(lambda: "Control ports and traffic" in words(pnlWatch.pnlAreas))
    pnlWatch.pnlAreas.btnAll.click()
    spin(lambda: bench.objEngine.objFeatures.get(watch.FEATURE) and not pnlWatch.pnlAreas.btnAll.isVisible())
    assert pnlWatch.pnlForm.chkPower.isChecked()
    pthRecord = bench.objEngine.objPaths.belongings
    spin(lambda: looks.PLUGINS in record(bench).known().lstLearned)
    pthSettings = bench.objEngine.objLayout.world_settings
    pthSettings.write_text(
        pthSettings.read_text(encoding="utf-8").replace("ExpRate=1.000000", "ExpRate=9.000000"), encoding="utf-8"
    )
    until(
        lambda: any(
            objEvent.strKind == Kind.WATCH and "outside this app" in objEvent.strTitle for objEvent in bench.lstEvents
        )
    )
    spin(lambda: "It went from 1 to 9." in words(pnlWatch.pnlDoubts))
    next(btnOne for btnOne in pnlWatch.pnlDoubts.findChildren(QPushButton) if btnOne.text() == "Allow").click()
    spin(lambda: not pnlWatch.pnlDoubts.isVisible())
    bench.objEngine.settings.dicFeatures[watch.FEATURE] = False
    bench.objEngine.save_settings()
    until(lambda: not pthRecord.exists())
