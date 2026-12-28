"""Backups beside the ones that Palworld makes: listing, restoring, keeping, who makes them, and which disk they are on."""

from __future__ import annotations

import os
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from conftest import Bench, spin, until, words
from xkpal.core import backup, disks, gamecopies, saves
from xkpal.core.settings import BackupSettings
from xkpal.core.worlds.savefile import SaveFile

WORLDS = Path(__file__).parent / "worlds" / "small"


def copy_of(pthWorld: Path, dblMade: float, bytLevel: bytes = b"") -> Path:
    """Makes a copy the way Palworld does: named after the time, with the world and its players."""
    pthCopy = pthWorld / "backup" / "world" / datetime.fromtimestamp(dblMade, UTC).strftime("%Y.%m.%d-%H.%M.%S")
    (pthCopy / "Players").mkdir(parents=True)
    bytSave = SaveFile(bytearray(b"GVAS" + bytLevel), "none").packed()
    for pthFile in (pthCopy / "Level.sav", pthCopy / "Players" / f"{'0' * 31}1.sav"):
        pthFile.write_bytes(bytSave)
        os.utime(pthFile, (dblMade, dblMade))
    return pthCopy


@pytest.fixture
def world(bench: Bench) -> Path:
    """The world of the stand-in server, which is stopped again."""
    bench.up()
    objEngine = bench.objEngine
    objEngine.stop_server(0)
    until(lambda: not objEngine.objSnapshot.running and objEngine.objSnapshot.objTask is None)
    return objEngine.objLayout.worlds / saves.active_world(objEngine.objLayout)


def test_the_copies_are_found_with_the_time_they_were_made(world: Path) -> None:
    dblNow = int(time.time())
    copy_of(world, dblNow - 7200)
    copy_of(world, dblNow - 60)
    # A copy that was cut off by a full disk is none.
    (world / "backup" / "world" / "2026.01.01-00.00.00").mkdir()
    (world / "backup" / "world" / "2026.01.01-00.00.00" / "Level.sav").write_bytes(b"")
    lstFound = gamecopies.list_copies(world)
    assert [objOne.dblMadeAt for objOne in lstFound] == [dblNow - 60, dblNow - 7200]
    assert {objOne.label for objOne in lstFound} == {"Made by Palworld"}
    assert all(objOne.intSize > 20 for objOne in lstFound)


def test_going_back_to_a_copy_of_palworld(bench: Bench, world: Path) -> None:
    objEngine = bench.objEngine
    copy_of(world, time.time() - 3600, b"an hour ago")
    (world / "WorldOption.sav").write_bytes(b"own settings")
    (objCopy,) = gamecopies.active(objEngine.objLayout)
    objEngine.restore(objCopy).objFinished.wait(60)
    assert "World restored" in bench.titles()
    assert (world / "Level.sav").read_bytes() == (objCopy.pthLocation / "Level.sav").read_bytes()
    # What Palworld does not copy stays, and so do its own copies.
    assert (world / "WorldOption.sav").read_bytes() == b"own settings"
    assert objCopy.pthLocation.is_dir()
    # The world from before and the copy that was used are both in the list now.
    assert {objOne.strReason for objOne in backup.list_backups(objEngine.backup_folder)} >= {"restore", backup.FROM_GAME}


def test_a_damaged_copy_never_reaches_the_world(bench: Bench, world: Path) -> None:
    objEngine = bench.objEngine
    pthCopy = copy_of(world, time.time() - 3600)
    (pthCopy / "Level.sav").write_bytes(b"\0" * 400)
    bytBefore = (world / "Level.sav").read_bytes()
    objEngine.start_server()
    until(lambda: objEngine.objSnapshot.running and objEngine.objSnapshot.objTask is None)
    (objCopy,) = gamecopies.active(objEngine.objLayout)
    dblStarted = objEngine.objSnapshot.dblStartedAt
    objTask = objEngine.restore(objCopy)
    objTask.objFinished.wait(60)
    assert "damaged" in objTask.strProblem
    # It was noticed before anybody was disconnected.
    until(lambda: objEngine.objSnapshot.objTask is None)
    assert objEngine.objSnapshot.dblStartedAt == dblStarted
    assert len((world / "Level.sav").read_bytes()) >= len(bytBefore) > 0


