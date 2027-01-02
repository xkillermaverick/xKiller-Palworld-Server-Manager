"""The pages for servers of other games in the window: the list, adding one, and the window of one."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QApplication, QLineEdit, QMenu, QPushButton

from conftest import spin
from test_games_server import add_standin, games  # noqa: F401 - the fixture is used by its name
from xkpal.core.games import asking, catalog
from xkpal.core.games.profiles import Profile
from xkpal.core.games.server import OFF, ON
from xkpal.core.websites import copies
from xkpal.ui.addgame import AddGame, how
from xkpal.ui.gamewindow import GameWindow, tabs
from xkpal.ui.owngame import OwnGame


def _page(frmWindow: Any) -> Any:
    """The page, open."""
    frmWindow.open("games")
    return frmWindow.page


def test_the_list_starts_and_stops(games: Any, window: Any, tmp_path: Path) -> None:  # noqa: F811
    """A row for each server, with the button that fits."""
    frmGames = _page(window)
    assert frmGames.pnlServers.isVisibleTo(frmGames)
    objServer = add_standin(games, tmp_path / "mine")
    frmGames.refresh()
    wgtLine, btnPower = frmGames._dicLines[objServer.objOwn.strId]
    assert "Off" in wgtLine.lblHelp.text()
    btnPower.click()
    spin(lambda: objServer.strState == ON and objServer.objTask is None)
    frmGames.refresh()
    assert btnPower.text() == "Stop"
    assert "0 of 20 players" in wgtLine.lblHelp.text()
    btnPower.click()
    spin(lambda: objServer.strState == OFF and objServer.objTask is None)
    lstMenus = [btnOne.menu() for btnOne in frmGames.findChildren(QPushButton) if isinstance(btnOne.menu(), QMenu)]
    assert any("Remove" in [actOne.text() for actOne in mnuOne.actions()] for mnuOne in lstMenus)


def test_adding_one(games: Any, window: Any, answers: list, tmp_path: Path) -> None:  # noqa: F811
    """Only what this game needs is asked for, and its button waits for that."""
    frmGames = _page(window)

    def minecraft(frmAsk: AddGame) -> bool:
        """Finds it, and agrees to its rules."""
        assert not frmAsk.btnGo.isEnabled()
        frmAsk.txtSearch.setText("minecraft java")
        frmAsk.tblGames.tblView.selectRow(0)
        assert frmAsk.objGame.strId == "minecraft-java"
        assert frmAsk.wgtRules.isVisibleTo(frmAsk)
        assert not frmAsk.wgtAccount.isVisibleTo(frmAsk)
        assert not frmAsk.btnGo.isEnabled()
        frmAsk.chkRules.setChecked(True)
        assert frmAsk.btnGo.isEnabled()
        frmAsk.txtName.setText("For us")
        return True

    answers.append(minecraft)
    frmGames._add()
    (objServer,) = games.dicServers.values()
    assert objServer.objOwn.strName == "For us"
    spin(lambda: objServer.objTask is None)
    frmAsk = AddGame(window, games)
    objBring = next(objGame for objGame in catalog.all_games() if objGame.program and not objGame.installs)
    assert how(objBring) == "Manual"
    frmAsk.txtSearch.setText(objBring.strName)
    frmAsk.tblGames.tblView.selectRow(0)
    assert not frmAsk.btnGo.isEnabled()
    frmAsk.strFolder = str(tmp_path)
    frmAsk._show()
    assert frmAsk.btnGo.isEnabled()
    assert not frmAsk.wgtNeeds.isVisibleTo(frmAsk)
    frmAsk.txtSearch.setText("OpenCE")
    frmAsk.tblGames.tblView.selectRow(0)
    assert how(frmAsk.objGame) == "Automatic" and not frmAsk.wgtGet.isVisibleTo(frmAsk)
    assert catalog.of("halo-2-recomp").page == "https://github.com/dalves408/halo2-recomp/releases/latest"
    assert all(objGame.installs or objGame.page for objGame in catalog.all_games() if objGame.strId.startswith("halo"))
    assert frmAsk.wgtAbout.lblHelp.text().startswith("The first Halo, rebuilt")
    # It leaves no gap when more lines show up.
    frmAsk.show()
    frmAsk.txtSearch.setText("minecraft java")
    frmAsk.tblGames.tblView.selectRow(0)
    intHigh = frmAsk.height()
    QApplication.processEvents()
    assert abs(intHigh - frmAsk.layBody.heightForWidth(frmAsk.width())) < 3
    frmAsk.txtSearch.setText("OpenCE")
    frmAsk.tblGames.tblView.selectRow(0)
    assert frmAsk.wgtNeeds.isVisibleTo(frmAsk) and frmAsk.wgtNeeds.lblHelp.text().startswith("OpenCE, and")
    frmAsk.deleteLater()


def test_the_window_of_one(games: Any, window: Any, answers: list, tmp_path: Path) -> None:  # noqa: F811
    """Its console, its settings, its backups and its details."""
    objServer = add_standin(games, tmp_path / "mine")
    objServer.want(True)
    spin(lambda: objServer.strState == ON and objServer.objTask is None)
    frmOne = GameWindow(window, objServer)
    frmOne.show()
    frmOne.txtLine.setText("join Mia")
    frmOne._send()
    spin(lambda: objServer.names == ["Mia"])
    frmOne.refresh()
    assert "Mia joined the game" in frmOne.txtLog.toPlainText()
    lstTexts = [btnOne.text() for btnOne in frmOne.pnlPlayers.findChildren(QPushButton)]
    assert lstTexts == ["Kick", "Ban"]

    # What the game tells about somebody stands below the name, and the ranking has everybody who was here.
    spin(lambda: [objOne.strName for objOne in objServer.objLadder.best()] == ["Mia"])
    objServer.objNow = asking.Now(intPlayers=1, lstHere=[asking.Player("Mia", 12, 45, "Red")])
    objServer.objLadder.know("Mia", Profile("7", 7, 1240, strFrom="Xbox"))
    frmOne._show_players()
    assert frmOne._dicLines["Mia"].lblHelp.text() == "Red · 12 points · 45 ms · Xbox · In-game rank 7 · 1,240 hours"
    frmOne._open(tabs(objServer).index("Ranking"))
    assert frmOne.pnlRanking.tblAll.objModel.lstItems[0].strName == "Mia"
    answers.append(lambda _frmAsk: True)
    frmOne.pnlRanking._anew()
    assert not frmOne.pnlRanking.btnSave.isEnabled()

    frmSettings = frmOne.wgtStack.widget(1)
    objSetting = frmSettings.dicByKey["motd"]
    frmSettings._change(objSetting, 'Welcome "all"')
    assert frmSettings.unsaved
    answers.append(lambda _frmAsk: False)
    frmOne.accept()
    assert frmOne.isVisible(), "what is not saved is not lost"
    frmSettings._save()
    spin(lambda: not frmSettings.unsaved)
    assert 'motd=Welcome "all"' in (objServer.root / "server.properties").read_text("utf-8")

    frmOne._copy()
    spin(lambda: objServer.objTask is None and copies.all_in(objServer.kept))
    spin(lambda: "Restore" in [btnOne.text() for btnOne in frmOne.pnlCopies.findChildren(QPushButton)])

    objServer.objOwn.strRestartAt = "nonsense"
    frmOne._replan()
    assert objServer.objOwn.strRestartAt == ""
    frmOne._items(["https://steamcommunity.com/sharedfiles/filedetails/?id=123&x=", "456", "456", "words"])
    assert objServer.objOwn.lstItems == ["123", "456"]
    frmOne._world(str(tmp_path))
    assert objServer.objOwn.strWorld == ""
    frmOne.accept()
    assert not frmOne.isVisible()
    frmOne.deleteLater()


def test_buttons_for_the_game(games: Any, window: Any, tmp_path: Path) -> None:  # noqa: F811
    """Three buttons beside the line and the others in a menu. One that needs a name is only typed."""
    objServer = add_standin(games, tmp_path / "mine")
    frmOne = GameWindow(window, objServer)
    dicTexts = {btnOne.text(): btnOne for btnOne in frmOne.findChildren(QPushButton)}
    assert {"Make it day", "Make it night", "Clear weather", "More"} <= dicTexts.keys()
    dicMore = {actOne.text(): actOne for actOne in dicTexts["More"].menu().actions()}
    dicMore["Make admin"].trigger()
    assert frmOne.txtLine.text() == "op " and frmOne.txtLine.cursorPosition() == 3
    for objGame in catalog.all_games():
        for strName, strLine in objGame.actions:
            assert strName and strLine and strLine.count("{0}") == strLine.count("{"), objGame.strId


def test_the_list_of_bans(games: Any, window: Any, answers: list, tmp_path: Path) -> None:  # noqa: F811
    """Who, when and why, and the way back."""
    objServer = add_standin(games, tmp_path / "mine")
    objServer.want(True)
    spin(lambda: objServer.strState == ON and objServer.objTask is None)
    objServer.objRunner.press("join Mia")
    spin(lambda: objServer.names == ["Mia"])
    frmOne = GameWindow(window, objServer)
    frmOne.show()
    assert not frmOne.pnlBanned.isVisibleTo(frmOne)

    def reason(frmAsk: Any) -> bool:
        """Types why."""
        frmAsk.findChild(QLineEdit).setText("threw  things")
        return True

    answers.append(reason)
    frmOne._remove("ban", "Mia")
    spin(lambda: frmOne.pnlBanned.isVisibleTo(frmOne))
    assert [(strName, strWhy) for strName, _dblAt, strWhy in objServer.banned] == [("Mia", "threw things")]
    (btnBack,) = frmOne.pnlBanned.findChildren(QPushButton)
    btnBack.click()
    spin(lambda: not objServer.banned and not frmOne.pnlBanned.isVisibleTo(frmOne))


def test_a_game_of_ones_own(games: Any, window: Any, answers: list, tmp_path: Path) -> None:  # noqa: F811
    """It says what is missing, and what was typed can be changed later. A copy is in the menu of each server."""
    frmOwn = OwnGame(window, {})
    for strKey, strIs in (("name", "My game"), ("program", "../server.sh"), ("port", "27015")):
        frmOwn.dicFields[strKey].setText(strIs)
    frmOwn.accept()
    assert frmOwn.lblProblem.text().startswith("Type the program")
    frmOwn.dicFields["program"].setText("server.sh")
    frmOwn.accept()
    assert "its number at Steam" in frmOwn.lblProblem.text() and not frmOwn.result()
    frmOwn.strFolder = str(tmp_path / "own")
    frmOwn.accept()
    assert frmOwn.result() and frmOwn.facts == {"name": "My game", "program": "server.sh", "port": "27015"}
    (tmp_path / "own").mkdir()
    (tmp_path / "own" / "server.sh").touch()

    def fill(frmAsk: OwnGame) -> bool:
        """Types it all."""
        for strKey, strIs in frmOwn.facts.items():
            frmAsk.dicFields[strKey].setText(strIs)
        frmAsk.strFolder = frmOwn.strFolder
        return True

    def other(frmAsk: AddGame) -> bool:
        """Presses the button for a game that is not on the list."""
        answers.append(fill)
        frmAsk._other()
        return bool(frmAsk.dicOwn)

    answers.append(other)
    _page(window)._add()
    (objServer,) = games.dicServers.values()
    assert (objServer.objOwn.strName, objServer.port, objServer.there) == ("My game", 27015, True)
    frmOne = GameWindow(window, objServer, tabs(objServer).index("Details"))
    answers.append(lambda frmAsk: frmAsk.dicFields["line"].setText("-port {port}") or True)
    frmOne._explain()
    assert games.dicServers[objServer.objOwn.strId].objGame.line == "-port {{$Port}}"
