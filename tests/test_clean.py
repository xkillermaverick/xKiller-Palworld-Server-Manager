"""Checks that whatever does not belong in a world is found and taken away, and that nothing real is ever touched."""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import Bench, until
from test_worlds import WORLDS, contents, finished, world
from xkpal.core.worlds import check, clean, sources
from xkpal.core.worlds.people import HOST_ID, LEVEL, META, look
from xkpal.core.worlds.savefile import SaveError, SaveFile, open_file
from xkpal.core.worlds.sources import Place
from xkpal.core.worlds.tools import Target

__all__ = ["world"]

# The smallest thing that looks like a Windows program: its two beginnings, and nothing that could run.
PROGRAM = b"MZ" + bytes(58) + (128).to_bytes(4, "little") + bytes(64) + b"PE\0\0" + b"nothing" * 40
LINUX = b"\x7fELF\x02\x01\x01" + bytes(200)
PLAYER = f"Players/{HOST_ID}.sav"


def fixes(pthWorld: Path) -> dict[str, check.Fix]:
    """What a check wants to do about each file."""
    return {objOne.strFile: objOne.enmFix for objOne in check.check_world(pthWorld).lstFindings}


def keep_copy(pthWorld: Path, strName: str, dblMadeAt: float) -> Path:
    """Puts a good copy where the game keeps its own."""
    pthCopy = pthWorld / "backup" / "world" / strName
    shutil.copytree(WORLDS / "small", pthCopy)
    os.utime(pthCopy / LEVEL, (dblMadeAt, dblMadeAt))
    return pthCopy


@pytest.mark.parametrize("strWorld", ["small", "unicode"])
def test_real_saves_are_clean(strWorld: str) -> None:
    """Nothing in a real save is taken for something foreign, and its end is where it should be."""
    for pthFile in (WORLDS / strWorld).rglob("*.sav"):
        objSave = open_file(pthFile)
        assert clean.save_end(objSave.bytData) == len(objSave.bytData)
        assert not clean.behind_end(objSave)
        assert not clean.inside(objSave)


def test_what_was_added_is_cut_away(world: Path) -> None:
    """Data after the end goes, in the packed file and in the save itself. The world stays the same to the last byte."""
    dicWhole = contents(world)
    for strFile, bytMore in ((LEVEL, PROGRAM), (PLAYER, b"hello" * 100), (META, LINUX)):
        (world / strFile).write_bytes((world / strFile).read_bytes() + bytMore)
    objInner = open_file(world / "LocalData.sav")
    SaveFile(objInner.bytData + PROGRAM, "PlZ1").write(world / "LocalData.sav")
    objResult = check.check_world(world)
    assert fixes(world) == {
        LEVEL: check.Fix.CUT,
        PLAYER: check.Fix.CUT,
        META: check.Fix.LABEL,
        "LocalData.sav": check.Fix.CUT,
    }
    assert "a Windows program" in next(objOne.strText for objOne in objResult.lstFindings if objOne.strFile == LEVEL)
    check.repair_world(world, objResult, [])
    dicAfter = contents(world)
    assert {strFile for strFile in dicWhole if dicAfter[strFile] != dicWhole[strFile]} <= {META}
    assert not check.check_world(world).lstFindings


def test_zeros_after_the_end_are_harmless(world: Path) -> None:
    """A disk leaves zeros behind after a power cut. Nobody is bothered with that."""
    (world / LEVEL).write_bytes((world / LEVEL).read_bytes() + bytes(5000))
    assert not check.check_world(world).lstFindings


def test_a_save_behind_a_program_is_found_again(world: Path) -> None:
    """Some viruses put themselves in front of a file. The save behind it comes out whole."""
    dicWhole = contents(world)
    for strFile in (LEVEL, PLAYER):
        (world / strFile).write_bytes(PROGRAM + (world / strFile).read_bytes())
    objResult = check.check_world(world)
    assert fixes(world) == {LEVEL: check.Fix.BEGINNING, PLAYER: check.Fix.BEGINNING}
    assert objResult.lstFindings[0].strText.startswith("This is a Windows program, not a save.")
    check.repair_world(world, objResult, [])
    assert contents(world) == dicWhole


