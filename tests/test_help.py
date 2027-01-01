"""The help desk: what it finds, who may repair it, and the questions for the owner."""

from __future__ import annotations

import time
from dataclasses import replace
from pathlib import Path

import pytest

from conftest import Bench, Pair, until
from test_customers import Rented
from test_site_server import Open
from xkpal.core import access, helpdesk
from xkpal.core.access import NotAllowed, Person, Role
from xkpal.core.detective import Case
from xkpal.core.events import Kind
from xkpal.core.metrics import Sample

OWNER = Person("The owner", frozenset(access.ALL))


def ids(objEngine) -> list[str]:
    """What is wrong now."""
    return [objOne.strId for objOne in helpdesk.look(objEngine)]


@pytest.fixture(autouse=True)
def strong(monkeypatch: pytest.MonkeyPatch) -> None:
    """The computer of the test has enough of everything, whatever it is."""
    monkeypatch.setattr(helpdesk, "FULL_MEMORY", 101.0)
    monkeypatch.setattr(helpdesk, "LITTLE_DISK", 0)


def test_a_server_that_is_off_is_started(bench: Bench) -> None:
    """The button does what the finding says, once, and only for who may."""
    objEngine = bench.objEngine
    assert ids(objEngine) == ["off"]
    with pytest.raises(NotAllowed):
        helpdesk.repair(objEngine, Person("A friend", frozenset({"view"})), "off")
    [objSeen] = helpdesk.for_person(helpdesk.look(objEngine), Person("A friend", frozenset({"view"})))
    assert objSeen.strTitle == "The server is not running" and not objSeen.strAction
    assert helpdesk.repair(objEngine, OWNER, "off")
    bench.ready()
    assert ids(objEngine) == []
    with pytest.raises(helpdesk.HelpError):
        helpdesk.repair(objEngine, OWNER, "off")
    # It runs, but has not answered for a long time.
    objNow = objEngine.objSnapshot
    objLost = replace(objNow, enmLink=type(objNow.enmLink).WAITING)
    for dblSilent, strWanted in ((10, "starting"), (999, "stuck")):
        objEngine.objSnapshot = replace(objLost, dblSilentSince=time.time() - dblSilent)
        assert ids(objEngine)[0] == strWanted
    objEngine.objSnapshot = replace(objNow, objMetrics=replace(objNow.objMetrics, intPlayers=32, intMaxPlayers=32))
    assert "full" in ids(objEngine)


