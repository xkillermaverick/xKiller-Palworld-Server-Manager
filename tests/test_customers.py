"""Customers: what they see, what they can never reach, pausing, limits, and their friends."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from conftest import Pair, free_port, until
from test_site_server import PASSWORD, Browser
from xkpal.core import presets
from xkpal.core.access import Person
from xkpal.core.business.customers import CustomerError, Customers
from xkpal.core.engine import Held, running
from xkpal.core.parts import customers
from xkpal.core.settings import PlanLimits
from xkpal.core.site import acting
from xkpal.core.site.managers import Manager

OWN = "here:"


class Rented:
    """A website on the near manager, which looks after the far server as well."""

    def __init__(self, objPair: Pair) -> None:
        """Turns everything on and links the two."""
        self.objPair, self.objEngine = objPair, objPair.objNear.objEngine
        objPair.link("owner")
        objOptions = self.objEngine.settings.objSite
        objOptions.intPort, objOptions.strReach, objOptions.blnSecure = free_port(), "here", False
        objOptions.intPerMinute = 5000
        objPair.objNear.enable("site", "customers")
        until(lambda: self.server and self.server.open and self.server.intPort)
        until(lambda: self.objEngine.objFeatures.get("customers"))
        until(lambda: objPair.near.enmReach == "here" and objPair.near.dicState)
        self.host.objPeople.add("Boss", "owner", PASSWORD)
        self.strFar = objPair.far.strId

    @property
    def server(self) -> Any:
        """The web part of the near website."""
        objSite = self.objEngine.objFeatures.get("site")
        return objSite and objSite.objServer

    @property
    def host(self) -> Any:
        """The near website."""
        return self.objEngine.objFeatures.get("site").objHost

    def browser(self, strName: str) -> Browser:
        """A browser in which somebody is signed in."""
        objBrowser = Browser(self.server)
        assert objBrowser.sign_in(strName)[0] == 200
        assert objBrowser.ask("POST", "/api/prove", {"password": PASSWORD})[0] == 200
        return objBrowser

    def join(self, strInvite: str, strName: str) -> Browser:
        """Answers an invitation."""
        assert Browser(self.server).ask("POST", "/api/accept", {"invite": strInvite, "password": PASSWORD})[0] == 200
        return self.browser(strName)

    def customer(self, *lstServers: str, **dicMore: Any) -> tuple[str, Browser]:
        """A new customer who signed in."""
        dicPlan = {"lstServers": lstServers, "intPlayers": 16, "intPeople": 2} | dicMore
        objCustomer, strInvite = self.host.objDesk.take_on("Clan Wolf", **dicPlan)
        return objCustomer.strId, self.join(strInvite, "Clan Wolf")

    def at(self, strServer: str, strPath: str) -> str:
        """The address of something about a server."""
        return f"/at/{quote(strServer, safe='')}{strPath}"


@pytest.fixture
def rented(pair: Pair, monkeypatch: pytest.MonkeyPatch) -> Iterator[Rented]:
    """Two servers and a website for customers. Nobody has to wait for a paused server to close."""
    monkeypatch.setattr(running, "HOLD_SECONDS", 1)
    monkeypatch.setattr(customers, "_EVERY", 1.0)
    yield Rented(pair)


def test_the_server_keeps_to_the_limits_of_the_plan(rented: Rented) -> None:
    """The far server learns them, shows them, and loses them when nobody rents it. Its customer cannot change them."""
    strId, objBrowser = rented.customer(rented.strFar, intMemory=8, intCores=4, intDisk=20, intBackups=5000000)

    def far_plan() -> PlanLimits:
        """What the far server keeps to now."""
        return rented.objPair.objFar.objEngine.settings.objServer.objPlan

    until(lambda: far_plan() == PlanLimits(8, 4, 20, 5000))
    until(lambda: objBrowser.ask("GET", rented.at(rented.strFar, "/api/state"))[1].get("plan", {}).get("memory") == 8)
    assert objBrowser.ask("POST", rented.at(rented.strFar, "/api/allow"), {})[0] == 404
    assert rented.host.objDesk.rows()[0]["limits"] == {"memory": 8, "cores": 4, "disk": 20, "backups": 5000}
    rented.host.objDesk.change(strId, lstServers=[])
    until(lambda: far_plan() == PlanLimits())
    until(lambda: not rented.host.objDesk.book.limited())


def test_a_customer_only_sees_their_own_server(rented: Rented) -> None:
    """The far server is theirs. The near one, the accounts, the files and other customers do not exist for them."""
    rented.objPair.objFar.up()
    _strId, objBrowser = rented.customer(rented.strFar)
    dicMe = objBrowser.ask("GET", "/api/me")[1]
    assert [dicOne["id"] for dicOne in dicMe["servers"]] == [rented.strFar]
    assert dicMe["pages"] == [] and dicMe["rights"] == [] and dicMe["friends"] and dicMe["customer"]
    assert "world" in dicMe["servers"][0]["pages"] and "files" not in dicMe["servers"][0]["pages"]
    until(lambda: objBrowser.ask("GET", rented.at(rented.strFar, "/api/state"))[1].get("link") == "ready")
    for strPath in (
        "/api/state",
        "/api/settings",
        "/api/people",
        "/api/customers",
        "/api/files",
        "/api/events",
        "/api/backups",
    ):
        assert objBrowser.ask("GET", strPath)[0] in (403, 404), strPath
    for strPath in ("/api/people", "/api/files", "/api/me", "/api/customers", "/api/site", "/api/hello", "/api/hold"):
        assert objBrowser.ask("GET", rented.at(rented.strFar, strPath))[0] == 404, strPath
    assert objBrowser.ask("GET", rented.at(OWN, "/api/state"))[0] == 403
    assert objBrowser.ask("GET", rented.at("nonsense", "/api/state"))[0] == 403
    assert objBrowser.ask("POST", rented.at(rented.strFar, "/api/hold"), {"why": ""})[0] == 404
    intStatus, dicSaid = objBrowser.ask(
        "POST", rented.at(rented.strFar, "/api/act"), {"action": "say", "with": {"message": "Hello"}}
    )
    assert intStatus == 200, dicSaid
    # The far server's log says who it was, not only which manager.
    dicWish = {"values": {"DayTimeSpeedRate": 2}}
    assert objBrowser.ask("POST", rented.at(rented.strFar, "/api/settings"), dicWish)[0] == 200
    until(lambda: any("Clan Wolf" in objEvent.strBy for objEvent in rented.objPair.objFar.lstEvents))
    # What was typed into the console takes a right that customers do not have.
    dicCommand = {"action": "command", "with": {"line": "Info"}}
    assert objBrowser.ask("POST", rented.at(rented.strFar, "/api/act"), dicCommand)[0] in (400, 403)
    # Who signs in at the owner's manager is none of their business.
    lstEvents = objBrowser.ask("GET", rented.at(rented.strFar, "/api/events"))[1]
    assert lstEvents and not [dicOne for dicOne in lstEvents if dicOne["kind"] in ("person", "sign_in")]
    assert Browser(rented.server).ask("GET", rented.at(rented.strFar, "/api/state"))[0] == 401


def test_other_sites_cannot_use_a_customer(rented: Rented) -> None:
    """A question that another website sends with the customer's cookies is refused on the way as well."""
    _strId, objBrowser = rented.customer(rented.strFar)
    strPath, dicWith = rented.at(rented.strFar, "/api/act"), {"action": "save"}
    assert objBrowser.ask("POST", strPath, dicWith, Origin="https://evil.example")[0] == 403
    assert objBrowser.ask("POST", strPath, dicWith, X_Palworld_Site="")[0] == 403