def test_a_program_inside_needs_a_copy(world: Path) -> None:
    """Something in the middle of a save cannot be cut out, so a good copy takes its place, and never a bad one."""
    dicWhole = contents(world)
    pthGood = keep_copy(world, "good", time.time() - 7200)
    pthBad = keep_copy(world, "bad", time.time() - 3600)
    objSave = open_file(world / LEVEL)
    intMiddle = len(objSave.bytData) // 2
    objSave.bytData[intMiddle : intMiddle + len(PROGRAM)] = PROGRAM
    objSave.write(world / LEVEL)
    objSave.write(pthBad / LEVEL)
    os.utime(pthBad / LEVEL, (time.time() - 3600,) * 2)
    objResult = check.check_world(world)
    assert (LEVEL, check.Fix.COPY) in {(objOne.strFile, objOne.enmFix) for objOne in objResult.lstFindings}
    check.repair_world(world, objResult, check.copies(world))
    dicAfter = contents(world)
    assert {strFile: dicAfter[strFile] for strFile in dicWhole} == dicWhole
    assert pthGood.is_dir()


def test_programs_beside_the_world_are_put_away(bench: Bench, world: Path) -> None:
    """Programs in the world's folder go into the closed folder, can come back, and then stay."""
    objEngine = bench.objEngine
    (world / "Players" / "helper.exe").write_bytes(PROGRAM)
    (world / "picture.png").write_bytes(LINUX)
    (world / "start.bat").write_text("echo hello")
    (world / "notes.txt").write_text("mine")
    shutil.make_archive(str(world / "older"), "zip", WORLDS / "small")
    objFound = sources.from_path(world)
    objResult = objEngine.objWorlds.check(objFound)
    assert {objOne.strFile for objOne in objResult.lstFindings} == {"Players/helper.exe", "picture.png", "start.bat"}
    finished(bench, objEngine.objWorlds.repair(objFound))
    assert not (world / "Players" / "helper.exe").exists()
    assert {objHeld.strName for objHeld in objEngine.objHeld.lstItems} == {"helper.exe", "picture.png", "start.bat"}
    assert (world / "notes.txt").is_file() and (world / "older.zip").is_file()
    objBatch = next(objHeld for objHeld in objEngine.objHeld.lstItems if objHeld.strName == "start.bat")
    objEngine.objHeld.let_through(objBatch)
    assert (world / "start.bat").read_text() == "echo hello"
    assert not objEngine.objWorlds.check(objFound).lstFindings


def test_a_world_goes_back_to_a_chosen_copy(bench: Bench, world: Path) -> None:
    """The chosen copy replaces the world with everybody in it. A damaged copy is refused, and nothing changes."""
    objEngine = bench.objEngine
    pthOld = keep_copy(world, "old", time.time() - 7200)
    pthNew = keep_copy(world, "new", time.time() - 3600)
    (pthNew / LEVEL).write_bytes(b"broken")
    (world / "Players" / f"{'F' * 32}.sav").write_bytes((world / PLAYER).read_bytes())
    (world / LEVEL).write_bytes(b"")
    objFound = sources.from_path(world)
    objNew, objOld = objEngine.objWorlds.older(objFound)
    assert (objNew.objCopy.pthFrom, objOld.objCopy.pthFrom, objOld.intPlayers) == (pthNew, pthOld, 1)
    objTask = objEngine.objWorlds.repair(objFound, objNew.objCopy)
    assert objTask.objFinished.wait(60)
    assert "Choose another one" in objTask.strProblem
    assert (world / LEVEL).read_bytes() == b""
    finished(bench, objEngine.objWorlds.repair(objFound, objOld.objCopy))
    assert objEngine.objWorlds.objOutcome.strTitle == "The world was replaced with an older copy"
    assert look(world).lstPeople and [pthFile.stem for pthFile in (world / "Players").glob("*.sav")] == [HOST_ID]
    # The world from before is kept, with the player who is not in the older one.
    assert len(list((objEngine.backup_folder / "Other worlds").glob(f"*/Players/{'F' * 32}.sav"))) == 1


