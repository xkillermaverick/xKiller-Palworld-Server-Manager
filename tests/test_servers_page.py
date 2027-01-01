"""The page with every server, and the part of Remote control that lets another manager connect."""

from __future__ import annotations

import json
from typing import Any

import pytest

from conftest import Bench, Pair, spin, until, words
from xkpal.core.events import Event
from xkpal.core.linked import moving, neighbours, turns
from xkpal.core.linked.code import read_code
from xkpal.core.linked.copying import Difference, Part
from xkpal.core.linked.line import Reach
from xkpal.core.linked.spare import Spare
from xkpal.core.parts.servers import Server
from xkpal.ui.forms import Choice

pytest.importorskip("PySide6")

RIGHTS = frozenset({"view", "power", "save", "update", "talk", "settings"})
STATE = {
    "state": "running",
    "words": "Running",
    "running": True,
    "link": "ready",
    "players": 3,
    "most": 32,
    "frames": 58,
    "memory": 6 * 1024**3,
}


def made_up(strId: str, strTitle: str, **dicMore: Any) -> Server:
    """A server that does not exist."""
    dicAll: dict[str, Any] = {
        "strWhere": "10.0.0.9:8480",
        "strGroup": "",
        "blnShares": False,
        "blnInvites": False,
        "blnThis": False,
        "blnHere": False,
        "enmReach": Reach.HERE,
        "strProblem": "",
        "dicState": STATE,
        "lstPlayers": [],
        "setRights": RIGHTS,
    } | dicMore
    return Server(strId=strId, strTitle=strTitle, **dicAll)


class Fleet:
    """Takes the place of the part that knows the servers. It writes down what it is asked to do."""

    def __init__(self) -> None:
        """Four servers, each in another condition."""
        self.objRound: turns.Round | None = None
        self.objSpare: Spare | None = None
        self.blnAlerts = False
        self.lstAsked: list[tuple[Any, ...]] = []
        self.lstServers = [
            made_up("here:", "Clan", blnThis=True, blnHere=True, strWhere="This window"),
            made_up("here:Hard", "Hard", blnHere=True, enmReach=Reach.CLOSED, dicState={}, setRights=frozenset()),
            made_up("a", "Events", strGroup="Basement", setRights=frozenset({"view"})),
            made_up("b", "Rental", strGroup="Basement", enmReach=Reach.AWAY, dicState={}, strProblem="It is gone."),
        ]

    @property
    def busy(self) -> bool:
        """Says if a job for several servers is going on."""
        return self.objRound is not None and not self.objRound.dblEnded

    def everyone(self) -> list[Server]:
        """All of them."""
        return self.lstServers

    def look_now(self) -> None:
        """Nothing to look for."""

    def begin(self, *varAsked: Any, **dicAsked: Any) -> None:
        """A job for several of them."""
        self.lstAsked.append((*varAsked, dicAsked))

    def rename(self, *varAsked: Any) -> None:
        """Another name."""
        self.lstAsked.append(("rename", *varAsked))

    def share(self, *varAsked: Any) -> None:
        """Shared bans."""
        self.lstAsked.append(("share", *varAsked))

    def move(self, *varAsked: Any) -> None:
        """A world goes to another server."""
        self.lstAsked.append(("move", *varAsked))

    def set_spare(self, strFrom: str, objSpare: Spare | None) -> None:
        """Who keeps a copy of it."""
        self.objSpare = objSpare
        self.lstAsked.append(("spare", strFrom, objSpare and (objSpare.strTo, objSpare.intHours, objSpare.intSilent)))

    @property
    def objBook(self) -> Fleet:
        """It is its own book."""
        return self

    def events(self, strFind: str = "") -> list[tuple[str, Event]]:
        """What happened on both of them."""
        lstAll = [("Home", Event("note", "A backup is done")), ("Attic", Event("server.crashed", "It fell over", "Why"))]
        return [tupOne for tupOne in lstAll if strFind in tupOne[1].strTitle]

    def alerts(self) -> bool:
        """Says if they are sent from here."""
        return self.blnAlerts

    def set_alerts(self, blnOn: bool) -> None:
        """Turns that on or off."""
        self.blnAlerts = blnOn

    def spare_of(self, _strId: str) -> Spare | None:
        """What was chosen before."""
        return self.objSpare

    def differences(self, _strFrom: str, strTo: str, _setParts: set[Part]) -> list[Difference]:
        """One setting is different."""
        return [Difference("ExpRate", "Experience", 3.0, 1.0)] if strTo == "a" else []

    def copy(self, *varAsked: Any) -> str:
        """Copies it."""
        self.lstAsked.append(("copy", *varAsked))
        return "Done"