def test_the_plan_limits_the_players(rented: Rented) -> None:
    """More players than the plan are refused, and lowered when they came another way."""
    strId, objBrowser = rented.customer(rented.strFar)
    strPath = rented.at(rented.strFar, "/api/settings")
    intStatus, dicSaid = objBrowser.ask("POST", strPath, {"values": {"ServerPlayerMaxNum": 20}})
    assert (intStatus, dicSaid["problem"]) == (409, "Your plan allows 16 players.")
    objFar = rented.objPair.objFar.objEngine

    def most() -> int:
        """The number in the far server's settings."""
        return int(float(objFar.objWorld.raw().get("ServerPlayerMaxNum", 32)))

    until(lambda: most() == 16)
    assert objBrowser.ask("POST", strPath, {"values": {"ServerPlayerMaxNum": 12}})[0] == 200
    assert most() == 12
    rented.host.objDesk.change(strId, intPlayers=8)
    until(lambda: most() == 8)


def test_a_preset_opens_no_more_places_than_the_plan(rented: Rented) -> None:
    """A set of settings and a single one are looked at like the page with the settings, planned ones too."""
    _strId, objBrowser = rented.customer(rented.strFar)
    presets.save(rented.objPair.objFar.objEngine.objPaths.presets, "Full house", {"ServerPlayerMaxNum": "32"})
    strAct, tupNo = rented.at(rented.strFar, "/api/act"), (409, {"problem": "Your plan allows 16 players."})
    for strAction, dicWith in (
        ("preset", {"name": "full house"}),
        ("setting", {"name": "ServerPlayerMaxNum", "value": "17"}),
    ):
        assert objBrowser.ask("POST", strAct, {"action": strAction, "with": dicWith}) == tupNo
    dicPlan = {"do": "preset", "text": "Full house", "when": "every"}
    assert objBrowser.ask("POST", rented.at(rented.strFar, "/api/timetable/save"), {"plan": dicPlan}) == tupNo
    dicFits = {"action": "setting", "with": {"name": "ServerPlayerMaxNum", "value": "16"}}
    assert objBrowser.ask("POST", strAct, dicFits)[0] == 200


