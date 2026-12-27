"""Tests what is recommended for a computer, and that using it can be undone."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from conftest import Bench, spin
from xkpal.core import disks, sizing
from xkpal.core.needs import GB, Need, NeedLog
from xkpal.core.sizing import Advice, Computer, Now, Wish
from xkpal.core.tuning import Speed

# A usual gaming computer, and one that somebody had left over.
STRONG = Computer(32.0, 8)
WEAK = Computer(8.0, 2)


def named(objFit: sizing.Fit) -> dict[str, Advice]:
    """The recommendations by their names."""
    return {objItem.strId: objItem for objItem in objFit.lstAdvice}


def test_a_strong_computer_only_gets_the_two_restarts() -> None:
    """Nothing about the world changes where there is no need for it."""
    objFit = sizing.look(STRONG, Wish(8), Now())
    assert objFit.state == "plenty"
    assert objFit.dblNeed == pytest.approx(6.4)
    assert objFit.intPeople == 32
    assert set(named(objFit)) == {"memory", "restarts"}
    dblLimit = named(objFit)["memory"].dblMemoryLimit
    assert objFit.dblBusy < dblLimit < objFit.dblRoom
    assert objFit.lstNotes == []


def test_a_small_computer_is_told_the_truth() -> None:
    """Too many people for the memory: fewer may join, and the limit never makes it restart all day."""
    objFit = sizing.look(WEAK, Wish(8), Now(blnMemoryGuard=True, dblMemoryLimit=4.0))
    assert objFit.state == "short"
    dicAdvice = named(objFit)
    assert dicAdvice["players"].dicWorld == {"ServerPlayerMaxNum": "5"}
    assert dicAdvice["memory"].dblMemoryLimit >= 6
    assert dicAdvice["distance"].dicWorld == {"ServerReplicatePawnCullDistance": "10000.000000"}
    # Once it was used, it is not recommended again and again.
    objDone = Now(blnMemoryGuard=True, dblMemoryLimit=dicAdvice["memory"].dblMemoryLimit)
    assert "memory" not in named(sizing.look(WEAK, Wish(8), objDone))
    assert [strTitle for strTitle, _ in objFit.lstNotes] == ["The processor", "The memory"]


def test_the_player_limit_goes_up_and_stays() -> None:
    """More people than may join now need a higher number. A number that suits is left alone."""
    assert named(sizing.look(STRONG, Wish(12), Now(intMost=8)))["players"].dicWorld == {"ServerPlayerMaxNum": "12"}
    assert "players" not in named(sizing.look(STRONG, Wish(12), Now(intMost=20)))
    # The memory of 16 GB holds about 21 people, so 32 are too many.
    objAdvice = named(sizing.look(Computer(16.0, 8), Wish(8), Now(intMost=32)))["players"]
    assert objAdvice.strBest == "21"
    assert "enough for about 21 people" in objAdvice.strWhy


def test_a_game_on_the_same_computer_takes_its_share() -> None:
    """Playing here leaves less for the server, and so do more servers."""
    dblAlone = STRONG.room(False, 1)
    assert STRONG.room(True, 1) == dblAlone - 8
    assert STRONG.room(False, 2) == dblAlone / 2
    dicAdvice = named(sizing.look(STRONG, Wish(4, True), Now(strPriority="high")))
    assert dicAdvice["priority"].dicStart == {"strPriority": "normal"}
    assert "priority" not in named(sizing.look(STRONG, Wish(4), Now(strPriority="high")))


def test_what_was_measured_wins() -> None:
    """After ten minutes of play the server's own numbers count, and one short visit does not."""
    lstNeeds = [Need(0, 500, 1.4, 1.6), Need(4, 100, 4.0, 5.0)]
    objFit = sizing.look(STRONG, Wish(4), Now(lstNeeds=lstNeeds))
    assert objFit.blnMeasured
    assert objFit.dblNeed == pytest.approx(4.0)
    assert not sizing.look(STRONG, Wish(4), Now(lstNeeds=[Need(4, 5, 4.0, 5.0)])).blnMeasured
    # The most it ever used counts, even when the rule says less.
    assert sizing.look(STRONG, Wish(4), Now(lstNeeds=[Need(4, 100, 4.0, 9.0)])).dblBusy == 9.0