def test_a_kept_copy_stays_when_room_is_made(bench: Bench, world: Path) -> None:
    objEngine = bench.objEngine
    copy_of(world, time.time() - 3600)
    objEngine.keep_copy(gamecopies.active(objEngine.objLayout)[0]).objFinished.wait(60)
    (objKept,) = backup.list_backups(objEngine.backup_folder)
    assert backup.check(objKept.pthLocation) == world.name
    for intHour in range(1, 5):
        strStamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(time.time() - intHour * 3600))
        (objEngine.backup_folder / f"palworld-{strStamp}-auto.zip").write_bytes(b"x")
    backup.tidy(objEngine.backup_folder, BackupSettings(strKeep="count", intKeepCount=2, intKeepDays=0))
    lstLeft = [objOne.strReason for objOne in backup.list_backups(objEngine.backup_folder)]
    assert lstLeft == [backup.FROM_GAME, "auto", "auto"]


def test_who_makes_backups(bench: Bench, world: Path) -> None:
    objEngine = bench.objEngine
    objEngine.settings.dicFeatures["backups"] = True
    assert gamecopies.makers(objEngine) == gamecopies.BOTH
    assert gamecopies.choose(objEngine, gamecopies.APP)
    assert objEngine.objWorld.raw()[gamecopies.SETTING] == "False"
    assert gamecopies.makers(objEngine) == gamecopies.APP
    assert gamecopies.choose(objEngine, gamecopies.GAME)
    assert not objEngine.settings.dicFeatures["backups"]
    objEngine.start_server()
    until(lambda: objEngine.objSnapshot.running and objEngine.objSnapshot.objTask is None)
    # Palworld reads its settings only when it starts. The choice counts at once, and the page says that it waits.
    assert not gamecopies.choose(objEngine, gamecopies.NOBODY)
    assert gamecopies.makers(objEngine) == gamecopies.NOBODY
    assert gamecopies.waits(objEngine)


def test_backups_move_to_another_folder(bench: Bench, world: Path, tmp_path: Path) -> None:
    objEngine = bench.objEngine
    objEngine.back_up().objFinished.wait(60)
    (objMade,) = backup.list_backups(objEngine.backup_folder)
    objEngine.move_backups(tmp_path / "Other disk" / "Palworld backups").objFinished.wait(60)
    assert objEngine.backup_folder == tmp_path / "Other disk" / "Palworld backups"
    assert not objMade.pthLocation.exists()
    (objMoved,) = backup.list_backups(objEngine.backup_folder)
    assert objMoved.dblMadeAt == objMade.dblMadeAt
    assert backup.check(objMoved.pthLocation) == world.name


def test_no_backup_while_nobody_plays(bench: Bench) -> None:
    bench.up()
    objEngine = bench.objEngine
    bench.enable("backups")
    until(lambda: objEngine.objFeatures.get("backups") is not None)
    objPart = objEngine.objFeatures.get("backups")
    objEngine.back_up().objFinished.wait(60)
    dblSoon = time.time() + 4000
    # Nobody was there since the last backup.
    objPart._dblPlayedAt = time.time() - 9000
    objPart._look_who_plays = lambda _dblNow: None
    objPart.tick(dblSoon)
    assert objPart.dblDueAt is None
    assert len(backup.list_backups(objEngine.backup_folder)) == 1
    # Somebody played, so the next look makes one.
    objPart._dblPlayedAt = time.time() + 5
    pthLevel = objEngine.objLayout.worlds / saves.active_world(objEngine.objLayout) / "Level.sav"
    os.utime(pthLevel, (time.time() + 5, time.time() + 5))
    until(lambda: not objEngine.busy)
    objPart.tick(dblSoon + 60)
    until(lambda: len(backup.list_backups(objEngine.backup_folder)) == 2)