def test_a_pause_stops_the_server_and_ends_again(rented: Rented) -> None:
    """Not paid: the server closes and nothing opens it, but the customer can still look. Paid: it is back."""
    objFar = rented.objPair.objFar
    objFar.up()
    strId, objBrowser = rented.customer(rented.strFar)
    rented.host.objDesk.change(strId, dblUntil=time.time() - 5)
    until(lambda: objFar.objEngine.settings.objServer.strHeld)
    until(lambda: objFar.objEngine.objSnapshot.enmState == "stopped" and not objFar.objEngine.busy, 90)
    with pytest.raises(Held):
        objFar.objEngine.start_server()
    dicServer = objBrowser.ask("GET", "/api/me")[1]["servers"][0]
    assert (dicServer["paused"], dicServer["rights"]) == ("The paid time is over.", ["save", "view", "world"])
    # How it ended was backed up, and that can be taken along. Nothing else can be done with it.
    lstCopies = objBrowser.ask("GET", rented.at(rented.strFar, "/api/backups"))[1]
    strCopy = next(dicOne["id"] for dicOne in lstCopies if dicOne["why"] == "When the server was paused")
    assert objBrowser.ask("GET", rented.at(rented.strFar, f"/api/backups/file?id={quote(strCopy)}"))[1][:2] == b"PK"
    assert objBrowser.ask("POST", rented.at(rented.strFar, "/api/backups/restore"), {"id": strCopy})[0] == 403
    assert objBrowser.ask("GET", rented.at(rented.strFar, "/api/state"))[1]["paused"] == "The paid time is over."
    assert objBrowser.ask("POST", rented.at(rented.strFar, "/api/act"), {"action": "start"})[0] == 403
    assert objBrowser.ask("GET", "/api/friends")[0] == 403
    # The owner can still open it, and it stays open.
    objFar.objEngine.hold("")
    objFar.ready()
    rented.objEngine.objFeatures.get("customers").look(time.time())
    assert not objFar.objEngine.settings.objServer.strHeld
    # A new reason counts again, and paying ends it.
    rented.host.objDesk.pause(strId, "Broken rules.")
    until(lambda: objFar.objEngine.settings.objServer.strHeld == "Broken rules.")
    until(lambda: objFar.objEngine.objSnapshot.enmState == "stopped" and not objFar.objEngine.busy, 90)
    rented.host.objDesk.change(strId, blnPaused=False, dblUntil=time.time() + 86400)
    objFar.ready()


