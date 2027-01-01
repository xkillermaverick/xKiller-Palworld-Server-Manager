"""Test runs: a new Palworld on a hidden copy of the server, before the real one gets it."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import psutil
import pytest

from conftest import Bench, until
from xkpal.core import report, versions
from xkpal.core.layout import COPY_FOLDER
from xkpal.core.modstore.keeper import Origin
from xkpal.core.steamcmd import SteamCmd
from xkpal.core.trial import Verdict, clear, flight

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="the stand-in server is made for Linux")

# What a stand-in for a mod or a version does to the server.
BREAK = """
import pathlib, sys
pthRoot = pathlib.Path.cwd()
setOn = {pthPak.stem for pthPak in (pthRoot / "Pal/Content/Paks").rglob("*.pak")}
if (pthRoot / "breaks.txt").exists():
    setBad = set((pthRoot / "breaks.txt").read_text().split())
    if setBad <= setOn:
        sys.exit(3)
"""


def record(pthFolder: Path, strBuild: str) -> None:
    """Writes a build into Steam's record in a folder."""
    from xkpal.core.layout import ServerLayout

    versions.write_record(ServerLayout(pthFolder, False), strBuild, strBuild)


@pytest.fixture
def tried(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> Bench:
    """A server with a world, and a newer version at Steam. ``breaks`` says which mods it does not run with."""
    monkeypatch.setattr(flight, "WATCHED", 1.0)
    monkeypatch.setattr(flight, "PATIENCE", 20.0)
    record(bench.pthRoot, "100")
    bench.lstInstalled, bench.lstHad = [], []

    def install(objWorker, _objSteam, _objTask, _fncLine) -> None:
        """What Steam would do in that folder. The new version cannot run with some mods."""
        pthRoot = objWorker.objLayout.pthRoot
        bench.lstInstalled.append(pthRoot)
        bench.lstHad.append(objWorker.objLayout.installed_build())
        record(pthRoot, "101")
        pthMain = pthRoot / "Pal" / "__main__.py"
        strText = pthMain.read_text()
        if "breaks.txt" not in strText:
            pthMain.write_text(
                strText.replace("from __future__ import annotations\n", f"from __future__ import annotations\n{BREAK}", 1)
            )

    monkeypatch.setattr(SteamCmd, "latest_build", lambda _objSteam, _objTask: "101")
    monkeypatch.setattr(type(bench.objEngine.objProcess), "install", install)
    bench.up()
    return bench


def add_mods(bench: Bench, *strNames: str) -> None:
    """Puts content mods into the real server."""
    pthPaks = bench.pthRoot / "Pal" / "Content" / "Paks"
    pthPaks.mkdir(parents=True, exist_ok=True)
    for strName in strNames:
        (pthPaks / f"{strName}.pak").write_bytes(b"pak")


def is_copy(lstCommand: list[str] | None) -> bool:
    """Says if a command starts the copy. The path of a program is remembered by psutil, even from before it was loaded."""
    return bool(lstCommand) and COPY_FOLDER in lstCommand[0]


def wait(bench: Bench) -> None:
    """Waits until nothing is done any more."""
    until(lambda: not bench.objEngine.busy, 90)


def test_a_good_version_is_tried_and_installed(tried: Bench, tmp_path: Path) -> None:
    """The real server keeps running while the copy is tried, and the copy leaves nothing behind."""
    objEngine = tried.objEngine
    objEngine.settings.objServerUpdate.blnTryFirst = True
    intReal = objEngine.objProcess.find().pid
    bytSettings = objEngine.objLayout.world_settings.read_bytes()
    objEngine.try_update()
    until(lambda: (tried.pthRoot / COPY_FOLDER / "Pal/Saved/SaveGames/0").is_dir(), 30)
    until(lambda: any(is_copy(prcOne.info["cmdline"]) for prcOne in psutil.process_iter(["cmdline"])), 30)
    assert objEngine.objProcess.find().pid == intReal
    assert objEngine.objSnapshot.running
    wait(tried)
    objVerdict = objEngine.verdict
    assert (objVerdict.blnGood, objVerdict.strBuild, objVerdict.intFps, objVerdict.strProblem) == (True, "101", 58, "")
    assert "Test passed" in tried.titles() and "Server updated" not in tried.titles()
    assert not (tried.pthRoot / COPY_FOLDER).exists()
    assert objEngine.objLayout.installed_build() == "100" and objEngine.objProcess.find().pid == intReal
    assert objEngine.objLayout.world_settings.read_bytes() == bytSettings
    # What the copy said goes into the report for helpers, because its own folder is gone.
    pthZip = report.save(objEngine, tmp_path / "report.zip")
    with zipfile.ZipFile(pthZip) as filZip:
        assert "update-test.log" in filZip.namelist()
    # The answer is still good a moment later, so the update does not need another test.
    objEngine.install_server()
    tried.ready()
    assert objEngine.objLayout.installed_build() == "101"
    assert tried.lstInstalled == [tried.pthRoot / COPY_FOLDER, tried.pthRoot]
    # What the test downloaded was put in place first, so Steam had nothing to send a second time.
    assert tried.lstHad == ["100", "101"] and versions.tested(objEngine.objLayout) is None


def test_the_mod_to_blame_is_found(tried: Bench) -> None:
    """Out of five mods the one that breaks is named, and the real server stays as it is."""
    objEngine = tried.objEngine
    add_mods(tried, "Alpha", "Bravo", "Charlie", "Delta", "Echo")
    (tried.pthRoot / "breaks.txt").write_text("Delta")
    objEngine.settings.objServerUpdate.blnTryFirst = True
    intReal = objEngine.objProcess.find().pid
    objEngine.install_server()
    wait(tried)
    objVerdict = objEngine.verdict
    assert (objVerdict.blnGood, objVerdict.strCulprit) == (False, "Delta")
    objLast = tried.lstEvents[-1]
    assert "It does not run with the mod Delta. Your server stays as it is." in objLast.strDetail
    assert objEngine.objLayout.installed_build() == "100" and objEngine.objProcess.find().pid == intReal
    assert {pthPak.name for pthPak in objEngine.objLayout.paks.glob("*")} == {
        f"{strName}.pak" for strName in ("Alpha", "Bravo", "Charlie", "Delta", "Echo")
    }
    # Nobody tries the same thing again by itself, until the mods are other ones.
    assert objEngine.refused("101") and not objEngine.refused("102")
    objEngine.objLayout.paks.joinpath("Delta.pak").unlink()
    assert not objEngine.refused("101")
    # The owner can want it anyway.
    objEngine.install_server(blnTry=False)
    tried.ready()
    assert objEngine.objLayout.installed_build() == "101"


def test_a_new_version_of_a_mod_is_tried_first(tried: Bench, tmp_path: Path) -> None:
    """One the server does not run with never gets to the real server. A good one does, and the list stays right."""
    objEngine = tried.objEngine

    def packed(strName: str) -> Path:
        """A content mod in a zip."""
        with zipfile.ZipFile(tmp_path / f"{strName}.zip", "w") as filMod:
            filMod.writestr(f"{strName}.pak", b"pak")
        return tmp_path / f"{strName}.zip"

    objEngine.add_mod(packed("Better1"), Origin("Better", strVersion="1"))
    (objKept,) = objEngine.objMods.kept(objEngine.objLayout)
    pthMain = tried.pthRoot / "Pal" / "__main__.py"
    strText = pthMain.read_text()
    pthMain.write_text(
        strText.replace("from __future__ import annotations\n", f"from __future__ import annotations\n{BREAK}", 1)
    )
    (tried.pthRoot / "breaks.txt").write_text("Better2")
    objEngine.settings.objModStore.blnTryFirst = True
    pthPaks, dblStarted = tried.pthRoot / "Pal/Content/Paks", objEngine.objSnapshot.dblStartedAt
    objTask = objEngine.renew_mod(packed("Better2"), Origin("Better", strVersion="2"), objKept.strId)
    assert objTask.objFinished.wait(90) and "the old one stays" in objTask.strProblem
    assert [pthPak.stem for pthPak in pthPaks.rglob("Better*.pak")] == ["Better1"]
    assert objEngine.objMods.kept(objEngine.objLayout) == [objKept] and objEngine.objSnapshot.dblStartedAt == dblStarted
    assert objEngine.verdict is None and not (tried.pthRoot / COPY_FOLDER).exists()
    objTask = objEngine.renew_mod(packed("Better3"), Origin("Better", strVersion="3"), objKept.strId)
    assert objTask.objFinished.wait(90) and not objTask.strProblem
    assert [pthPak.stem for pthPak in pthPaks.rglob("Better*.pak")] == ["Better3"]
    assert [objOne.strVersion for objOne in objEngine.objMods.kept(objEngine.objLayout)] == ["3"]


def test_two_mods_together_get_no_blame(tried: Bench) -> None:
    """When it takes both of them, none is named."""
    add_mods(tried, "Alpha", "Bravo")
    (tried.pthRoot / "breaks.txt").write_text("Alpha Bravo")
    tried.objEngine.try_update()
    wait(tried)
    objVerdict = tried.objEngine.verdict
    assert (objVerdict.blnGood, objVerdict.strCulprit) == (False, "")
    assert objVerdict.strProblem == "It closes right after starting."


def test_cancelling_and_power_cuts_leave_nothing(tried: Bench) -> None:
    """The copy ends with the job, and one that was left behind goes away at the next start."""
    objEngine = tried.objEngine
    objTask = objEngine.try_update()
    until(lambda: any(is_copy(prcOne.info["cmdline"]) for prcOne in psutil.process_iter(["cmdline"])), 30)
    objTask.cancel()
    wait(tried)
    assert not (tried.pthRoot / COPY_FOLDER).exists() and objEngine.verdict is None
    pthLeft = tried.pthRoot / COPY_FOLDER / "Pal/Binaries/Linux"
    pthLeft.mkdir(parents=True)
    os.link(tried.pthRoot / "Pal/Binaries/Linux/PalServer-Linux-Shipping", pthLeft / "PalServer-Linux-Shipping")
    (pthLeft / "pyvenv.cfg").write_text((tried.pthRoot / "Pal/Binaries/Linux/pyvenv.cfg").read_text())
    prcLeft = subprocess.Popen([pthLeft / "PalServer-Linux-Shipping", "-c", "import time; time.sleep(60)"])
    clear(objEngine.objLayout)
    assert prcLeft.wait(5) is not None and not (tried.pthRoot / COPY_FOLDER).exists()
    assert objEngine.objSnapshot.running


def test_a_real_crash_comes_first(tried: Bench) -> None:
    """When the real server closes during a test, the test ends so that it can be started again."""
    objEngine = tried.objEngine
    objTask = objEngine.try_update()
    until(lambda: any(is_copy(prcOne.info["cmdline"]) for prcOne in psutil.process_iter(["cmdline"])), 30)
    objEngine.objProcess.find().kill()
    wait(tried)
    assert "closed during the test" in objTask.strProblem
    assert not (tried.pthRoot / COPY_FOLDER).exists() and objEngine.verdict is None


def test_no_room_and_no_memory(tried: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """A test that is not possible is no answer, and it does not let the update through."""
    objEngine = tried.objEngine
    objEngine.settings.objServerUpdate.blnTryFirst = True
    monkeypatch.setattr("shutil.disk_usage", lambda _pthPlace: type("Room", (), {"free": 300 * 1024**2})())
    objTask = objEngine.install_server()
    wait(tried)
    assert "not enough free space" in objTask.strProblem and objEngine.verdict is None
    monkeypatch.undo()
    monkeypatch.setattr(SteamCmd, "latest_build", lambda _objSteam, _objTask: "101")
    monkeypatch.setattr(psutil, "virtual_memory", lambda: type("Memory", (), {"available": 5, "total": 10, "percent": 50})())
    objTask = objEngine.try_update()
    wait(tried)
    assert "free memory" in objTask.strProblem
    assert objEngine.objLayout.installed_build() == "100"


def test_a_damaged_verdict_counts_as_none(tmp_path: Path) -> None:
    """Whatever is in the file, it never stops the app."""
    pthFile = tmp_path / "verdict.json"
    for varText in ("", "[]", "{}", json.dumps({"dblAt": "x"}), "{"):
        pthFile.write_text(varText)
        assert Verdict.read(pthFile) is None
    objVerdict = Verdict(time.time(), "101", "abc", True, "v1", 3.5, 60)
    objVerdict.keep(pthFile)
    assert Verdict.read(pthFile) == objVerdict


def test_a_tested_version_that_is_not_the_newest_any_more_goes(tried: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Otherwise it would lie there for good, and an update would bring an old version."""
    objEngine = tried.objEngine
    objEngine.try_update()
    wait(tried)
    assert versions.tested(objEngine.objLayout).objVersion.strBuild == "101"
    monkeypatch.setattr(SteamCmd, "latest_build", lambda _objSteam, _objTask: "102")
    objEngine.install_server()
    tried.ready()
    assert tried.lstHad == ["100", "100"] and versions.tested(objEngine.objLayout) is None


def test_a_version_that_failed_is_not_kept(tried: Bench) -> None:
    """Nobody will install it."""
    (tried.pthRoot / "breaks.txt").write_text("")
    tried.objEngine.try_update()
    wait(tried)
    assert not tried.objEngine.verdict.blnGood and versions.tested(tried.objEngine.objLayout) is None