# Which disk


def test_one_folder_is_on_one_disk(tmp_path: Path) -> None:
    # Containers may not say, but nothing is ever on another disk than itself.
    assert disks.apart(tmp_path, tmp_path / "not" / "there" / "yet") is not True


@pytest.mark.skipif(os.name == "nt", reason="Windows has no such folders, and does not let everybody make links.")
def test_joined_and_encrypted_disks_of_linux(tmp_path: Path) -> None:
    pthDisk = tmp_path / "block" / "nvme0n1"
    (pthDisk / "nvme0n1p2").mkdir(parents=True)
    (pthDisk / "nvme0n1p2" / "partition").write_text("2")
    pthOther = tmp_path / "block" / "sda"
    pthOther.mkdir()
    pthJoined = tmp_path / "block" / "dm-0"
    (pthJoined / "slaves").mkdir(parents=True)
    (pthJoined / "slaves" / "nvme0n1p2").symlink_to(pthDisk / "nvme0n1p2")
    assert disks._under(pthDisk / "nvme0n1p2") == {"nvme0n1"}
    assert disks._under(pthJoined) == {"nvme0n1"}
    (pthJoined / "slaves" / "sda").symlink_to(pthOther)
    assert disks._under(pthJoined) == {"nvme0n1", "sda"}


@pytest.mark.skipif(os.name != "nt", reason="Only Windows gives disks a number.")
def test_windows_tells_the_number_of_a_disk() -> None:
    assert disks._number_on_windows(Path(os.environ["SYSTEMROOT"]))


def test_a_better_place_is_only_offered_when_it_helps(bench: Bench, world: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pthUsb = Path("/usb") if os.name != "nt" else Path("U:/")
    monkeypatch.setattr(disks, "roomiest_other", lambda _pthPlace: pthUsb)
    for varApart, varWanted in ((False, pthUsb / "Palworld backups"), (None, None), (True, bench.objEngine.backup_folder)):
        monkeypatch.setattr(disks, "apart", lambda *_: varApart)  # noqa: B023
        assert gamecopies.better_place(bench.objEngine) == varWanted


# The page


def test_the_page_shows_both_kinds(bench: Bench, world: Path, window, answers, monkeypatch, tmp_path: Path) -> None:
    objEngine = bench.objEngine
    copy_of(world, time.time() - 3600)
    copy_of(world, time.time() - 7200)
    pthOther = tmp_path / "usb"
    pthOther.mkdir()
    monkeypatch.setattr(disks, "roomiest_other", lambda _pthPlace: pthOther)
    monkeypatch.setattr(disks, "apart", lambda _pthOne, pthTwo: pthTwo.is_relative_to(pthOther))
    objEngine.settings.dicFeatures["backups"] = True
    objEngine.back_up().objFinished.wait(60)
    window.open("backups")
    wgtPage = window.page
    spin(lambda: len(wgtPage._objSeen.lstGame) == 2 and len(wgtPage._objSeen.lstMade) == 1)
    strPage = words(wgtPage)
    assert "Two sets." in strPage
    assert "Everything is on one disk" in strPage
    assert [objOne.strReason for objOne in wgtPage.tblList.objModel.lstItems] == ["manual"]
    wgtPage.wgtKinds.pick(1)
    assert {objOne.strReason for objOne in wgtPage.tblList.objModel.lstItems} == {backup.FROM_GAME}
    # The button puts the backups on the other disk and takes the ones that are there along.
    answers.append(lambda _objDialog: True)
    spin(lambda: wgtPage.btnBetter.isEnabled())
    wgtPage.btnBetter.click()
    spin(lambda: objEngine.backup_folder == pthOther / "Palworld backups" and not objEngine.busy)
    spin(lambda: wgtPage._objSeen.blnApart is True and len(wgtPage._objSeen.lstMade) == 1)
    assert not wgtPage.wgtDisk.isVisible()