def test_friends_never_get_more_than_the_customer(rented: Rented) -> None:
    """A friend with every right on paper still only has those of a customer, and cannot invite others."""
    strId, objBrowser = rented.customer(rented.strFar)
    intStatus, dicNew = objBrowser.ask("POST", "/api/friends/add", {"name": "Luna", "role": "admin"})
    assert intStatus == 200, dicNew
    # A role that would give no more than another one is not offered.
    assert [dicOne["id"] for dicOne in objBrowser.ask("GET", "/api/friends")[1]["roles"]] == ["viewer", "moderator", "admin"]
    objFriend = rented.join(dicNew["invite"], "Luna")
    rented.host.objPeople.set_role(
        next(objOne.strId for objOne in rented.host.objPeople.everyone() if objOne.strName == "Luna"), "owner"
    )
    dicMe = objFriend.ask("GET", "/api/me")[1]
    dicOwner = objBrowser.ask("GET", "/api/me")[1]
    assert dicMe["servers"][0]["rights"] == dicOwner["servers"][0]["rights"]
    assert "people" not in dicMe["servers"][0]["rights"] and not dicMe["friends"]
    assert objFriend.ask("GET", "/api/friends")[0] == 403
    assert objFriend.ask("GET", "/api/people")[0] == 403
    assert objBrowser.ask("POST", "/api/friends/add", {"name": "Hacker", "role": "customer"})[0] == 400
    assert objBrowser.ask("POST", "/api/friends/add", {"name": "Second", "role": "viewer"})[0] == 200
    assert objBrowser.ask("POST", "/api/friends/add", {"name": "Third", "role": "viewer"})[0] == 400
    # Other accounts cannot be touched, not even with their ID.
    strBoss = next(objOne.strId for objOne in rented.host.objPeople.everyone() if objOne.strName == "Boss")
    strSelf = next(objOne.strId for objOne in rented.host.objPeople.everyone() if objOne.strName == "Clan Wolf")
    for strWho in (strBoss, strSelf):
        for strWhat in ("invite", "role", "stop", "remove"):
            assert objBrowser.ask("POST", f"/api/friends/{strWhat}", {"id": strWho, "role": "viewer"})[0] == 400
    objBoss = rented.browser("Boss")
    assert [dicOne["name"] for dicOne in objBoss.ask("GET", "/api/people")[1]["people"]] == ["Boss"]
    assert objBoss.ask("POST", "/api/people/remove", {"id": strSelf})[0] == 400
    # When the customer goes, the friends go as well.
    rented.host.objDesk.remove(strId)
    assert [objOne.strName for objOne in rented.host.objPeople.everyone()] == ["Boss"]
    assert objFriend.ask("GET", "/api/me")[0] == 401