def test_the_computer_and_the_last_crash_count(bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Slow, no room, no memory, and a crash that is not long ago."""
    objEngine = bench.objEngine
    bench.enable("crash_detective", "guests")
    until(lambda: objEngine.objFeatures.get("crash_detective"))
    bench.up()
    assert ids(objEngine) == ["invited"]
    dblNow = time.time()
    monkeypatch.setattr(
        objEngine.objMetrics, "samples", lambda: [Sample(dblNow - intOne, 50, 1, 3, 9) for intOne in range(5)]
    )
    monkeypatch.setattr(helpdesk, "FULL_MEMORY", 0.0)
    monkeypatch.setattr(helpdesk, "LITTLE_DISK", 1024**6)
    objBook = objEngine.objFeatures.get("crash_detective").objBook
    objBook.add(Case("a", dblNow - 2 * 86400, "mod", "An old one", ""))
    assert ids(objEngine) == ["invited", "slow", "memory", "disk"]
    objBook.add(Case("b", dblNow - 60, "mod", "A mod broke it", "It is too old.", lstSteps=[["Turn the mod off", "mods"]]))
    objCrash = next(objOne for objOne in helpdesk.look(objEngine) if objOne.strId == "crash")
    assert objCrash.lstSteps == ["Turn the mod off"]
    # Why it crashed is for people who may see the events.
    objLess = next(objOne for objOne in helpdesk.for_person([objCrash], Person("A friend", frozenset({"view"}))))
    assert objLess.strText == "" and "mod" not in objLess.strTitle and not objLess.lstSteps


def test_damaged_settings_are_put_right(bench: Bench) -> None:
    """A mistake has a button, advice does not count."""
    objEngine = bench.objEngine
    pthFile = objEngine.objLayout.world_settings
    pthFile.write_text(pthFile.read_text().replace("Difficulty=None", "Difficulty=None,ExpRate=banana"))
    strId = next(strOne for strOne in ids(objEngine) if strOne.startswith("setting "))
    assert helpdesk.repair(objEngine, OWNER, strId) == "Put right."
    assert "banana" not in pthFile.read_text() and strId not in ids(objEngine)


def test_only_what_is_left_becomes_a_question(bench: Bench, tmp_path: Path) -> None:
    """With the facts, for its own writer and for the owner, and with answers from both."""
    objOpened = Open(bench, tmp_path)
    bench.objEngine.settings.objAccess.lstRoles = [Role("viewer", "Watcher", ["view"])]
    objOwner, objFriend, objOther = (objOpened.browser(strRole) for strRole in ("owner", "viewer", "moderator"))
    assert objFriend.ask("GET", "/api/help/look")[1][0]["id"] == "off"
    assert objFriend.ask("POST", "/api/help/fix", {"id": "off"})[0] == 403
    assert objFriend.ask("POST", "/api/help/ask", {"words": "  "})[0] in (400, 409)
    assert objFriend.ask("POST", "/api/help/ask", {"words": "I cannot join"})[0] == 200
    until(lambda: any(objOne.strKind == Kind.QUESTION for objOne in bench.lstEvents))
    [dicMine] = objFriend.ask("GET", "/api/help")[1]["questions"]
    assert dicMine["found"][0][0] == "The server is not running" and dicMine["waiting"]
    # Nobody reads or answers the question of somebody else, except the owner.
    assert objOther.ask("GET", "/api/help")[1] == {"staff": False, "questions": []}
    assert objOther.ask("POST", "/api/help/say", {"id": dicMine["id"], "words": "Hm"})[0] in (400, 409)
    assert objOther.ask("POST", "/api/help/close", {"id": dicMine["id"]})[0] in (400, 409)
    dicAll = objOwner.ask("GET", "/api/help")[1]
    assert dicAll["staff"] and dicAll["questions"][0]["name"] == "The viewer"
    assert objOwner.ask("POST", "/api/help/say", {"id": dicMine["id"], "words": "It is on again"})[0] == 200
    [dicMine] = objFriend.ask("GET", "/api/help")[1]["questions"]
    assert not dicMine["waiting"] and dicMine["said"][1]["ours"]
    assert objFriend.ask("POST", "/api/help/close", {"id": dicMine["id"]})[0] == 200
    # All of it is still there after the app was opened again.
    [objKept] = helpdesk.HelpBook(bench.objEngine.objPaths.questions).of()
    assert objKept.blnClosed and [dicOne["text"] for dicOne in objKept.lstSaid] == ["I cannot join", "It is on again"]
    for _intOne in range(helpdesk.MOST_OPEN):
        assert objFriend.ask("POST", "/api/help/ask", {"words": "Again"})[0] == 200
    assert objFriend.ask("POST", "/api/help/ask", {"words": "Again"})[0] in (400, 409)


def test_the_list_never_gets_too_long(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Closed ones go first, the oldest of them before the others."""
    monkeypatch.setattr(helpdesk, "MOST_KEPT", 2)
    objBook = helpdesk.HelpBook(tmp_path / "questions.json")
    lstAsked = [objBook.ask(f"who{intOne}", "Ben", f"Question {intOne}", [], {}) for intOne in range(2)]
    objBook.close(lstAsked[1].strId, "")
    objBook.ask("who2", "Mia", "Question 2", [], {})
    assert {objOne.lstSaid[0]["text"] for objOne in objBook.of()} == {"Question 0", "Question 2"}


def test_a_customer_gets_help_for_a_server_on_another_computer(pair: Pair) -> None:
    """The page and the report work there as well, and the server keeps its own questions."""
    objRented = Rented(pair)
    _strId, objBrowser = objRented.customer(objRented.strFar)
    assert objBrowser.ask("GET", objRented.at(objRented.strFar, "/api/report"))[0] == 200
    assert objBrowser.ask("GET", objRented.at(objRented.strFar, "/api/help/look"))[1][0]["id"] == "off"
    assert objBrowser.ask("POST", objRented.at(objRented.strFar, "/api/help/ask"), {"words": "It is off"})[0] == 200
    assert not objBrowser.ask("GET", objRented.at(objRented.strFar, "/api/help"))[1]["staff"]
    objBoss = next(objOne for objOne in objRented.host.objPeople.everyone() if objOne.strName == "Boss")
    objBoss.dicServers = {objRented.strFar: "owner"}
    dicSeen = objRented.browser("Boss").ask("GET", objRented.at(objRented.strFar, "/api/help"))[1]
    assert dicSeen["staff"] and dicSeen["questions"][0]["said"][0]["text"] == "It is off"