def test_the_server_goes_back_to_a_backup(bench: Bench, world: Path) -> None:
    """The world on the server is replaced by a backup of this app while it runs, and starts again. A trial comes first."""
    objEngine = bench.objEngine
    finished(bench, objEngine.objWorlds.move(sources.from_path(world), Target(Place.SERVER)))
    bench.up()
    objEngine.back_up()
    until(lambda: not objEngine.busy)
    objFound = objEngine.objWorlds.find()[0]
    (objOlder, *_lstRest) = objEngine.objWorlds.older(objFound)
    assert objOlder.objCopy.pthFrom.suffix == ".zip" and objOlder.intPlayers == 1
    shutil.rmtree(objFound.pthFrom / "Players")
    finished(bench, objEngine.objWorlds.repair(objFound, objOlder.objCopy))
    assert [pthFile.stem for pthFile in (objFound.pthFrom / "Players").glob("*.sav")] == [HOST_ID]
    until(lambda: objEngine.objProcess is not None and objEngine.objProcess.running())


def test_a_damaged_world_is_put_right_before_the_start(bench: Bench, world: Path) -> None:
    """With the switch on, the server never sees a damaged world. When nothing helps, it stays off."""
    objEngine = bench.objEngine
    finished(bench, objEngine.objWorlds.move(sources.from_path(world), Target(Place.SERVER)))
    pthWorld = objEngine.objWorlds.find()[0].pthFrom
    dicWhole = contents(pthWorld)
    bench.enable("world_check")
    (pthWorld / LEVEL).write_bytes(PROGRAM + (pthWorld / LEVEL).read_bytes())
    bench.up()
    assert {strFile: contents(pthWorld)[strFile] for strFile in dicWhole} == dicWhole
    assert any("was put right" in objOne.strTitle for objOne in objEngine.objHistory.recent(20))
    objEngine.stop_server()
    until(lambda: not objEngine.busy)
    for pthZip in objEngine.backup_folder.glob("*.zip"):
        pthZip.unlink()
    (pthWorld / LEVEL).write_bytes(b"gone")
    objTask = objEngine.start_server()
    assert objTask.objFinished.wait(60)
    assert "no good copy" in objTask.strProblem
    assert (pthWorld / LEVEL).read_bytes() == b"gone"
    assert objEngine.objProcess is not None and not objEngine.objProcess.running()


def test_scanners_see_the_unpacked_save(bench: Bench, world: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A virus scanner gets the saves unpacked. Its warning is told, and never acted on without the user."""
    objEngine = bench.objEngine
    lstSeen = []

    def look_into(pthFolder: Path) -> list[tuple[str, str, str]]:
        """Stands in for the scanners."""
        lstSeen.extend(pthFile.read_bytes()[:4] for pthFile in sorted(pthFolder.iterdir()))
        return [("0.bin", "ClamAV", "Win.Test-1")]

    monkeypatch.setattr(objEngine.objFeatures, "get", lambda _strKey: SimpleNamespace(look_into=look_into))
    objResult = objEngine.objWorlds.check(sources.from_path(world))
    assert set(lstSeen) == {b"GVAS"} and len(lstSeen) == 5
    (objOne,) = objResult.lstFindings
    assert (objOne.strFile, objOne.enmFix, objResult.blnGood, objResult.blnFixable) == (LEVEL, check.Fix.NONE, False, False)
    assert "Win.Test-1" in objOne.strText


def test_chance_is_no_program() -> None:
    """The two letters every Windows program starts with are found in any large file."""
    assert not clean.program_in(b"MZ" * 5000)
    assert not clean.program_in(b"PK\x03\x04" + b"\xff" * 100)
    assert clean.program_in(b"x" * 1000 + PROGRAM) == "a Windows program"
    assert clean.program_in(b"x" * 1000 + LINUX) == "a Linux program"
    with pytest.raises(SaveError):
        open_file(Path("not there.sav"))