def test_the_speed_follows_what_it_reached() -> None:
    """A number the server never reaches only costs power, and a brake is taken off."""
    assert "ticks" not in named(sizing.look(STRONG, Wish(), Now(intTickRate=120)))
    objSlow = Speed(120, 100, 70.0, 40.0, 5.0)
    assert named(sizing.look(STRONG, Wish(), Now(intTickRate=120, lstSpeeds=[objSlow])))["ticks"].dicSpeed == {
        "intTickRate": 0
    }
    assert "lag" in named(sizing.look(STRONG, Wish(), Now(intTickRate=30)))["ticks"].strWhy


def test_fewer_pals_come_with_a_warning() -> None:
    """The game deletes Pals above the limit, so this is never part of using everything."""
    objSlow = Speed(60, 100, 35.0, 90.0, 5.0)
    objAdvice = named(sizing.look(STRONG, Wish(), Now(intWorkers=50, intBases=12, lstSpeeds=[objSlow])))["workers"]
    assert objAdvice.strBest == "15"
    assert "deletes every Pal" in objAdvice.strCare
    assert "up to 600 Pals" in objAdvice.strWhy
    assert "workers" not in named(sizing.look(STRONG, Wish(), Now(intWorkers=15, lstSpeeds=[objSlow])))
    assert "workers" not in named(sizing.look(STRONG, Wish(), Now(intWorkers=50, intBases=2)))


def test_the_memory_is_remembered(tmp_path: Path) -> None:
    """The first minutes are left out, and damaged files are no trouble."""
    objLog = NeedLog(tmp_path / "needs.json")
    objLog.note(1000.0, 3, 4 * GB, 1100.0)
    assert objLog.rows() == []
    objLog.note(1000.0, 3, 4 * GB, 1300.0)
    objLog.note(1000.0, 3, 6 * GB, 1301.0)
    objLog.note(1000.0, 3, 6 * GB, 1315.0)
    objLog.keep()
    (objRow,) = NeedLog(tmp_path / "needs.json").rows()
    assert (objRow.intPlayers, objRow.intReadings, objRow.dblAverage, objRow.dblHighest) == (3, 2, 5.0, 6.0)
    (tmp_path / "needs.json").write_text('[{"players": 1}, 5, {"players": 1, "readings": 2, "average": "x"}]')
    assert NeedLog(tmp_path / "needs.json").rows() == []
    objLog.clear()
    assert not (tmp_path / "needs.json").exists()


