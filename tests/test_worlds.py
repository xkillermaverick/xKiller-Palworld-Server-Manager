"""Checks the world tools on two real worlds: opening, moving, handing over, repairing and converting."""

from __future__ import annotations

import hashlib
import json
import shutil
import struct
import time
import zipfile
from pathlib import Path

import pytest

from conftest import Bench, until
from xkpal.core import backup, presets, saves
from xkpal.core.rest import Player
from xkpal.core.worlds import check, convert, moves, options, sources, unpack, xbox
from xkpal.core.worlds.links import Account
from xkpal.core.worlds.people import HOST_ID, LEVEL, LOCAL, META, OPTIONS, look, player_files
from xkpal.core.worlds.savefile import SaveError, open_bytes, open_file
from xkpal.core.worlds.sources import Place
from xkpal.core.worlds.steamid import player_id, steam_id
from xkpal.core.worlds.tools import Target, rules_file

WORLDS = Path(__file__).parent / "worlds"
STEAM = "76561198000000000"
ON_SERVER = player_id(STEAM)
WORLD_ID = "ABCDEF0123456789ABCDEF0123456789"


@pytest.fixture
def world(tmp_path: Path) -> Path:
    """A copy of a real co-op world."""
    pthWorld = tmp_path / "game" / STEAM / WORLD_ID
    shutil.copytree(WORLDS / "small", pthWorld)
    return pthWorld


def contents(pthWorld: Path) -> dict[str, str]:
    """What is in every save, however it is packed."""
    return {
        pthFile.relative_to(pthWorld).as_posix(): hashlib.sha256(open_file(pthFile).bytData).hexdigest()
        for pthFile in sorted(pthWorld.rglob("*.sav"))
    }


# Opening


def test_new_packing_is_understood() -> None:
    """Newer games pack with another method. Its plain blocks and a damaged file are enough to test the way in."""
    bytData = b"GVAS" + bytes(range(256)) * 8
    bytPacked = b"\xcc\x06" + bytData
    bytFile = struct.pack("<II", len(bytData), len(bytPacked)) + b"PlM1" + bytPacked
    assert open_bytes(bytFile).bytData == bytData
    assert unpack.unpack(bytPacked, len(bytData)) == bytData
    for bytBad in (bytFile[:40], bytFile[:8] + b"XXX1" + bytPacked, b"", bytes(100)):
        with pytest.raises(SaveError):
            open_bytes(bytBad)


def test_people_and_their_ids() -> None:
    """Names with every kind of letter arrive whole, and a Steam ID leads to the right player."""
    objWorld = look(WORLDS / "small")
    assert [(objOne.strName, objOne.intLevel, objOne.blnHost) for objOne in objWorld.lstPeople] == [("Deathsnacks", 3, True)]
    assert (objWorld.intPals, objWorld.objHost.blnFile) == (2, True)
    assert "テスト" in look(WORLDS / "unicode").lstPeople[0].strName
    assert steam_id("https://steamcommunity.com/profiles/76561198000000000/") == STEAM
    assert steam_id("somebody") == ""
    assert ON_SERVER.endswith("0" * 24)
    with pytest.raises(ValueError, match="17 digits"):
        player_id("123")


# Moving


@pytest.mark.parametrize("strWorld", ["small", "unicode"])
def test_there_and_back_is_the_same(tmp_path: Path, strWorld: str) -> None:
    """To a server and back again leaves every save as it was, apart from the menu's small label."""
    shutil.copytree(WORLDS / strWorld, tmp_path / "w")
    dicBefore = contents(tmp_path / "w")
    objReport = moves.to_server(tmp_path / "w", ON_SERVER)
    assert objReport.lstMoved[0][1:] == (HOST_ID, ON_SERVER)
    assert list(player_files(tmp_path / "w")) == [ON_SERVER]
    assert not (tmp_path / "w" / OPTIONS).exists()
    assert look(tmp_path / "w").objHost is None
    for strFile in (LOCAL, OPTIONS):
        (tmp_path / "w" / f"{strFile}.aside").replace(tmp_path / "w" / strFile)
    moves.to_coop(tmp_path / "w", ON_SERVER)
    dicAfter = contents(tmp_path / "w")
    assert {strFile for strFile in dicBefore if dicBefore[strFile] != dicAfter[strFile]} <= {META}


def test_pals_keep_their_label(world: Path) -> None:
    """The host's ID is also the label of every Pal. A tool that changes it there makes the Pals disappear."""
    moves.to_server(world, ON_SERVER)
    objWorld = look(world)
    assert (objWorld.intPals, objWorld.lstPeople[0].intPals) == (2, 2)


