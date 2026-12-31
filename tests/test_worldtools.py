"""Checks the World tools page the way a person uses it, and that every list in the app can show its rows."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from conftest import Bench, until
from xkpal.core import catalog
from xkpal.core.doctor import Finding
from xkpal.core.worlds.links import Account
from xkpal.core.worlds.people import HOST_ID, LEVEL, look
from xkpal.core.worlds.sources import Place
from xkpal.core.worlds.steamid import player_id
from xkpal.core.worlds.tools import Target
from xkpal.ui import worldcare, worldsteps
from xkpal.ui.pages import PAGES
from xkpal.ui.pages.worldtools import GROUPS
from xkpal.ui.widgets import Table

WORLDS = Path(__file__).parent / "worlds"
STEAM = "76561198000000000"


@pytest.fixture
def game(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A computer with one game from Steam on it, and a co-op world in a folder."""
    pthAccount = tmp_path / "game" / STEAM
    pthAccount.mkdir(parents=True)
    monkeypatch.setattr(worldsteps, "targets", lambda: [Target(Place.STEAM, pthAccount)])
    shutil.copytree(WORLDS / "small", tmp_path / "folder" / "world")
    return tmp_path / "folder" / "world"


def wait(fncDone, dblMost: float = 40) -> None:
    """Lets the window work until something is true."""
    until(lambda: QTest.qWait(20) or fncDone(), dblMost)


def test_every_tool_opens_and_closes(bench: Bench, window) -> None:
    """Each line of the list opens its tool, and the button goes back."""
    bench.up()
    for _strTitle, tupJobs in GROUPS:
        for objJob in tupJobs:
            window.open(f"worldtools:{objJob.strId}")
            QTest.qWait(50)
            if objJob.strModule:
                assert window.page.lblTitle.text() == objJob.strTitle
                assert not window.page.lstGroups[0].isVisible()
                window.page.btnBack.click()
                assert window.page.wgtTool is None
                assert window.page.lstGroups[0].isVisible()


def test_a_world_moves_in_and_out(bench: Bench, window, game: Path) -> None:
    """A co-op world becomes the server's, a character changes hands, and the world goes back into a game."""
    bench.up()
    objWorlds = bench.objEngine.objWorlds
    window.open("worldtools:in")
    wgtTool = window.page.wgtTool
    assert not wgtTool.pnlGo.isVisible()
    wgtTool.wgtWorld.use(game)
    wait(lambda: wgtTool.wgtWorld.objOpened)
    assert wgtTool.pnlHost.isVisible()
    assert not wgtTool.btnGo.isEnabled()
    wgtTool.wgtAccount.txtId.setText("12345")
    assert "not a Steam ID" in wgtTool.wgtAccount.lblSaid.text()
    wgtTool.wgtAccount.txtId.setText(STEAM)
    wgtTool.txtName.setText("Maverick's world")
    wgtTool.numPlayers.setValue(8)
    wait(wgtTool.btnGo.isEnabled)
    wgtTool.btnGo.click()
    wait(wgtTool.wgtResult.isVisible, 60)
    assert not wgtTool.wgtSteps.isVisible()
    dicRaw = bench.objEngine.objWorld.raw()
    assert dicRaw["ServerPlayerMaxNum"] == "8"
    assert catalog.to_python(catalog.BY_KEY["ServerName"], dicRaw["ServerName"]) == "Maverick's world"
    bench.ready()
    objActive = next(objOne for objOne in objWorlds.find() if objOne.blnActive)
    assert look(objActive.pthFrom).find(player_id(STEAM)) is not None

    window.open("worldtools:give")
    wgtTool = window.page.wgtTool
    wait(lambda: wgtTool.wgtWorld.tblWorlds.objModel.lstItems)
    wgtTool.wgtWorld.tblWorlds.tblView.selectRow(0)
    while not wgtTool.wgtWorld.tblWorlds.current.blnActive:
        wgtTool.wgtWorld.tblWorlds.tblView.selectRow(1)
    wgtTool.wgtWorld.btnOpen.click()
    wait(lambda: wgtTool.wgtWorld.objOpened)
    wgtTool.tblPeople.tblView.selectRow(0)
    wgtTool.wgtTo.txtId.setText("76561198000000001")
    wait(wgtTool.btnGo.isEnabled)
    assert "The server restarts" in wgtTool.lblGo.text()
    wgtTool.btnGo.click()
    wait(wgtTool.wgtResult.isVisible, 60)
    bench.ready()
    assert look(objActive.pthFrom).find(player_id("76561198000000001")) is not None

    window.open("worldtools:out")
    wgtTool = window.page.wgtTool
    wait(lambda: wgtTool.wgtWorld.tblWorlds.objModel.lstItems)
    for intRow in range(len(wgtTool.wgtWorld.tblWorlds.objModel.lstItems)):
        wgtTool.wgtWorld.tblWorlds.tblView.selectRow(intRow)
        if wgtTool.wgtWorld.tblWorlds.current.blnActive:
            break
    wgtTool.wgtWorld.btnOpen.click()
    wait(lambda: wgtTool.wgtWorld.objOpened)
    wgtTool.tblPeople.tblView.selectRow(0)
    wgtTool.txtName.setText("Back home")
    wait(wgtTool.btnGo.isEnabled)
    wgtTool.btnGo.click()
    wait(wgtTool.wgtResult.isVisible, 60)
    pthWorld = objWorlds.objOutcome.pthWorld
    assert pthWorld.parent.name == STEAM
    objWorld = look(pthWorld)
    assert objWorld.strName == "Back home"
    assert objWorld.objHost.strId == HOST_ID