@pytest.fixture
def fleet(bench: Bench, window: Any, monkeypatch: pytest.MonkeyPatch) -> Fleet:
    """The page over made-up servers."""
    objFleet = Fleet()
    fncGet = bench.objEngine.objFeatures.get
    monkeypatch.setattr(bench.objEngine.objFeatures, "get", lambda strId: objFleet if strId == "servers" else fncGet(strId))
    window.open("servers")
    return objFleet


def test_while_it_is_off(bench: Bench, window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Then it only opens the windows on this computer, as the settings page did before."""
    lstOpened: list[str] = []
    monkeypatch.setattr(neighbours, "here", lambda: ["", "Hard"])
    monkeypatch.setattr(neighbours, "open_window", lstOpened.append)
    window.open("servers")
    frmPage = window.page
    assert not frmPage.wgtTools.isVisible()
    assert not frmPage.dorLink.isVisible()
    from PySide6.QtWidgets import QPushButton

    btnThis, btnHard = [btnOne for btnOne in frmPage.findChildren(QPushButton) if btnOne.text() == "Open"]
    assert not btnThis.isEnabled()
    btnHard.click()
    assert lstOpened == ["Hard"]
    assert bench.objEngine.objFeatures.get("servers") is None


def test_every_server_says_how_it_is(fleet: Fleet, window: Any) -> None:
    """Numbers only where there are some, the problem in words, and no way in where there is none."""
    dicLines = window.page._dicLines
    assert list(dicLines) == ["here:", "here:Hard", "a", "b"]
    assert "3 of 32" in words(dicLines["here:"])
    assert "Running." in words(dicLines["here:"])
    assert "window is closed" in words(dicLines["here:Hard"])
    assert "It is gone." in words(dicLines["b"])
    assert "players" not in words(dicLines["b"])
    assert [wgtLine.btnOpen.isEnabled() for wgtLine in dicLines.values()] == [False, True, True, False]
    assert "Basement" in words(window.page)
    # The lines stay the same ones when only something about a server is new.
    fleet.lstServers[0] = made_up("here:", "Clan", blnThis=True, blnHere=True, dicState=STATE | {"players": 4})
    window.page.refresh()
    assert window.page._dicLines["here:"] is dicLines["here:"]
    assert "4 of 32" in words(dicLines["here:"])


def test_a_job_for_those_that_are_picked(fleet: Fleet, window: Any, answers: list[Any]) -> None:
    """The buttons appear when something is picked, and the round is asked for as it was chosen."""
    from PySide6.QtWidgets import QComboBox

    frmPage = window.page
    assert not any(btnOne.isVisible() for btnOne in frmPage.lstTools)
    frmPage._dicLines["here:"].chkPicked.click()
    frmPage._pick_group(["a", "b"])
    assert frmPage._picked() == ["a", "b"]
    frmPage.chkAll.click()
    assert "4 selected" in frmPage.lblPicked.text()

    def choose(objDialog: Any) -> bool:
        """Two at a time, five minutes after a warning."""
        cboWarn, cboPace = objDialog.findChildren(QComboBox)
        cboWarn.setCurrentIndex(cboWarn.findData(5))
        cboPace.setCurrentIndex(cboPace.findData(2))
        return True

    answers.append(choose)
    frmPage._begin("restart", frmPage._picked())
    assert fleet.lstAsked == [
        ("restart", ["here:", "here:Hard", "a", "b"], {"minutes": 5}, 2, {"blnStop": True, "intWatch": 0, "blnBack": True})
    ]
    answers.append(lambda _objDialog: False)
    frmPage._begin("stop", ["a"])
    assert len(fleet.lstAsked) == 1


def test_an_update_can_be_tried_on_one_first(fleet: Fleet, window: Any, answers: list[Any]) -> None:
    window.open("servers")

    def first(frmAsk: Any) -> bool:
        """Chooses the third server and half an hour."""
        cboFirst, cboWatch, _cboPace = frmAsk.findChildren(Choice)
        assert cboWatch.isHidden()
        cboFirst.setCurrentIndex(3)
        assert not cboWatch.isHidden()
        cboWatch.setCurrentIndex(1)
        return True

    answers.extend([lambda _frmAsk: True, first])
    window.page._begin("update", ["here:", "a", "b"])
    window.page._begin("update", ["here:", "a", "b"])
    dicUsual = {"blnStop": True, "blnBack": True}
    assert fleet.lstAsked[0] == ("update", ["here:", "a", "b"], {}, 1, dicUsual | {"intWatch": 0})
    assert fleet.lstAsked[1] == ("update", ["b", "here:", "a"], {}, 1, dicUsual | {"intWatch": 30})


def test_a_round_is_shown(fleet: Fleet, window: Any) -> None:
    """Each line shows its own step. When it is over, the result can be put away."""
    lstTurns = [
        turns.Turn("here:", "Clan", turns.Step.DONE),
        turns.Turn("a", "Events", turns.Step.WORKING, "Waiting until it answers"),
    ]
    fleet.objRound = turns.Round(turns.BY_ID["restart"], lstTurns)
    window.page._pick_group(["a"])
    window.page.refresh()
    assert "Waiting until it answers." in words(window.page._dicLines["a"])
    assert "1 of 2 done" in window.page.lblRound.text()
    assert not window.page.lstTools[0].isEnabled()
    fleet.objRound.dblEnded = 5.0
    window.page.refresh()
    assert window.page.lstTools[0].isEnabled()
    window.page.btnRound.click()
    assert fleet.objRound is None
    assert not window.page.pnlRound.isVisible()


def test_what_the_menu_offers(fleet: Fleet, window: Any) -> None:
    """Only what makes sense now, and only what this manager may do there."""
    from PySide6.QtWidgets import QMenu

    def menu(strId: str) -> dict[str, bool]:
        """What can be chosen for a server."""
        window.page._menu(strId, window.page._dicLines[strId].btnMore)
        mnuMore = window.page.findChildren(QMenu)[-1]
        dicFound = {actOne.text(): actOne.isEnabled() for actOne in mnuMore.actions() if actOne.text()}
        mnuMore.setParent(None)
        mnuMore.close()
        return dicFound

    assert menu("here:")["Restart"]
    assert "Unlink" not in menu("here:")
    assert menu("here:Hard")["Start"]
    assert not menu("a")["Restart"]
    assert "Unlink" in menu("b")
    assert not menu("b")["Copy to other servers"]


def test_moving_and_a_spare_server(fleet: Fleet, window: Any, answers: list[Any]) -> None:
    """Only servers that can take a world are offered."""
    from PySide6.QtWidgets import QComboBox

    fleet.lstServers.append(made_up("c", "Attic", setRights=moving.RIGHTS))

    def choose(*tupWanted: str) -> Any:
        """Picks these words, one in each list."""

        def pick(objDialog: Any) -> bool:
            """Somebody at the window."""
            lstChoices = objDialog.findChildren(QComboBox)
            assert lstChoices[0].findText("Events") < 0
            for cboOne, strWanted in zip(lstChoices, tupWanted, strict=True):
                assert cboOne.findText(strWanted) >= 0, [cboOne.itemText(intAt) for intAt in range(cboOne.count())]
                cboOne.setCurrentText(strWanted)
            return True

        return pick

    answers.extend(
        (
            choose("Attic", "5 minutes before"),
            choose("Attic", "Every hour", "After 10 minutes"),
            choose("None", "Every hour", "After 10 minutes"),
        )
    )
    window.page._move("here:")
    window.page._spare("here:")
    window.page._spare("here:")
    assert fleet.lstAsked == [("move", "here:", "c", 5), ("spare", "here:", ("c", 1, 10)), ("spare", "here:", None)]


def test_the_events_of_all_servers(fleet: Fleet, window: Any) -> None:
    """One list with a search, and the switch for their alerts."""
    from xkpal.ui.allevents import AllEvents

    frmAll = AllEvents(window, fleet)
    spin(lambda: frmAll.tblEvents.objSorted.rowCount() == 2)
    frmAll.tblEvents.tblView.selectRow(1)
    assert "It fell over: Why" in words(frmAll)
    frmAll.txtFind.setText("backup")
    spin(lambda: frmAll.tblEvents.objSorted.rowCount() == 1)
    frmAll.chkAlerts.setChecked(True)
    assert fleet.blnAlerts
    frmAll.close()


def test_a_setup_file(fleet: Fleet, window: Any, tmp_path: Any, answers: list[Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """It is only written for somebody who accepts the agreement for these computers."""
    from PySide6.QtWidgets import QCheckBox, QFileDialog

    def accept(objDialog: Any) -> bool:
        """Ticks the last box."""
        assert not objDialog.btnGo.isEnabled()
        objDialog.findChildren(QCheckBox)[-1].setChecked(True)
        return objDialog.btnGo.isEnabled()

    answers.extend((accept, lambda _objDialog: True))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_lstMore: (str(tmp_path / "class.json"), ""))
    window.page._setup_file()
    spin(lambda: not answers)
    dicFile = json.loads((tmp_path / "class.json").read_text("utf-8"))
    assert dicFile["install"] and dicFile["name"] == "Palworld {computer}" and dicFile["world"]


def test_names_bans_and_settings(fleet: Fleet, window: Any, answers: list[Any]) -> None:
    """A new group, shared bans, and copied settings, which are shown before they are copied."""
    from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit

    def rename(objDialog: Any) -> bool:
        """Another name, in a group that does not exist yet."""
        cboGroup = objDialog.findChild(QComboBox)
        cboGroup.setCurrentIndex(cboGroup.count() - 1)
        txtName, txtGroup = objDialog.findChildren(QLineEdit)
        txtName.setText(" Boss fights ")
        txtGroup.setText("Attic")
        return True

    def tick(objDialog: Any) -> bool:
        """The first one that can be chosen."""
        objDialog.findChildren(QCheckBox)[0].setChecked(True)
        assert objDialog.btnGo.isEnabled()
        return True

    answers.append(rename)
    window.page._rename("a")
    answers.append(tick)
    window.page._share()
    assert fleet.lstAsked == [("rename", "a", "Boss fights", "Attic"), ("share", "here:", True)]
    fleet.lstServers[2] = made_up("a", "Events", strGroup="Basement")
    lstSeen: list[str] = []

    def choose(objDialog: Any) -> bool:
        """The mods as well, for the only server that may get them."""
        chkWorld, chkSpeed, chkMods, chkServer = objDialog.findChildren(QCheckBox)[:4]
        assert (chkWorld.isChecked(), chkSpeed.isChecked()) == (True, False)
        assert not objDialog.btnGo.isEnabled()
        chkMods.setChecked(True)
        chkServer.setChecked(True)
        assert objDialog.btnGo.isEnabled()
        return True

    answers.extend((choose, lambda objDialog: bool(lstSeen.append(words(objDialog)) or True)))
    window.page._copy("here:")
    spin(lambda: ("copy", "here:", ["a"], {Part.WORLD, Part.MODS}) in fleet.lstAsked)
    assert "1 becomes 3" in lstSeen[0]


def test_two_managers_through_the_windows(pair: Pair, window: Any, answers: list[Any]) -> None:
    """The code is made on one page and pasted on the other. A wrong one is explained in the question."""
    from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit

    window.open("servers")
    spin(lambda: window.page._dicLines)
    strCode = pair.code("moderator")

    def paste(objDialog: Any) -> bool:
        """First half of it, then all of it."""
        txtCode = objDialog.findChild(QLineEdit)
        txtCode.setText(strCode[:40])
        objDialog.btnGo.click()
        spin(lambda: objDialog.lblProblem.text())
        assert "not a complete link code" in objDialog.lblProblem.text()
        txtCode.setText(strCode)
        objDialog.btnGo.click()
        spin(objDialog.result)
        return True

    answers.append(paste)
    window.page._link()
    spin(lambda: len(window.page._dicLines) == 2)
    assert window.page.dorBans.isVisible()

    # The other half of it: the page of Remote control that shows a code.
    objOptions = pair.objNear.objEngine.settings.objSite
    objOptions.intPort, objOptions.strReach, objOptions.blnManagers = 1, "here", True
    answers.extend(
        (lambda _objDialog: True, lambda objDialog: bool(QApplication.clipboard().setText("") or show(objDialog)))
    )
    lstCodes: list[str] = []

    def show(objDialog: Any) -> bool:
        """Copies the code and closes the question without anybody using it."""
        objDialog.btnGo.click()
        assert QApplication.clipboard().text() == objDialog.findChild(QPlainTextEdit).toPlainText()
        lstCodes.append(QApplication.clipboard().text())
        return False

    from conftest import free_port

    objOptions.intPort = free_port()
    pair.objNear.enable("site")
    objFeatures = pair.objNear.objEngine.objFeatures
    until(lambda: (objSite := objFeatures.get("site")) and objSite.objServer and objSite.objServer.open)
    window.open("remote:own")
    window.page.pnlOwn.refresh()
    window.page.pnlOwn.pnlManagers._offer()
    assert read_code(lstCodes[0]).tupAddresses == (f"https://localhost:{objOptions.intPort}",)
    assert objFeatures.get("site").objHost.objManagers.offer is None


def test_linked_managers_are_looked_after(pair: Pair, window: Any, answers: list[Any]) -> None:
    """Another role, kept out, let in, and the end of a link, from the page that lists them."""
    assert window
    from xkpal.ui.managers import LinkedManagers

    pair.link("admin")
    objManagers = pair.host.objManagers
    lstNotes: list[str] = []

    class Around:
        """The part of the page around the list."""

        objBridge, frmWindow, objHost = window.objBridge, window, pair.host
        objOptions = pair.host.options

        @staticmethod
        def note(strTitle: str, _strDetail: str = "") -> None:
            """What would stand in the event log."""
            lstNotes.append(strTitle)

    pnlLinked = LinkedManagers(Around())  # type: ignore[arg-type]
    pnlLinked.show_managers()
    assert "Connected" in words(pnlLinked)
    objOne = objManagers.everyone()[0]
    pnlLinked._give(pair.host, objOne, "viewer")
    assert objManagers.everyone()[0].strRole == "viewer"
    pnlLinked._stop(pair.host, objOne)
    assert "Suspended" in words(pnlLinked)
    until(lambda: pair.far.enmReach is Reach.REFUSED)
    answers.append(lambda _objDialog: True)
    pnlLinked._remove(pair.host, objOne)
    assert not objManagers.everyone()
    assert len(lstNotes) == 3