def test_moves_that_make_no_sense(world: Path) -> None:
    """Nobody can be lost by a wrong choice."""
    for dicMoves in ({"F" * 32: ON_SERVER}, {HOST_ID: "A" * 32, "F" * 32: "A" * 32}):
        with pytest.raises(SaveError):
            moves.change_people(world, dicMoves)
    assert moves.change_people(world, {HOST_ID: HOST_ID}).lstMoved == []


def test_rules_travel(world: Path, tmp_path: Path) -> None:
    """A co-op world's rules become the server's settings and the other way round, without passwords."""
    objOptions = options.options_of(world)
    assert objOptions.dicWorld["PalEggDefaultHatchingTime"] == "2.000000"
    dicServer = {"ExpRate": "3.500000", "DeathPenalty": "None", "AdminPassword": "secret", "bIsPvP": "True"}
    options.write_options(open_file(world / LEVEL).bytData, dicServer).write(tmp_path / OPTIONS)
    assert b"secret" not in open_file(tmp_path / OPTIONS).bytData
    dicBack = options.options_of(tmp_path).dicWorld
    assert (dicBack["ExpRate"], dicBack["DeathPenalty"], dicBack["bIsPvP"]) == ("3.500000", "None", "True")
    assert presets.import_file(tmp_path / OPTIONS)["ExpRate"] == "3.500000"


# Finding


