"""What a rented server may use at most: memory, cores, disk space and backups."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest

from conftest import Bench, until
from xkpal.core import allowance, backup
from xkpal.core.process import LaunchError
from xkpal.core.settings import PlanLimits
from xkpal.core.tasks import Task


def reasons(objBench: Bench) -> list[str]:
    """Why each backup was made, the newest first."""
    return [objOne.strReason for objOne in backup.list_backups(objBench.objEngine.backup_folder)]


@pytest.fixture
def make(bench: Bench) -> Callable[[str], backup.Backup]:
    """Makes a backup of a world that is not running."""
    bench.up()
    bench.objEngine.stop_server()
    until(lambda: not bench.objEngine.busy)
    objEngine = bench.objEngine
    return lambda strReason: backup.create(objEngine.objLayout, objEngine.backup_folder, strReason, Task("Backup"))


def test_old_backups_go_but_never_the_wanted_ones(bench: Bench, make: Callable[[str], backup.Backup]) -> None:
    """Three are allowed: one that somebody asked for stays, and two newer ones of the app beside it."""
    for strReason in ("manual", "auto", "auto", "auto"):
        make(strReason)
    bench.objEngine.objAllowance.change(PlanLimits(intBackups=3))
    bench.objEngine.objAllowance.tidy()
    assert reasons(bench) == ["auto", "auto", "manual"]
    make("manual")
    make("manual")
    with pytest.raises(LaunchError, match="3 backups"):
        bench.objEngine.back_up()
    bench.objEngine.back_up("auto")
    until(lambda: not bench.objEngine.busy)
    # The newest one of the app always stays, or a plan full of wanted ones would leave no fresh copy.
    assert sorted(reasons(bench)) == ["auto"] + ["manual"] * 3


def test_the_disk_space_is_kept(bench: Bench, make: Callable[[str], backup.Backup], monkeypatch: pytest.MonkeyPatch) -> None:
    """The oldest backups make room. When that is not enough, it is said once, and no more can be made by hand."""
    objAllowance = bench.objEngine.objAllowance
    lstMade = [make("auto") for _ in range(4)]
    intAll = allowance.folder_size(bench.objEngine.objLayout.saved) + sum(objOne.intSize for objOne in lstMade)
    # A gigabyte is as small as this world here.
    monkeypatch.setattr(allowance, "GB", intAll - lstMade[0].intSize)
    bench.objEngine.settings.objServer.objPlan = PlanLimits(intDisk=1)
    objAllowance.measure()
    assert len(reasons(bench)) == 3 and objAllowance.intUsed <= allowance.GB
    monkeypatch.setattr(allowance, "GB", 10)
    for _ in range(2):
        objAllowance.measure()
    assert reasons(bench) == ["auto"] and bench.titles().count("The disk space is used up") == 1
    with pytest.raises(LaunchError, match="used up"):
        bench.objEngine.back_up()


def test_cores_and_memory(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """The plan only lowers what was chosen. Too much memory for too long means a restart."""
    objEngine = bench.objEngine
    objAllowance = objEngine.objAllowance
    assert [objAllowance.cores(intOne) for intOne in (0, 4)] == [0, 4]
    objEngine.settings.objServer.objPlan = PlanLimits(intMemory=2, intCores=3)
    assert [objAllowance.cores(intOne) for intOne in (0, 2, 4)] == [3, 2, 3]
    lstAsked: list[Any] = []
    monkeypatch.setattr(objEngine, "restart_server", lambda *varHow, **dicHow: lstAsked.append((varHow, dicHow)))
    dblNow = time.time()
    objBig = replace(objEngine.objSnapshot, dblStartedAt=dblNow, intMemory=3 * allowance.GB)
    for intMinute in range(9):
        objEngine.objSnapshot = objBig
        objAllowance.tick(dblNow + intMinute * 60)
    assert not lstAsked
    objEngine.objSnapshot = objBig
    objAllowance.tick(dblNow + 11 * 60)
    assert lstAsked == [((0,), {"strReason": "Memory limit reached"})]