def test_the_owner_manages_customers_on_the_page(rented: Rented) -> None:
    """Adding, changing, pausing and removing, and nobody else can."""
    rented.host.objPeople.add("Helper", "admin", PASSWORD)
    assert rented.browser("Helper").ask("GET", "/api/customers")[0] == 403
    objBoss = rented.browser("Boss")
    assert "customers" in objBoss.ask("GET", "/api/me")[1]["pages"]
    dicPlan = {"servers": [OWN], "players": 10, "people": 1, "until": 0}
    dicNew = objBoss.ask("POST", "/api/customers/add", {"name": "Fox", **dicPlan})[1]
    assert dicNew["invite"]
    # The same server cannot be rented twice, and a customer that could not be made leaves nothing behind.
    assert objBoss.ask("POST", "/api/customers/add", {"name": "Bear", **dicPlan})[0] == 409
    assert objBoss.ask("POST", "/api/customers/add", {"name": "Boss", **dicPlan, "servers": []})[0] == 400
    assert objBoss.ask("POST", "/api/customers/add", {"name": "Bear", **dicPlan, "servers": ["here:gone"]})[0] == 409
    dicAll = objBoss.ask("GET", "/api/customers")[1]
    assert [dicOne["name"] for dicOne in dicAll["customers"]] == ["Fox"]
    dicFox = dicAll["customers"][0]
    # The own server is rented now, so its customer sees it without a detour.
    objFox = rented.join(dicNew["invite"], "Fox")
    dicMe = objFox.ask("GET", "/api/me")[1]
    assert dicMe["servers"][0]["own"] and "world" in dicMe["pages"] and not {"people", "website"} & {*dicMe["pages"]}
    assert objFox.ask("GET", "/api/state")[0] == 200
    assert objFox.ask("POST", "/api/hold", {"why": ""})[0] == 400
    assert objBoss.ask("POST", "/api/customers/pause", {"id": dicFox["id"], "paused": True, "why": "Holiday"})[0] == 200
    until(lambda: rented.objEngine.settings.objServer.strHeld == "Holiday")
    assert objFox.ask("POST", "/api/act", {"action": "start"})[0] == 403
    assert objBoss.ask("POST", "/api/customers/remove", {"id": dicFox["id"]})[0] == 200
    until(lambda: not rented.objEngine.settings.objServer.strHeld)
    assert objFox.ask("GET", "/api/me")[0] == 401


def test_own_people_can_have_a_role_on_each_server(rented: Rented) -> None:
    """Without customers: a helper looks after the far server and only watches the main one."""
    objHelper, _strInvite = rented.host.objPeople.add("Helper", "viewer", PASSWORD)
    objBoss, objBrowser = rented.browser("Boss"), rented.browser("Helper")
    assert len(objBrowser.ask("GET", "/api/me")[1]["servers"]) == 1
    assert objBrowser.ask("GET", rented.at(rented.strFar, "/api/settings"))[0] == 403
    dicWith = {"id": objHelper.strId, "servers": {rented.strFar: "admin"}}
    assert objBoss.ask("POST", "/api/people/servers", dicWith)[0] == 400  # The boss has no role there either.
    objSelf = next(objOne for objOne in rented.host.objPeople.everyone() if objOne.strName == "Boss")
    rented.host.objPeople.set_servers(objSelf.strId, {rented.strFar: "owner"})
    assert objBoss.ask("POST", "/api/people/servers", dicWith)[0] == 200
    assert objBrowser.ask("GET", rented.at(rented.strFar, "/api/settings"))[0] == 200
    assert objBrowser.ask("GET", "/api/settings")[0] == 403
    assert objBoss.ask("POST", "/api/people/servers", {**dicWith, "servers": {"nonsense": "admin"}})[0] == 400


def test_a_note_can_only_take_rights_away() -> None:
    """A manager that writes more into its note than it may do gets nothing more."""
    objManager = Manager(strId="m", strName="Other", strRole="viewer")
    objActing = acting.read(objManager, acting.note("x", Person("Somebody", frozenset({"power", "view", "made-up"}), 5)))
    assert objActing is not None and objActing.setOnly == {"power", "view"} and objActing.intPlayers == 5
    assert acting.read(objManager, "nonsense") is None
    assert acting.read(objManager, "e30=") is None


def test_the_book(tmp_path: Path) -> None:
    """Names and servers belong to one customer, and a damaged file means nobody rents anything."""
    objBook = Customers(tmp_path / "customers.json")
    objFirst = objBook.add("One", ["a", "b"], strOrder="17")
    with pytest.raises(CustomerError):
        objBook.add("one")
    with pytest.raises(CustomerError):
        objBook.add("Two", ["b"])
    assert [objOne.strName for objOne in objBook.everyone()] == ["One"]
    assert objBook.ordered("17") == objFirst and objBook.ordered("") is None
    objBook.mark("a", "Why")
    assert Customers(tmp_path / "customers.json").held() == {"a": "Why"}
    (tmp_path / "customers.json").write_text("{")
    assert Customers(tmp_path / "customers.json").everyone() == []