def test_linux_says_what_disk_it_is(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The answer is beside the disk, not beside its partition. A disk that is only pretended says nothing."""
    pthPart = tmp_path / "sda" / "sda1"
    (tmp_path / "sda" / "queue").mkdir(parents=True)
    pthPart.mkdir()
    (tmp_path / "sda" / "queue" / "rotational").write_text("1\n")
    monkeypatch.setattr(disks.os, "major", lambda _intDevice: 8, raising=False)
    monkeypatch.setattr(disks.os, "minor", lambda _intDevice: 1, raising=False)
    pthLinks = tmp_path / "links"
    pthLinks.mkdir()
    try:
        (pthLinks / "8:1").symlink_to(pthPart, target_is_directory=True)
    except OSError:
        pytest.skip("This account may not make links.")
    assert disks._spins_on_linux(tmp_path, pthLinks) is True
    (tmp_path / "sda" / "device").mkdir()
    (tmp_path / "sda" / "device" / "vendor").write_text("QEMU")
    assert disks._spins_on_linux(tmp_path, pthLinks) is None


def test_any_folder_can_be_asked(tmp_path: Path) -> None:
    """On a real system there is an answer or none, but never a crash."""
    blnSpins = disks.spins(tmp_path)
    print("The disk of this computer turns:", blnSpins)
    assert blnSpins in (True, False, None)
    assert disks.spins(tmp_path / "nothing here") in (True, False, None)


def test_using_it_and_going_back(bench: Bench) -> None:
    """Every kind of setting is changed, and one click brings all of them back."""
    objEngine = bench.objEngine
    dicBefore = dict(objEngine.objWorld.raw())
    objFit = sizing.size_up(objEngine)
    assert objFit.dblRoom >= 0
    lstAdvice = [
        Advice("players", "", "", "", "", dicWorld={"ServerPlayerMaxNum": "9"}),
        Advice("ticks", "", "", "", "", dicSpeed={"intTickRate": 90}),
        Advice("priority", "", "", "", "", dicStart={"strPriority": "high"}),
        Advice("memory", "", "", "", "", dblMemoryLimit=17.0, dicFeatures={"memory_guard": True}),
    ]
    blnNow, objBefore = sizing.use(objEngine, lstAdvice)
    assert blnNow
    assert objEngine.objWorld.raw()["ServerPlayerMaxNum"] == "9"
    assert objEngine.objTuning.wanted().intTickRate == 90
    assert objEngine.settings.objServer.objLaunch.strPriority == "high"
    assert objEngine.settings.objMemory.dblLimitGb == 17.0
    assert objEngine.objFeatures.is_on("memory_guard")
    objNow = sizing.now(objEngine)
    assert (objNow.intMost, objNow.intTickRate, objNow.strPriority, objNow.dblMemoryLimit) == (9, 90, "high", 17.0)
    sizing.use(objEngine, [objBefore])
    assert objEngine.objWorld.raw() == dicBefore
    assert objEngine.objTuning.wanted().intTickRate == 0
    assert objEngine.settings.objServer.objLaunch.strPriority == "normal"
    assert objEngine.settings.objMemory.dblLimitGb == 12.0
    assert not objEngine.objFeatures.is_on("memory_guard")


def test_the_tab_shows_it_and_uses_it(window: object, monkeypatch: pytest.MonkeyPatch) -> None:
    """One button uses everything that cannot lose anything, and Undo takes it back."""
    monkeypatch.setattr(sizing, "this_computer", lambda _objEngine: STRONG)
    window.open("tuneup:This computer")
    pnlTab = window.page.pnlComputer
    spin(lambda: pnlTab._objFit is not None)
    assert "has room for 8 people" in pnlTab.wgtAnswer.lblTitle.text()
    assert "rules of thumb" in pnlTab.lblFrom.text()
    assert pnlTab.wgtAnswer.btnUse.isVisibleTo(pnlTab)
    pnlTab._use_all()
    spin(lambda: pnlTab._objBefore is not None)
    spin(lambda: not pnlTab._objFit.lstAdvice)
    assert window.objEngine.settings.dicFeatures["memory_guard"]
    assert window.objEngine.settings.dicFeatures["scheduled_restart"]
    pnlTab._undo()
    spin(lambda: len(pnlTab._objFit.lstAdvice) == 2)
    assert not window.objEngine.settings.dicFeatures["memory_guard"]
    assert not pnlTab.wgtAnswer.btnUndo.isVisibleTo(pnlTab)


def test_nothing_is_recommended_twice() -> None:
    """Whatever the computer: after using everything, the same advice does not come back."""
    for dblMemory in (4.0, 8.0, 12.0, 16.0, 24.0, 64.0):
        for intPeople in (1, 8, 32):
            for blnPlays in (True, False):
                objComputer, objWish, objNow = Computer(dblMemory, 2), Wish(intPeople, blnPlays), Now(intBases=20)
                for objItem in sizing.look(objComputer, objWish, objNow).lstAdvice:
                    objNow = replace(objNow, **_after(objItem))
                assert named(sizing.look(objComputer, objWish, objNow)) == {}


def _after(objItem: Advice) -> dict[str, object]:
    """What is set once a recommendation was used."""
    match objItem.strId:
        case "players":
            return {"intMost": int(objItem.dicWorld["ServerPlayerMaxNum"])}
        case "memory":
            return {"blnMemoryGuard": True, "dblMemoryLimit": objItem.dblMemoryLimit}
        case "distance":
            return {"dblDistance": float(objItem.dicWorld["ServerReplicatePawnCullDistance"])}
        case "workers":
            return {"intWorkers": int(objItem.dicWorld["BaseCampWorkerMaxNum"])}
        case "restarts":
            return {"blnRestarts": True}
    raise AssertionError(objItem.strId)
