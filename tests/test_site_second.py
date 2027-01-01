"""Checks that dangerous things wait for a second person, and that nobody can be both."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from conftest import Bench, Pair
from test_customers import Rented
from test_site_server import PASSWORD, Browser, Open
from xkpal.core.site.people import Member


@pytest.fixture
def opened(bench: Bench, tmp_path: Path) -> Open:
    """An open control panel."""
    return Open(bench, tmp_path)


def settle(objOpen: Open) -> None:
    """Makes every account old enough to agree."""
    for objOne in objOpen.host.objPeople.everyone():
        objOne.dblChanged = 0.0


def proved(objOpen: Open, strRole: str) -> Browser:
    """A browser that typed the password a moment ago."""
    objBrowser = objOpen.browser(strRole)
    assert objBrowser.ask("POST", "/api/prove", {"password": PASSWORD})[0] == 200
    return objBrowser


@pytest.fixture
def victim(opened: Open) -> Member:
    """An account somebody wants to remove, on a site that wants two people for it."""
    opened.host.options.blnSecond = True
    settle(opened)
    return next(objOne for objOne in opened.host.objPeople.everyone() if objOne.strRole == "viewer")


def there(objOpen: Open, objMember: Member) -> bool:
    """Says if an account is still there."""
    return any(objOne.strId == objMember.strId for objOne in objOpen.host.objPeople.everyone())


def test_a_second_person_has_to_agree(opened: Open, victim: Member) -> None:
    """The first one can do it once after that, and not before."""
    objFirst, objAdmin = proved(opened, "owner"), opened.host.objPeople.add("Another", "owner", PASSWORD)[0]
    objAdmin.dblChanged = 0.0
    dicWish = {"id": victim.strId}
    for _intTry in range(2):  # Asking twice does not put it there twice.
        assert objFirst.ask("POST", "/api/people/remove", dicWish)[1]["waits"]
    assert there(opened, victim)
    [dicMine] = objFirst.ask("GET", "/api/second")[1]
    assert dicMine["mine"] and dicMine["ask"] == {"path": "/api/people/remove", "with": dicWish}
    assert victim.strName in dicMine["what"]
    # Nobody agrees with themselves.
    assert objFirst.ask("POST", "/api/second", {"id": dicMine["id"], "yes": True})[0] == 400
    objOther = opened.browser()
    assert objOther.sign_in("Another")[0] == 200
    [dicTheirs] = objOther.ask("GET", "/api/second")[1]
    assert not dicTheirs["mine"] and dicTheirs["ask"] is None
    assert objOther.ask("POST", "/api/second", {"id": dicMine["id"], "yes": True})[0] == 200
    assert objOther.ask("GET", "/api/second")[1] == []
    assert objFirst.ask("GET", "/api/second")[1][0]["agreed"] == "Another"
    assert there(opened, victim)
    # What was agreed to counts for this one alone, and once.
    strOther = next(objOne.strId for objOne in opened.host.objPeople.everyone() if objOne.strRole == "moderator")
    assert objFirst.ask("POST", "/api/people/remove", {"id": strOther})[1]["waits"]
    assert "waits" not in objFirst.ask("POST", "/api/people/remove", dicWish)[1]
    assert not there(opened, victim)


def test_somebody_without_the_right_sees_nothing(opened: Open, victim: Member) -> None:
    """Only who could do the same may agree to it."""
    assert proved(opened, "owner").ask("POST", "/api/people/remove", {"id": victim.strId})[1]["waits"]
    objBrowser = proved(opened, "moderator")
    assert objBrowser.ask("GET", "/api/second")[1] == []
    strId = opened.host.objSecond._lstWaiting[0].strId
    assert objBrowser.ask("POST", "/api/second", {"id": strId, "yes": True})[0] in (400, 403)


def test_a_new_account_cannot_agree(opened: Open, victim: Member) -> None:
    """Otherwise somebody would invite themselves once more, or take over an old account with a new invitation."""
    objFirst = proved(opened, "owner")
    assert objFirst.ask("POST", "/api/people/remove", {"id": victim.strId})[1]["waits"]
    strId = opened.host.objSecond._lstWaiting[0].strId
    objNew = opened.host.objPeople.add("Another", "owner", PASSWORD)[0]
    objOther = opened.browser()
    assert objOther.sign_in("Another")[0] == 200
    assert objOther.ask("POST", "/api/second", {"id": strId, "yes": True})[0] == 400
    objNew.dblChanged = 0.0
    opened.host.objPeople.invite_again(objNew.strId)
    assert objNew.dblChanged > time.time() - 60
    objNew.dblChanged = 0.0
    opened.host.objPeople.set_role(objNew.strId, "owner")
    assert objNew.dblChanged > time.time() - 60


def test_it_can_be_refused_and_is_forgotten(opened: Open, victim: Member, monkeypatch: pytest.MonkeyPatch) -> None:
    """Refused, taken back or a day old: then it has to be asked for again."""
    objFirst, dicWish = proved(opened, "owner"), {"id": victim.strId}
    objFirst.ask("POST", "/api/people/remove", dicWish)
    strId = objFirst.ask("GET", "/api/second")[1][0]["id"]
    assert objFirst.ask("POST", "/api/second", {"id": strId, "yes": False})[0] == 200
    assert objFirst.ask("GET", "/api/second")[1] == []
    objFirst.ask("POST", "/api/people/remove", dicWish)
    opened.host.objSecond._lstWaiting[0].strAgreed = "Another"
    opened.host.objSecond._lstWaiting[0].dblAt -= 90000
    assert objFirst.ask("POST", "/api/people/remove", dicWish)[1]["waits"]
    assert there(opened, victim)


def test_without_the_switch_nothing_waits(opened: Open, victim: Member) -> None:
    """It is off until the owner wants it."""
    opened.host.options.blnSecond = False
    assert "waits" not in proved(opened, "owner").ask("POST", "/api/people/remove", {"id": victim.strId})[1]
    assert not there(opened, victim)


def test_a_server_on_another_computer(pair: Pair) -> None:
    """There too, and what was asked for still arrives whole after it was read here first."""
    objRented = Rented(pair)
    objOther = objRented.host.objPeople.add("Another", "viewer", PASSWORD)[0]
    objOther.dicServers, objOther.dblChanged = {objRented.strFar: "owner"}, 0.0
    objBoss = next(objOne for objOne in objRented.host.objPeople.everyone() if objOne.strName == "Boss")
    objBoss.dicServers = {objRented.strFar: "owner"}
    objRented.host.options.blnSecond = True
    objFirst, objSecond = objRented.browser("Boss"), objRented.browser("Another")
    strPath, dicWish = objRented.at(objRented.strFar, "/api/backups/restore"), {"id": "not-there.zip"}
    assert objFirst.ask("POST", strPath, dicWish)[1]["waits"]
    [dicOne] = objSecond.ask("GET", "/api/second")[1]
    assert dicOne["server"] == objRented.strFar and "not-there.zip" in dicOne["what"]
    assert objSecond.ask("POST", "/api/second", {"id": dicOne["id"], "yes": True})[0] == 200
    # The other server looked for this very backup.
    assert objFirst.ask("POST", strPath, dicWish) == (400, {"problem": "That backup is not there any more."})


def test_every_dangerous_route_asks_for_the_password_too() -> None:
    """A second person never replaces the password."""
    from xkpal.core.site.answers import routes

    lstDangerous = [objRoute for objRoute in routes() if objRoute.fncSecond is not None]
    assert {objRoute.strPath for objRoute in lstDangerous} == {
        "/api/backups/restore",
        "/api/customers/remove",
        "/api/files/empty",
        "/api/games/restore",
        "/api/people/remove",
        "/api/websites/restore",
    }
    assert all(objRoute.blnProof and objRoute.strRight for objRoute in lstDangerous)