def test_a_damaged_world_is_repaired(bench: Bench, window, game: Path) -> None:
    """The check lists what is broken, and the button repairs it from a copy."""
    bench.up()
    pthCopy = game / "backup" / "world" / "2026.12.01-10.00.00"
    pthCopy.mkdir(parents=True)
    for pthFile in game.glob("*.sav"):
        shutil.copy2(pthFile, pthCopy)
    shutil.copytree(game / "Players", pthCopy / "Players")
    bytWhole = (game / LEVEL).read_bytes()
    (game / LEVEL).write_bytes(bytWhole[: len(bytWhole) // 2])
    window.open("worldtools:repair")
    wgtTool = window.page.wgtTool
    wgtTool.wgtWorld.use(game)
    wait(lambda: wgtTool.objResult)
    assert not wgtTool.objResult.blnGood
    wait(wgtTool.btnGo.isEnabled)
    wgtTool.btnGo.click()
    wait(wgtTool.wgtResult.isVisible, 60)
    assert look(game).lstPeople


def test_a_world_goes_back_from_the_window(bench: Bench, window, game: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """After a check the older copies are listed, and the chosen one replaces the world after a question."""
    bench.up()
    pthCopy = game / "backup" / "world" / "2026.12.01-10.00.00"
    pthCopy.mkdir(parents=True)
    for pthFile in game.glob("*.sav"):
        shutil.copy2(pthFile, pthCopy)
    shutil.copytree(game / "Players", pthCopy / "Players")
    window.open("worldtools:repair")
    wgtTool = window.page.wgtTool
    wgtTool.wgtWorld.use(game)
    wait(lambda: wgtTool.tblOlder.objModel.lstItems)
    assert wgtTool.objResult.blnGood and not wgtTool.pnlGo.isVisible()
    wgtTool.tblOlder.tblView.selectRow(0)
    monkeypatch.setattr(worldcare.Ask, "sure", lambda *_tupAny, **_dicAny: False)
    wgtTool.btnReplace.click()
    assert not wgtTool.busy
    monkeypatch.setattr(worldcare.Ask, "sure", lambda *_tupAny, **_dicAny: True)
    shutil.rmtree(game / "Players")
    wgtTool.btnReplace.click()
    wait(wgtTool.wgtResult.isVisible, 60)
    assert look(game).lstPeople and list((game / "Players").glob("*.sav"))


def test_two_accounts_are_linked(bench: Bench, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """Linking needs two different accounts, and the list shows whose turn it is."""
    bench.up()
    monkeypatch.setattr(worldcare.Ask, "words", lambda *_tupAny, **_dicAny: "Maverick")
    window.open("worldtools:linked")
    wgtTool = window.page.wgtTool
    wgtTool.wgtNow.txtId.setText(STEAM)
    wgtTool.wgtOther.txtId.setText(STEAM)
    assert not wgtTool.btnGo.isEnabled()
    wgtTool.wgtOther.txtId.setText("B" * 32)
    wait(wgtTool.btnGo.isEnabled)
    wgtTool.btnGo.click()
    objPlayer = bench.objEngine.objLinks.lstPlayers[0]
    assert objPlayer.account("B" * 32) is not None
    bench.objEngine.objLinks.plan(objPlayer, "B" * 32)
    wgtTool.refresh()
    assert objPlayer.strNext == "B" * 32
    assert isinstance(objPlayer.lstAccounts[0], Account)


def test_every_list_can_show_its_rows(bench: Bench, window, capfd: pytest.CaptureFixture[str]) -> None:
    """Opens every page with real rows in its lists and reads every cell, as text and for sorting."""
    bench.enable("player_log", "backups")
    bench.up()
    objTask = bench.objEngine.back_up()
    until(objTask.objFinished.is_set)
    assert not objTask.strProblem
    wait(lambda: window.objLatest.tupPlayers)
    setFilled = set()
    for objEntry in PAGES:
        if objEntry is None:
            continue
        window.open(objEntry.strId)
        if objEntry.strId in ("players", "backups"):
            wait(lambda: any(tblList.objModel.rowCount() for tblList in window.page.findChildren(Table)))
        QTest.qWait(50)
        for tblList in window.page.findChildren(Table):
            objModel = tblList.objModel
            for intRow in range(objModel.rowCount()):
                setFilled.add(objEntry.strId)
                for intColumn in range(objModel.columnCount()):
                    objCell = objModel.index(intRow, intColumn)
                    assert isinstance(objModel.data(objCell), str)
                    objModel.data(objCell, Qt.ItemDataRole.UserRole)
    assert {"players", "backups"} <= setFilled
    assert "Traceback" not in capfd.readouterr().err


def test_the_other_editor_is_installed_first(bench: Bench, window) -> None:
    """Its button says what it does: install it, open it, or stop the server for it."""
    window.open("worldtools:other")
    wgtTool = window.page.wgtTool
    assert wgtTool.btnGo.text() == "Install PalworldSaveTools"
    wgtTool.btnGo.click()
    assert window.strCurrent == "mods"


def test_a_fix_that_restarts_asks_first(bench: Bench, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """The question says how many players are online, also while nothing reads their names."""
    lstAsked: list[str] = []
    monkeypatch.setattr(
        worldcare.Ask, "sure", lambda _wgtOver, _strTitle, strText, *_lstRest: bool(lstAsked.append(strText))
    )
    bench.up()
    window.open("tuneup")
    wait(lambda: window.objLatest.here)
    assert window.objLatest.tupPlayers is None
    window.page._fix([Finding("own", "", "", pthWorld=bench.pthRoot)])
    assert lstAsked == ["This fix closes the server and starts it again. 1 player will be disconnected."]


def test_a_damaged_zip_still_gives_its_world(bench: Bench, window, game: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The end of a zip is missing. The app offers to save the rest, and goes on with the new zip."""
    bench.up()
    pthZip = Path(shutil.make_archive(str(game.parent / "friend"), "zip", game.parent, game.name))
    pthZip.write_bytes(pthZip.read_bytes()[:-40])
    lstAsked: list[str] = []
    monkeypatch.setattr(worldsteps.Ask, "sure", lambda _wgtOver, strTitle, *_varMore: not lstAsked.append(strTitle))
    window.open("worldtools:in")
    wgtTool = window.page.wgtTool
    wgtTool.wgtWorld.use(pthZip)
    wait(lambda: wgtTool.wgtWorld.objOpened)
    assert lstAsked == ["This zip is damaged"]
    assert wgtTool.wgtWorld.objOpened.objFound.pthFrom.name == "friend (1).zip"