def test_worlds_are_found(world: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Worlds of the game, in a folder and in a zip."""
    monkeypatch.setattr(sources, "steam_saves", lambda: [tmp_path / "game"])
    monkeypatch.setattr(xbox, "accounts", list)
    (objFound,) = sources.find()
    assert (objFound.enmPlace, objFound.strAccount, objFound.strWorldId) == (Place.STEAM, STEAM, WORLD_ID)
    assert objFound.strShown == "Snacks Local to Dedi Test"
    assert sources.from_path(world / LEVEL).pthFrom == world == sources.from_path(world.parent).pthFrom
    with zipfile.ZipFile(tmp_path / "w.zip", "w") as filArchive:
        for pthFile in world.rglob("*.sav"):
            filArchive.write(pthFile, f"{WORLD_ID}/{pthFile.relative_to(world).as_posix()}")
        filArchive.writestr(f"{WORLD_ID}/backup/world/2024/{LEVEL}", b"old")
        filArchive.writestr("../../evil.sav", b"no")
        filArchive.writestr(f"{WORLD_ID}/Players/../../evil.sav", b"no")
    objZip = sources.from_path(tmp_path / "w.zip")
    sources.fetch(objZip, tmp_path / "out")
    assert contents(tmp_path / "out") == contents(world)
    assert not list(tmp_path.rglob("evil*"))
    with pytest.raises(SaveError, match="no world"):
        (tmp_path / "empty").mkdir()
        sources.from_path(tmp_path / "empty")


def xbox_account(pthFolder: Path) -> Path:
    """An empty account of the Xbox app."""
    pthAccount = pthFolder / ("0009" * 4 + "_" + "0" * 32)
    pthAccount.mkdir(parents=True)
    objIndex = xbox.Index(pthAccount, "", "PocketpairInc.Palworld_ad4psfrxyesvt!App", strId="id")
    (pthAccount / xbox.INDEX).write_bytes(objIndex.written())
    return pthAccount


def test_xbox_and_back(world: Path, tmp_path: Path) -> None:
    """A world goes into the Xbox app's own kind of folder and comes out the same."""
    pthAccount = xbox_account(tmp_path / "wgs")
    xbox.put_in(xbox.read_index(pthAccount), world, WORLD_ID)
    objIndex = xbox.read_index(pthAccount)
    assert list(xbox.worlds(objIndex)) == [WORLD_ID]
    xbox.take_out(objIndex, WORLD_ID, tmp_path / "out")
    assert contents(tmp_path / "out") == contents(world)
    with pytest.raises(SaveError, match="already"):
        xbox.put_in(objIndex, world, WORLD_ID)
    (pthAccount / xbox.INDEX).write_bytes(b"\x0e\0\0\0\xff\xff")
    with pytest.raises(SaveError, match="damaged"):
        xbox.read_index(pthAccount)


# Checking and repairing


def test_a_good_world_is_left_alone(world: Path) -> None:
    """A check of a whole world finds nothing."""
    objResult = check.check_world(world)
    assert (objResult.blnGood, objResult.blnFixable, objResult.lstFindings) == (True, False, [])
    assert not check.check_world(world, blnServer=True).blnGood  # Its co-op rules would win over the server's.


def test_damage_is_found_and_repaired(world: Path) -> None:
    """Each kind of damage has a repair of its own, and what is lost comes from the newest good copy."""
    pthCopy = world / "backup" / "world" / "2026.12.01-10.00.00"
    shutil.copytree(WORLDS / "small", pthCopy)
    dicWhole = contents(WORLDS / "small")
    pthPlayer = world / "Players" / f"{HOST_ID}.sav"
    bytLevel = (world / LEVEL).read_bytes()
    (world / LEVEL).write_bytes(b"\0" * 12 + bytLevel[12:])
    pthPlayer.write_bytes(pthPlayer.read_bytes()[:900])
    (world / META).unlink()
    objResult = check.check_world(world)
    dicFixes = {objOne.strFile: objOne.enmFix for objOne in objResult.lstFindings}
    assert (dicFixes[LEVEL], dicFixes[f"Players/{HOST_ID}.sav"], dicFixes[META]) == (
        check.Fix.BEGINNING,
        check.Fix.COPY,
        check.Fix.LABEL,
    )
    lstDone = check.repair_world(world, objResult, check.copies(world))
    assert len(lstDone) == 3
    shutil.rmtree(world / "backup")
    dicAfter = contents(world)
    assert {strFile for strFile in dicWhole if dicWhole[strFile] != dicAfter[strFile]} <= {META}
    assert check.check_world(world).blnGood


def test_a_lost_world_without_a_copy(world: Path) -> None:
    """Without any copy, the app says so and does not pretend."""
    (world / LEVEL).write_bytes(b"")
    with pytest.raises(SaveError, match="no good copy"):
        check.repair_world(world, check.check_world(world), [])


# Text and back


def test_text_and_back(world: Path, tmp_path: Path) -> None:
    """Every save comes back from text byte for byte, and a typing mistake is named with its line."""
    for pthFile in world.rglob("*.sav"):
        objSave = open_file(pthFile)
        assert convert.from_text(convert.to_text(objSave)).bytData == objSave.bytData
    pthText = tmp_path / "level.json"
    convert.convert_file(world / META, pthText)
    pthText.write_text(pthText.read_text("utf-8").replace("Snacks Local to Dedi Test", "Renamed"), "utf-8")
    convert.convert_file(pthText, tmp_path / META)
    assert moves.world_name(tmp_path) == "Renamed"
    pthText.write_text(pthText.read_text("utf-8").replace('"version": 1,', '"version": 1'), "utf-8")
    with pytest.raises(SaveError, match="line"):
        convert.convert_file(pthText, tmp_path / "again.sav")
    pthText.write_text(json.dumps({"hello": 1}), "utf-8")
    with pytest.raises(SaveError, match="not made by this app"):
        convert.convert_file(pthText, tmp_path / "again.sav")


# As jobs of the app


def finished(bench: Bench, objTask) -> None:
    """Waits for a job and says why it failed."""
    assert objTask.objFinished.wait(60)
    assert not objTask.strProblem, objTask.strProblem


def test_a_co_op_world_moves_in_while_the_server_runs(bench: Bench, world: Path, tmp_path: Path) -> None:
    """The server only stops for the last step, loads the new world, and takes over its rules."""
    bench.up()
    objEngine = bench.objEngine
    objFound = sources.from_path(world)
    objOpened = objEngine.objWorlds.open(objFound)
    assert objOpened.objWorld.objHost.strName == "Deathsnacks"
    objTask = objEngine.objWorlds.move(
        objFound, Target(Place.SERVER), ON_SERVER, dicMore={"ServerName": '"Moved in"'}, blnRules=True
    )
    finished(bench, objTask)
    bench.ready()
    objLayout = objEngine.objLayout
    assert saves.active_world(objLayout) == WORLD_ID
    pthWorld = objLayout.worlds / WORLD_ID
    assert list(player_files(pthWorld)) == [ON_SERVER]
    dicSettings = objEngine.objWorld.raw()
    assert (dicSettings["PalEggDefaultHatchingTime"], dicSettings["ServerName"]) == ("2.000000", '"Moved in"')
    assert contents(world) == contents(WORLDS / "small")  # The world it came from is only read.
    assert not [pthOne for pthOne in objLayout.worlds.iterdir() if pthOne.name.startswith(".")]
    assert "The world is on the server" in bench.titles()
    # A character changes hands on the running server, and the world goes back to a game with the map from before.
    objHere = next(objOne for objOne in objEngine.objWorlds.find() if objOne.blnActive)
    finished(bench, objEngine.objWorlds.hand_over(objHere, {ON_SERVER: "B" * 32}))
    bench.ready()
    assert list(player_files(pthWorld)) == ["B" * 32]
    lstMade = backup.list_backups(objEngine.backup_folder)
    assert {objOne.strReason for objOne in lstMade} == {"import", "tools"}
    pthAccount = tmp_path / "other" / STEAM
    (pthAccount / WORLD_ID).mkdir(parents=True)
    shutil.copyfile(WORLDS / "small" / LOCAL, pthAccount / WORLD_ID / LOCAL)
    finished(bench, objEngine.objWorlds.move(objHere, Target(Place.STEAM, pthAccount), "B" * 32, strName="Home"))
    (pthNew,) = [pthOne for pthOne in pthAccount.iterdir() if pthOne.name != WORLD_ID]
    assert (moves.world_name(pthNew), look(pthNew).objHost.strName) == ("Home", "Deathsnacks")
    assert (pthNew / LOCAL).is_file()
    assert options.options_of(pthNew).dicWorld["PalEggDefaultHatchingTime"] == "2.000000"
    rules_file(objEngine, objEngine.objWorld.raw(), tmp_path / OPTIONS)
    assert options.options_of(tmp_path).dicWorld["PalEggDefaultHatchingTime"] == "2.000000"


def test_a_failed_job_changes_nothing(bench: Bench, world: Path) -> None:
    """A world that cannot be read never reaches the server."""
    (world / LEVEL).write_bytes((world / LEVEL).read_bytes()[:5000])
    lstBefore = sorted(pthOne.name for pthOne in bench.objEngine.objLayout.worlds.glob("*"))
    objTask = bench.objEngine.objWorlds.move(sources.from_path(world), Target(Place.SERVER), ON_SERVER)
    assert objTask.objFinished.wait(30)
    assert objTask.strProblem
    assert sorted(pthOne.name for pthOne in bench.objEngine.objLayout.worlds.glob("*")) == lstBefore


def test_xbox_as_a_target(bench: Bench, world: Path, tmp_path: Path) -> None:
    """The Xbox app's saves are copied away before a world is added to them."""
    pthAccount = xbox_account(tmp_path / "wgs")
    objTarget = Target(Place.XBOX, pthAccount)
    finished(bench, bench.objEngine.objWorlds.move(sources.from_path(world), objTarget, strName="From Steam"))
    assert list(xbox.worlds(xbox.read_index(pthAccount))) == [WORLD_ID]
    assert list((bench.objEngine.backup_folder / "Xbox app").glob(f"*/{xbox.INDEX}"))


def test_repair_as_a_job(bench: Bench, world: Path) -> None:
    """A world in a folder is repaired where it is, and a copy of the broken one is kept."""
    (world / META).unlink()
    (world / "notes.txt").write_text("mine")
    finished(bench, bench.objEngine.objWorlds.repair(sources.from_path(world)))
    assert (world / META).is_file()
    assert (world / "notes.txt").read_text() == "mine"
    assert list((bench.objEngine.backup_folder / "Other worlds").glob("*/notes.txt"))


def test_linked_accounts(bench: Bench, world: Path) -> None:
    """The character follows the account that joined last, at the next start."""
    objEngine = bench.objEngine
    finished(bench, objEngine.objWorlds.move(sources.from_path(world), Target(Place.SERVER), ON_SERVER))
    strOther = "C" * 32
    objEngine.objLinks.add("Snacks", Account(ON_SERVER, "Steam"), Account(strOther, "Xbox"))
    with pytest.raises(ValueError, match="already"):
        objEngine.objLinks.add("Again", Account(ON_SERVER, "Steam"), Account("D" * 32, "Xbox"))
    objEngine.objLinks._heard(type("Now", (), {"tupPlayers": (Player("Snacks", "gdk_1", strOther),)})())
    assert objEngine.objLinks.lstPlayers[0].strNext == strOther
    bench.up()
    pthWorld = objEngine.objLayout.worlds / WORLD_ID
    until(lambda: list(player_files(pthWorld)) == [strOther])
    assert objEngine.objLinks.lstPlayers[0].strHolder == strOther
    objAgain = type(objEngine.objLinks)(objEngine)
    assert (objAgain.lstPlayers[0].strHolder, objAgain.lstPlayers[0].strNext) == (strOther, "")
    objEngine.objLinks.remove(objEngine.objLinks.lstPlayers[0])
    assert not objEngine.objPaths.linked_players.exists()


def test_every_backup_has_a_reason(tmp_path: Path) -> None:
    """The list of backups knows every reason the app gives, and can name it."""
    for strReason in backup.REASONS:
        (tmp_path / f"palworld-20261227-120000-{strReason}.zip").write_bytes(b"")
    lstMade = backup.list_backups(tmp_path)
    assert {objOne.label for objOne in lstMade} == set(backup.REASONS.values())
    assert time.time() > 0