def test_the_owner_sees_what_a_customer_sees(rented: Rented) -> None:
    """The same servers and pages, nothing that can be changed, nothing private, and a line in the event log."""
    strId, objCustomer = rented.customer(rented.strFar)
    objOwner = rented.browser("Boss")
    dicTheirs = objCustomer.ask("GET", "/api/me")[1]
    # A customer cannot do this with anybody.
    assert objCustomer.ask("POST", "/api/customers/look", {"id": strId})[0] == 403
    assert objOwner.ask("POST", "/api/customers/look", {"id": strId})[0] == 200
    dicMe = objOwner.ask("GET", "/api/me")[1]
    assert dicMe["looking"] and dicMe["name"] == "Clan Wolf" and not dicMe["friends"]
    assert [dicMe["servers"], dicMe["pages"]] == [dicTheirs["servers"], dicTheirs["pages"]]
    assert objOwner.ask("GET", rented.at(rented.strFar, "/api/state"))[0] == 200
    for strPath in (rented.at(rented.strFar, "/api/act"), "/api/me/password", "/api/customers/add", "/api/friends/add"):
        assert objOwner.ask("POST", strPath, {"action": "backup"})[0] in (403, 404), strPath
    assert objOwner.ask("GET", "/api/me/visits")[0] == 403
    assert objOwner.ask("GET", "/api/customers")[0] == 403
    # Only this browser shows it, and it ends at once.
    assert not rented.browser("Boss").ask("GET", "/api/me")[1]["looking"]
    assert objOwner.ask("POST", "/api/look/end", {})[0] == 200
    assert not objOwner.ask("GET", "/api/me")[1]["looking"] and objOwner.ask("GET", "/api/customers")[0] == 200
    assert "Looked at the control panel as Clan Wolf" in [objOne.strTitle for objOne in rented.objEngine.objHistory.recent()]


def test_a_view_ends_with_its_customer(rented: Rented) -> None:
    """When the customer goes, or the one who looks may not manage people any more, the own view is back."""
    strId, _objCustomer = rented.customer(rented.strFar)
    objOwner = rented.browser("Boss")
    assert objOwner.ask("POST", "/api/customers/look", {"id": strId})[0] == 200
    rented.host.objDesk.remove(strId)
    assert not objOwner.ask("GET", "/api/me")[1]["looking"]


def test_how_long_the_world_can_be_taken_along(rented: Rented) -> None:
    """For as many days as the owner wants, on both kinds of servers, and not for whoever was paused by hand."""
    strNear = rented.host.objShares.strOwn
    strId, objBrowser = rented.customer(strNear)
    objOwner, objDesk = rented.browser("Boss"), rented.host.objDesk

    def rights() -> list[str]:
        """What is left for the customer."""
        return objBrowser.ask("GET", "/api/me")[1]["servers"][0]["rights"]

    objDesk.change(strId, dblUntil=time.time() - 10 * 86400)
    assert rights() == ["save", "view", "world"]
    assert objBrowser.ask("GET", "/api/backups")[0] == 200
    for strPath in ("/api/backups/restore", "/api/act", "/api/settings"):
        assert objBrowser.ask("POST", strPath, {"id": "x"})[0] == 403, strPath
    # The account is still theirs.
    assert objBrowser.ask("POST", "/api/me/password", {"old": PASSWORD, "new": "another-long-password"})[0] == 200
    assert objOwner.ask("POST", "/api/customers/fetch", {"days": 7})[0] == 200
    assert rights() == ["view"] and objBrowser.ask("GET", "/api/backups")[0] == 403
    assert objOwner.ask("GET", "/api/customers")[1]["fetch"] == 7
    objDesk.change(strId, dblUntil=time.time() - 86400)
    assert rights() == ["save", "view", "world"]
    objDesk.pause(strId, "Broken rules.")
    assert rights() == ["view"]
