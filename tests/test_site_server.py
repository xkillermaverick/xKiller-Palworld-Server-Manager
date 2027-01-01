"""The control panel as a browser meets it: signing in, rights, files, uploads, news and everything it refuses."""

from __future__ import annotations

import contextlib
import gzip
import http.client
import io
import json
import threading
import time
import zipfile
from collections.abc import Iterator
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlencode

import pytest

from conftest import Bench, free_port, until
from xkpal.core import access, colors, saves
from xkpal.core.download import HeldBack
from xkpal.core.events import Kind
from xkpal.core.site import codes, connection, live, server, signing, uploads
from xkpal.core.site.people import SiteError
from xkpal.core.worlds.savefile import SaveFile

PASSWORD = "seven quiet lamps"


class Browser:
    """A small browser: it keeps cookies and sends what our page sends."""

    def __init__(self, objServer: server.Server) -> None:
        """Nobody is signed in."""
        self.objServer = objServer
        self.dicCookies: dict[str, str] = {}
        self.dicHeaders: dict[str, str] = {}

    def ask(self, strWay: str, strPath: str, varBody: Any = None, **dicMore: str) -> tuple[int, Any]:
        """Asks for something. Gives the status, and the answer as JSON or bytes."""
        objAnswer = self.whole(strWay, strPath, varBody, **dicMore)
        bytSaid = objAnswer.read()
        blnJson = "json" in (objAnswer.headers.get("Content-Type") or "")
        return objAnswer.status, json.loads(bytSaid) if blnJson else bytSaid

    def whole(self, strWay: str, strPath: str, varBody: Any = None, **dicMore: str) -> http.client.HTTPResponse:
        """Asks for something and gives the whole answer."""
        strHost = f"localhost:{self.objServer.intPort}"
        dicHeaders = {"Host": strHost, "User-Agent": "Mozilla/5.0 (Windows NT 10.0) Firefox/150.0"}
        if strWay != "GET":
            dicHeaders |= {"Origin": f"http://{strHost}", server.MARK: "1", "Sec-Fetch-Site": "same-origin"}
        if self.dicCookies:
            dicHeaders["Cookie"] = "; ".join(f"{strName}={strValue}" for strName, strValue in self.dicCookies.items())
        bytBody = varBody
        if isinstance(varBody, dict):
            bytBody, dicHeaders["Content-Type"] = json.dumps(varBody).encode(), "application/json"
        dicHeaders |= self.dicHeaders | {strName.replace("_", "-"): strValue for strName, strValue in dicMore.items()}
        objLink = http.client.HTTPConnection("127.0.0.1", self.objServer.intPort, timeout=20)
        objLink.request(
            strWay, strPath, bytBody, {strName: strValue for strName, strValue in dicHeaders.items() if strValue}
        )
        objAnswer = objLink.getresponse()
        for strLine in objAnswer.headers.get_all("Set-Cookie") or []:
            for strName, objPart in SimpleCookie(strLine).items():
                self.dicCookies[strName] = objPart.value
        return objAnswer

    def sign_in(self, strName: str, strPassword: str = PASSWORD, strCode: str = "") -> tuple[int, Any]:
        """Signs in."""
        return self.ask("POST", "/api/sign-in", {"name": strName, "password": strPassword, "code": strCode})


class Open:
    """An open site with one account for every role."""

    def __init__(self, objBench: Bench, pthFolder: Path) -> None:
        """Turns the feature on."""
        self.objBench, self.objEngine = objBench, objBench.objEngine
        self.pthFiles = pthFolder / "shared"
        self.pthFiles.mkdir()
        objOptions = self.objEngine.settings.objSite
        objOptions.intPort, objOptions.strReach, objOptions.blnSecure = free_port(), "here", False
        objOptions.strFolder = str(self.pthFiles)
        objOptions.blnLook = objOptions.blnUpload = objOptions.blnRemove = True
        objOptions.intPerMinute = 5000
        objBench.enable("site")
        until(lambda: self.part and self.server and self.server.open and self.server.intPort)
        for objRole in access.BUILT_IN:
            self.host.objPeople.add(f"The {objRole.strId}", objRole.strId, PASSWORD)

    @property
    def part(self):
        """The running feature."""
        return self.objEngine.objFeatures.get("site")

    @property
    def host(self):
        """The site without its web part."""
        return self.part.objHost

    @property
    def server(self) -> server.Server:
        """The web part."""
        return self.part.objServer

    def browser(self, strRole: str = "") -> Browser:
        """A browser, signed in with one of the lists when one is named."""
        objBrowser = Browser(self.server)
        if strRole:
            assert objBrowser.sign_in(f"The {strRole}")[0] == 200
        return objBrowser


@pytest.fixture
def opened(bench: Bench, tmp_path: Path) -> Iterator[Open]:
    """An open control panel."""
    yield Open(bench, tmp_path)


def test_a_visitor_learns_next_to_nothing(opened: Open) -> None:
    """Before signing in there is only the name of the site, and nothing else answers."""
    objBrowser = opened.browser()
    intStatus, dicSaid = objBrowser.ask("GET", "/api/hello")
    assert intStatus == 200
    assert set(dicSaid) == {"title", "welcome", "landscape", "whole", "moves", "dim", "picture", "signed", "empty"}
    assert not dicSaid["signed"]
    for objRoute in server.routes():
        intStatus, dicSaid = objBrowser.ask(objRoute.strWay, objRoute.strPath, {} if objRoute.strWay == "POST" else None)
        assert intStatus == 401, objRoute.strPath
    assert objBrowser.ask("GET", "/api/live")[0] == 401
    assert objBrowser.ask("PUT", "/api/files/upload?name=a.txt", b"x")[0] == 401
    assert objBrowser.ask("GET", "/api/nothing")[0] == 404


def test_invited_players(opened: Open) -> None:
    """Somebody who may ban decides who is invited, and if only they may join."""
    objBrowser, dicAna = opened.browser("moderator"), {"id": " steam_76561198000000001 ", "name": "Ana  Wolf"}
    assert opened.browser("viewer").ask("GET", "/api/guests")[0] == 403
    assert objBrowser.ask("GET", "/api/guests")[1] == {"on": False, "players": []}
    assert objBrowser.ask("POST", "/api/guests/add", {"id": "../x"})[0] == 400
    assert objBrowser.ask("POST", "/api/guests/add", dicAna)[0] == 200
    assert objBrowser.ask("POST", "/api/guests/on", {"on": True})[0] == 200
    dicSaid = objBrowser.ask("GET", "/api/guests")[1]
    assert dicSaid == {"on": True, "players": [{"id": "steam_76561198000000001", "name": "Ana Wolf"}]}
    assert objBrowser.ask("POST", "/api/guests/remove", {"id": "steam_76561198000000001"})[0] == 200
    assert not opened.objEngine.settings.objGuests.dicAllowed
    assert "Ana Wolf is invited." in opened.objBench.titles()


def test_signing_in_and_out(opened: Open) -> None:
    """The cookie cannot be read by a page, a wrong password says nothing, and signing out counts at once."""
    objBrowser = opened.browser()
    assert objBrowser.sign_in("The owner", "something else")[0] == 403
    assert objBrowser.sign_in("Nobody at all")[1] == objBrowser.sign_in("The owner", "something else")[1]
    objAnswer = objBrowser.whole("POST", "/api/sign-in", {"name": "the OWNER", "password": PASSWORD})
    strCookie = (objAnswer.headers.get_all("Set-Cookie") or [""])[0]
    assert "HttpOnly" in strCookie
    assert "SameSite=Strict" in strCookie
    intStatus, dicMe = objBrowser.ask("GET", "/api/me")
    assert intStatus == 200
    assert dicMe["name"] == "The owner"
    assert dicMe["pages"] == [
        "overview",
        "players",
        "console",
        "world",
        "backups",
        "timetable",
        "worldtools",
        "mods",
        "files",
        "events",
        "report",
        "help",
        "website",
        "people",
    ]
    lstVisits = objBrowser.ask("GET", "/api/me/visits")[1]
    assert [dicOne["browser"] for dicOne in lstVisits] == ["Firefox on Windows"]
    dicKept = dict(objBrowser.dicCookies)
    assert objBrowser.ask("POST", "/api/sign-out", {})[0] == 200
    objBrowser.dicCookies = dicKept
    assert objBrowser.ask("GET", "/api/me")[0] == 401


def test_two_steps(opened: Open) -> None:
    """With two-step sign-in the password alone is not enough, and a code works once."""
    objBrowser = opened.browser("admin")
    strKey = objBrowser.ask("POST", "/api/me/two-step/begin", {})[1]["key"]
    strCode = codes.code_at(strKey, int(time.time() // 30))
    intStatus, dicSaid = objBrowser.ask("POST", "/api/me/two-step/confirm", {"code": strCode})
    assert intStatus == 200
    objSecond = opened.browser()
    assert objSecond.sign_in("The admin") == (200, {"code": True})
    assert objSecond.ask("GET", "/api/me")[0] == 401
    assert objSecond.sign_in("The admin", strCode=strCode)[0] == 403
    assert objSecond.sign_in("The admin", strCode=dicSaid["spares"][0])[0] == 200
    assert objSecond.ask("GET", "/api/me")[1]["spares"] == len(dicSaid["spares"]) - 1


def test_two_steps_can_be_demanded(opened: Open) -> None:
    """When the site needs it, only one's own account works until it is on."""
    opened.objEngine.settings.objSite.strTwoStep = "needed"
    objBrowser = opened.browser("owner")
    assert objBrowser.ask("GET", "/api/me")[1]["needs_two_step"]
    assert objBrowser.ask("GET", "/api/state")[0] == 403
    assert objBrowser.ask("GET", "/api/me/visits")[0] == 200


def test_an_invitation(opened: Open) -> None:
    """The link works once, and gives the account it was made for."""
    objOwner = opened.browser("owner")
    intStatus, dicSaid = objOwner.ask("POST", "/api/people/add", {"name": "Nova", "role": "moderator"})
    assert intStatus == 200
    objNew = opened.browser()
    assert objNew.ask("POST", "/api/invitation", {"invite": dicSaid["invite"]})[1] == {"name": "Nova"}
    assert objNew.ask("POST", "/api/accept", {"invite": dicSaid["invite"], "password": "short"})[0] == 400
    assert objNew.ask("POST", "/api/accept", {"invite": dicSaid["invite"], "password": PASSWORD})[0] == 200
    assert objNew.ask("GET", "/api/me")[1]["name"] == "Nova"
    assert opened.browser().ask("POST", "/api/accept", {"invite": dicSaid["invite"], "password": PASSWORD})[0] == 400


def test_every_route_asks_for_its_right(opened: Open) -> None:
    """Whoever lacks the right is refused, on every route there is, before anything else is looked at."""
    for objRole in access.BUILT_IN:
        objBrowser = opened.browser(objRole.strId)
        setRights = access.rights(objRole.strId, [])
        for objRoute in server.routes():
            if objRoute.strRight and objRoute.strRight not in setRights:
                varBody = {} if objRoute.strWay == "POST" else None
                assert objBrowser.ask(objRoute.strWay, objRoute.strPath, varBody)[0] == 403, objRoute.strPath
        for strPath, strRight in (("/api/files/upload?name=a.txt", "files_add"), ("/api/mods/upload?name=a.pak", "mods")):
            if strRight not in setRights:
                assert objBrowser.ask("PUT", strPath, b"x")[0] == 403


def test_a_right_that_was_taken_away_is_gone_at_once(opened: Open) -> None:
    """Nobody has to sign in again for it."""
    objBrowser = opened.browser("admin")
    assert objBrowser.ask("GET", "/api/mods")[0] == 200
    objMember = next(objOne for objOne in opened.host.objPeople.everyone() if objOne.strName == "The admin")
    opened.host.objPeople.set_role(objMember.strId, "viewer")
    assert objBrowser.ask("GET", "/api/mods")[0] == 403
    opened.host.objPeople.stop(objMember.strId, True)
    assert objBrowser.ask("GET", "/api/me")[0] == 401


def test_nobody_rises_above_their_own_rights(opened: Open) -> None:
    """Somebody who may manage people cannot make an owner, change one, or change themselves."""
    objSettings = opened.objEngine.settings.objAccess
    objSettings.lstRoles.append(access.Role("host", "Host", ["view", "people", "kick"]))
    opened.host.objPeople.add("The host", "host", PASSWORD)
    objBrowser = opened.browser("host")
    dicPeople = {dicOne["name"]: dicOne for dicOne in objBrowser.ask("GET", "/api/people")[1]["people"]}
    assert not dicPeople["The owner"]["mine"]
    assert objBrowser.ask("POST", "/api/people/add", {"name": "Friend", "role": "owner"})[0] == 400
    assert objBrowser.ask("POST", "/api/people/add", {"name": "Friend", "role": "viewer"})[0] == 200
    for strName in ("The owner", "The host"):
        for strPath in ("role", "stop", "remove", "invite"):
            dicAsked = {"id": dicPeople[strName]["id"], "role": "viewer", "stopped": True}
            assert objBrowser.ask("POST", f"/api/people/{strPath}", dicAsked)[0] == 400
    assert objBrowser.ask("POST", "/api/people/role", {"id": dicPeople["The viewer"]["id"], "role": "host"})[0] == 200


def test_important_things_need_the_password_again(opened: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """Some time after signing in, the password has to be typed once more."""
    objBrowser = opened.browser("owner")
    monkeypatch.setattr("xkpal.core.site.host.PROVED_FOR", 0.0)
    intStatus, dicSaid = objBrowser.ask("POST", "/api/files/empty", {})
    assert (intStatus, dicSaid["prove"]) == (401, True)
    assert objBrowser.ask("POST", "/api/prove", {"password": "not this"})[0] == 403
    monkeypatch.setattr("xkpal.core.site.host.PROVED_FOR", 600.0)
    assert objBrowser.ask("POST", "/api/prove", {"password": PASSWORD})[0] == 200
    assert objBrowser.ask("POST", "/api/files/empty", {})[0] == 200


def test_other_sites_cannot_use_a_signed_in_browser(opened: Open) -> None:
    """A page of somebody else can neither change something nor pretend to be this site."""
    objBrowser = opened.browser("owner")
    dicAsked = {"place": "", "name": "made"}
    assert objBrowser.ask("POST", "/api/files/folder", dicAsked, Origin="https://evil.example")[0] == 403
    assert objBrowser.ask("POST", "/api/files/folder", dicAsked, X_Palworld_Site="")[0] == 403
    assert objBrowser.ask("POST", "/api/files/folder", dicAsked, Sec_Fetch_Site="cross-site")[0] == 403
    assert objBrowser.ask("POST", "/api/files/folder", b"place=&name=made", Content_Type="text/plain")[0] == 400
    assert objBrowser.ask("GET", "/api/me", Host="evil.example")[0] == 421
    assert not (opened.pthFiles / "made").exists()
    assert objBrowser.ask("POST", "/api/files/folder", dicAsked)[0] == 200
    assert (opened.pthFiles / "made").is_dir()


def test_what_every_answer_forbids(opened: Open) -> None:
    """No page of somebody else can show this one, and only its own files run."""
    objAnswer = opened.browser().whole("GET", "/api/hello")
    strRules = objAnswer.headers["Content-Security-Policy"]
    assert "default-src 'none'" in strRules
    assert "frame-ancestors 'none'" in strRules
    assert "unsafe" not in strRules
    assert objAnswer.headers["X-Content-Type-Options"] == "nosniff"
    assert objAnswer.headers["X-Frame-Options"] == "DENY"
    assert objAnswer.headers["Cache-Control"] == "no-store"
    assert "aiohttp" not in objAnswer.headers["Server"].lower()


def test_a_program_in_between_has_to_be_trusted(opened: Open) -> None:
    """Behind a proxy the real address counts, but only when the user said that the proxy may say it."""
    objBrowser = opened.browser()
    assert objBrowser.ask("GET", "/api/hello", X_Forwarded_For="203.0.113.7")[0] == 403
    opened.objEngine.settings.objSite.lstProxies = ["127.0.0.1"]
    opened.objEngine.settings.objSite.strReach = "everywhere"
    opened.objEngine.objFeatures.sync()
    until(lambda: opened.server.open and opened.server.intPort)
    objBrowser = opened.browser()
    # The visitor made the first one up. Only what the proxy itself added at the end is true.
    objBrowser.dicHeaders = {"X-Forwarded-For": "10.0.0.1, 203.0.113.7", "X-Forwarded-Proto": "https"}
    assert objBrowser.sign_in("The viewer")[0] == 200
    assert "__Host-visit" in objBrowser.dicCookies
    assert objBrowser.ask("GET", "/api/me/visits")[1][0]["address"] == "203.0.113.7"


def test_guessing_ends_in_a_block(opened: Open) -> None:
    """Whoever keeps guessing is kept out, while the owner on this computer still gets in."""
    opened.objEngine.settings.objSite.lstProxies = ["127.0.0.1"]
    opened.objEngine.settings.objSite.strReach = "everywhere"
    opened.objEngine.objFeatures.sync()
    until(lambda: opened.server.open and opened.server.intPort)
    objStranger = opened.browser()
    objStranger.dicHeaders = {"X-Forwarded-For": "203.0.113.50"}
    lstStatus = [objStranger.sign_in(f"Guess {intTry}", "wrong wrong wrong")[0] for intTry in range(12)]
    assert lstStatus[0] == 403
    assert lstStatus[-1] in (403, 429)
    assert objStranger.ask("GET", "/api/hello")[0] in (403, 429)
    assert any("203.0.113.50" in objBlock.strNetwork for objBlock in opened.host.objShield.blocks())
    assert opened.browser("owner").ask("GET", "/api/blocks")[1]


def test_files(opened: Open) -> None:
    """Uploading, reading, renaming, removing and putting back, all inside the one folder."""
    objBrowser = opened.browser("owner")
    strWhere = "/api/files/upload?" + urlencode({"place": "", "name": "notes ü.txt"})
    assert objBrowser.ask("PUT", strWhere, b"first")[0] == 200
    assert (opened.pthFiles / "notes ü.txt").read_bytes() == b"first"
    assert objBrowser.ask("PUT", strWhere, b"second")[0] == 200
    objAnswer = objBrowser.whole("GET", "/api/files/file?place=" + quote("notes ü.txt"))
    assert objAnswer.read() == b"second"
    assert objAnswer.headers["Content-Disposition"].startswith("attachment")
    assert "notes%20%C3%BC.txt" in objAnswer.headers["Content-Disposition"]
    assert objAnswer.headers["Content-Type"] == "application/octet-stream"
    assert objBrowser.ask("POST", "/api/files/rename", {"place": "notes ü.txt", "name": "plan.txt"})[0] == 200
    assert objBrowser.ask("POST", "/api/files/remove", {"place": "plan.txt"})[0] == 200
    assert objBrowser.ask("GET", "/api/files?place=")[1] == []
    lstThrown = objBrowser.ask("GET", "/api/files/bin")[1]
    assert {dicOne["place"] for dicOne in lstThrown} == {"notes ü.txt", "plan.txt"}
    strId = next(dicOne["id"] for dicOne in lstThrown if dicOne["place"] == "plan.txt")
    assert objBrowser.ask("POST", "/api/files/back", {"id": strId})[0] == 200
    assert (opened.pthFiles / "plan.txt").read_bytes() == b"second"


@pytest.mark.parametrize(
    "strPlace", ["../data/settings.json", "/etc/passwd", "a/../../data", "C:\\Windows\\win.ini", "..\\x", "\0"]
)
def test_nothing_outside_the_folder(opened: Open, strPlace: str) -> None:
    """No way of writing a path leads out."""
    objBrowser = opened.browser("owner")
    assert objBrowser.ask("GET", "/api/files/file?place=" + quote(strPlace))[0] in (400, 404)
    assert objBrowser.ask("GET", "/api/files?place=" + quote(strPlace))[0] in (400, 404)
    assert objBrowser.ask("POST", "/api/files/remove", {"place": strPlace})[0] == 400
    assert objBrowser.ask("PUT", "/api/files/upload?" + urlencode({"place": strPlace, "name": "x.txt"}), b"x")[0] == 400


def test_an_upload_the_scanner_refuses(opened: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """It never reaches the folder, and nothing of it is left behind."""

    def refuse(_objArrival: object) -> None:
        """Finds something."""
        raise HeldBack("This file looks dangerous.")

    monkeypatch.setattr(opened.objEngine.objTransfers, "inspect", refuse)
    objBrowser = opened.browser("owner")
    assert objBrowser.ask("PUT", "/api/files/upload?name=bad.txt", b"x" * 5000)[0] == 400
    assert not list(opened.pthFiles.iterdir())
    assert not list(opened.host.pthArriving.iterdir())


def test_the_switches_count_for_owners_too(opened: Open) -> None:
    """What is turned off in the app is off for everybody."""
    objOptions, objBrowser = opened.objEngine.settings.objSite, opened.browser("owner")
    objOptions.blnUpload = False
    assert objBrowser.ask("PUT", "/api/files/upload?name=a.txt", b"x")[0] == 403
    objOptions.blnRemove = False
    assert objBrowser.ask("POST", "/api/files/remove", {"place": "a.txt"})[0] == 403
    objOptions.lstHidden = ["events"]
    assert objBrowser.ask("GET", "/api/events")[0] == 403
    assert "events" not in objBrowser.ask("GET", "/api/me")[1]["pages"]


def test_world_settings(opened: Open) -> None:
    """Settings can be read and changed, but passwords never leave and never change here."""
    objBrowser = opened.browser("owner")
    intStatus, dicSaid = objBrowser.ask("GET", "/api/settings")
    assert intStatus == 200
    dicRows = {dicOne["key"]: dicOne for dicGroup in dicSaid["groups"] for dicOne in dicGroup["settings"]}
    assert "ExpRate" in dicRows
    assert not {"AdminPassword", "ServerPassword", "RESTAPIPort", "RCONPort"} & set(dicRows)
    assert objBrowser.ask("POST", "/api/settings", {"values": {"AdminPassword": "mine"}})[0] == 400
    # A value cannot carry another setting along with it.
    dicSneaky = {"CrossplayPlatforms": ['Steam),AdminPassword="mine",Other=(Xbox']}
    assert objBrowser.ask("POST", "/api/settings", {"values": dicSneaky})[0] == 409
    assert "mine" not in str(opened.objEngine.objWorld.raw())
    assert objBrowser.ask("POST", "/api/settings", {"values": {"ExpRate": 3.5}})[0] == 200
    assert float(opened.objEngine.objWorld.raw()["ExpRate"]) == 3.5


def test_mods(opened: Open) -> None:
    """A mod can be uploaded, and shows up in the list without saying where the server is."""
    objBrowser, filZip = opened.browser("owner"), io.BytesIO()
    with zipfile.ZipFile(filZip, "w") as objZip:
        objZip.writestr("MyMod.pak", b"pak")
    intStatus, dicSaid = objBrowser.ask("PUT", "/api/mods/upload?name=MyMod.zip", filZip.getvalue())
    assert intStatus == 200, dicSaid
    dicMods = objBrowser.ask("GET", "/api/mods")[1]
    dicMine = next(dicOne for dicOne in dicMods["mods"] if dicOne["name"] == "MyMod")
    assert str(opened.objBench.pthRoot) not in json.dumps(dicMods)
    assert objBrowser.ask("POST", "/api/mods/remove", {"id": dicMine["id"]})[0] == 200
    assert not [dicOne for dicOne in objBrowser.ask("GET", "/api/mods")[1]["mods"] if dicOne["name"] == "MyMod"]
    assert not list(opened.host.pthArriving.iterdir())


def test_backups(opened: Open) -> None:
    """A backup can be made, listed and downloaded."""
    opened.objBench.up()
    objBrowser = opened.browser("owner")
    assert objBrowser.ask("POST", "/api/act", {"action": "backup"})[0] == 200
    until(lambda: objBrowser.ask("GET", "/api/backups")[1])
    strId = objBrowser.ask("GET", "/api/backups")[1][0]["id"]
    assert objBrowser.ask("GET", "/api/backups/file?id=" + quote(strId))[1][:2] == b"PK"
    assert objBrowser.ask("GET", "/api/backups/file?id=../../settings.json")[0] == 400
    # A damaged one is found, and the rest of it becomes a new backup.
    assert objBrowser.ask("POST", "/api/backups/check", {"id": strId})[1] == {"whole": True}
    pthBackup = opened.objBench.objEngine.backup_folder / strId
    pthBackup.write_bytes(pthBackup.read_bytes()[:-30])
    assert objBrowser.ask("POST", "/api/backups/check", {"id": strId})[1] == {"whole": False}
    until(lambda: objBrowser.ask("POST", "/api/backups/mend", {"id": strId})[0] == 200)
    until(lambda: [dicOne for dicOne in objBrowser.ask("GET", "/api/backups")[1] if "-mended" in dicOne["id"]])


def test_the_copies_of_palworld(opened: Open) -> None:
    """They are in the list. One can be kept, and is a file like every other backup from then on."""
    opened.objBench.up()
    objEngine = opened.objBench.objEngine
    pthCopy = objEngine.objLayout.worlds / saves.active_world(objEngine.objLayout) / "backup/world/2026.12.28-06.30.00"
    pthCopy.mkdir(parents=True)
    (pthCopy / "Level.sav").write_bytes(SaveFile(bytearray(b"GVAS"), "none").packed())
    objBrowser = opened.browser("owner")
    (dicCopy,) = objBrowser.ask("GET", "/api/backups")[1]
    assert dicCopy["game"] and dicCopy["id"] == pthCopy.name
    assert objBrowser.ask("GET", "/api/backups/file?id=" + dicCopy["id"])[0] == 400
    assert objBrowser.ask("POST", "/api/backups/keep", {"id": dicCopy["id"]})[0] == 200
    until(lambda: len(objBrowser.ask("GET", "/api/backups")[1]) == 2)
    dicKept = next(dicOne for dicOne in objBrowser.ask("GET", "/api/backups")[1] if not dicOne["game"])
    assert objBrowser.ask("POST", "/api/backups/keep", {"id": dicKept["id"]})[0] == 400
    assert objBrowser.ask("GET", "/api/backups/file?id=" + quote(dicKept["id"]))[1][:2] == b"PK"


def test_news(opened: Open) -> None:
    """A page that is open hears how the server does, who plays and what happens, each only what it may see."""
    opened.objBench.up()
    objAnswer = opened.browser("viewer").whole("GET", "/api/live?log=1")
    assert objAnswer.headers["Content-Type"] == "text/event-stream"
    setKinds: set[str] = set()
    dicFirst: dict[str, Any] = {}
    dblEnd = time.monotonic() + 20
    while not {"state", "players"} <= setKinds and time.monotonic() < dblEnd:
        strLine = objAnswer.readline().decode().strip()
        if strLine.startswith("event:"):
            strKind = strLine[7:]
            setKinds.add(strKind)
            dicFirst.setdefault(strKind, json.loads(objAnswer.readline().decode()[6:]))
    assert "Maverick" in json.dumps(dicFirst["players"])
    # A viewer sees neither addresses nor the log.
    assert "203.0.113.9" not in json.dumps(dicFirst)
    assert "log" not in setKinds


def test_an_open_page_hears_nothing_after_its_sign_in_ended(opened: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """Also while there is always something new, so that the connection is never silent."""
    monkeypatch.setattr(server, "CHECK_EVERY", 0.5)
    objEngine, objPeople = opened.objEngine, opened.host.objPeople
    objBrowser = opened.browser("viewer")
    lstOpen = [objBrowser.whole("GET", "/api/live"), opened.browser("admin").whole("GET", "/api/live")]
    objHalt = threading.Event()

    def chatter() -> None:
        """Says how the server is, over and over."""
        while not objHalt.wait(0.05):
            objEngine.objBus.publish(objEngine.objSnapshot)

    thrChatter = threading.Thread(target=chatter)
    thrChatter.start()
    try:
        assert all(objAnswer.readline() for objAnswer in lstOpen)
        assert objBrowser.ask("POST", "/api/sign-out", {})[0] == 200
        objAdmin = next(objOne for objOne in objPeople.everyone() if objOne.strName == "The admin")
        objPeople.stop(objAdmin.strId, True)
        assert not opened.host.person(objAdmin).may("view")
        for objAnswer in lstOpen:
            dblEnd = time.monotonic() + 10
            while objAnswer.readline():
                assert time.monotonic() < dblEnd, "The page still hears everything"
    finally:
        objHalt.set()
        thrChatter.join()


def test_what_the_first_page_offers(opened: Open) -> None:
    """A countdown can be cancelled, a planned restart can be moved, and an update needs its own right."""
    # The daily restart at four would come in between when the tests run at that hour.
    opened.objBench.objEngine.settings.objRestart.strMode = "interval"
    opened.objBench.enable("scheduled_restart")
    opened.objBench.up()
    objOwner, objHelper = opened.browser("owner"), opened.browser("moderator")
    until(lambda: objOwner.ask("GET", "/api/state")[1]["restart"])
    dblBefore = objOwner.ask("GET", "/api/state")[1]["restart"]
    assert objOwner.ask("POST", "/api/act", {"action": "later", "with": {"minutes": 60}})[0] == 200
    until(lambda: objOwner.ask("GET", "/api/state")[1]["restart"] - dblBefore == 3600)
    assert objHelper.ask("POST", "/api/act", {"action": "update", "with": {"minutes": 5}})[0] == 403
    assert objOwner.ask("POST", "/api/act", {"action": "stop", "with": {"minutes": 5}})[0] == 200
    until(lambda: (objOwner.ask("GET", "/api/state")[1]["job"] or {}).get("cancel"))
    assert objOwner.ask("POST", "/api/act", {"action": "cancel"})[1]["said"] == "Cancelled."
    until(lambda: not objOwner.ask("GET", "/api/state")[1]["job"])
    assert objOwner.ask("GET", "/api/state")[1]["running"]


def test_the_door_turns_a_crowd_away(opened: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """One address only gets so many connections."""
    monkeypatch.setattr(connection, "MOST_EACH", 3)
    lstLinks = []
    for _intNumber in range(6):
        objLink = http.client.HTTPConnection("127.0.0.1", opened.server.intPort, timeout=5)
        objLink.connect()
        lstLinks.append(objLink)
    until(lambda: sum(opened.server.dicConnections.values()) <= 3)
    for objLink in lstLinks:
        objLink.close()


def test_somebody_who_says_nothing_is_cut_off(opened: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """Half a question holds nothing up."""
    monkeypatch.setattr(connection, "PATIENCE", 0.3)
    objLink = http.client.HTTPConnection("127.0.0.1", opened.server.intPort, timeout=5)
    objLink.connect()
    objLink.sock.sendall(b"GET / HTTP/1.1\r\nHost: localhost\r\nX-Slow: ")
    with contextlib.suppress(ConnectionError):
        assert not objLink.sock.recv(100)


def test_wrong_sign_ins_are_written_down(opened: Open) -> None:
    """The event log says who tried, and from where."""
    opened.browser().sign_in("Mallory", "guess guess guess")
    until(
        lambda: any(
            objEvent.strKind == Kind.SIGN_IN and "Mallory" in objEvent.strDetail for objEvent in opened.objBench.lstEvents
        )
    )


def test_what_a_setting_was_changed_to(opened: Open) -> None:
    """Somebody who may read the event log but not change settings sees that one changed, and not to what."""
    opened.objEngine.announce_event(Kind.SETTING, "Discord: Address", "https://secret.example/hook")
    until(lambda: any(objEvent.strKind == Kind.SETTING for objEvent in opened.objBench.lstEvents))
    assert "secret.example" in json.dumps(opened.browser("owner").ask("GET", "/api/events")[1])
    objModerator = opened.browser("moderator")
    strSeen = json.dumps(objModerator.ask("GET", "/api/events")[1])
    assert "Discord: Address" in strSeen
    assert "secret.example" not in strSeen
    assert "Discord: Address" not in json.dumps(objModerator.ask("GET", "/api/events?find=secret.example")[1])
    # The same as a text file: neither the secret nor who signed in.
    strText = objModerator.ask("GET", "/api/events/text")[1]["text"]
    assert "Discord: Address" in strText and "secret.example" not in strText and "signed in" not in strText


def write_plugin(pthFolder: Path, **dicMore: Any) -> Path:
    """A small plug-in for the site."""
    pthFolder.mkdir(parents=True)
    (pthFolder / "plugin.json").write_text(
        json.dumps(
            {"name": "Event planner", "version": "1.0", "icon": "../x", "rights": ["view", "talk", "fly"], **dicMore}
        ),
        "utf-8",
    )
    (pthFolder / "index.html").write_text("<p>Hello</p>", "utf-8")
    (pthFolder / "install.exe").write_bytes(b"MZ")
    return pthFolder / "plugin.json"


def test_plugins_are_added_and_removed(opened: Open, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """From a folder or a zip. Only what a page is made of is taken, and a new version replaces the old one."""
    objPlugins = opened.host.objPlugins
    pthAbout = write_plugin(tmp_path / "mine")
    objMade = objPlugins.add(pthAbout)
    assert (objMade.strId, objMade.strName, objMade.lstRights) == ("event-planner", "Event planner", ["view", "talk"])
    assert objMade.strIcon == "puzzle"
    assert not (objPlugins.pthFolder / "event-planner" / "install.exe").exists()
    pthNew = write_plugin(tmp_path / "new", version="2.0")
    pthZip = tmp_path / "planner.zip"
    with zipfile.ZipFile(pthZip, "w") as filZip:
        filZip.write(pthNew, "planner-main/plugin.json")
        filZip.write(pthNew.with_name("index.html"), "planner-main/index.html")
    assert objPlugins.add(pthZip).strVersion == "2.0"
    assert len(objPlugins.all()) == 1
    strPage = "/plug-ins/event-planner/index.html"
    assert opened.browser("owner").ask("GET", strPage) == (200, b"<p>Hello</p>")
    # The closed frame has no sign-in to show, so the files are open. They run in that frame wherever they are opened.
    objOpen = opened.browser().whole("GET", strPage)
    assert objOpen.status == 200
    assert "sandbox allow-scripts;" in objOpen.headers["Content-Security-Policy"]
    assert opened.browser().ask("GET", "/plug-ins/event-planner/../../settings.json")[0] == 404
    monkeypatch.setattr("xkpal.core.site.plugins.MOST_FILES", 1)
    with pytest.raises(SiteError, match="too much"):
        objPlugins.add(pthAbout)
    assert objPlugins.all()[0].strVersion == "2.0"
    objPlugins.remove("../..")
    objPlugins.remove("event-planner")
    assert not objPlugins.all()
    assert objPlugins.pthFolder.is_dir()


def test_the_example_in_the_guide(opened: Open) -> None:
    """The finished plug-in that the guide shows can be added as it is."""
    pthAbout = Path(__file__).parent.parent / "docs" / "plug-in-example" / "plugin.json"
    objMade = opened.host.objPlugins.add(pthAbout)
    assert (objMade.strId, objMade.lstRights) == ("ready-messages", ["view", "talk"])
    for strFile, strType in (("index.html", "text/html"), ("messages.js", "text/javascript"), ("look.css", "text/css")):
        objAnswer = opened.browser().whole("GET", f"/plug-ins/ready-messages/{strFile}")
        assert objAnswer.status == 200
        assert objAnswer.headers["Content-Type"].startswith(strType)


def test_a_zip_without_a_plugin(opened: Open, tmp_path: Path) -> None:
    """It says so, and nothing is left behind."""
    pthZip = tmp_path / "other.zip"
    with zipfile.ZipFile(pthZip, "w") as filZip:
        filZip.writestr("readme.txt", "Hello")
    with pytest.raises(SiteError, match="no plug-in"):
        opened.host.objPlugins.add(pthZip)
    assert not opened.host.objPlugins.all()


def test_the_site_brings_the_colors(opened: Open) -> None:
    """The page gets the colors of the app, of its own theme, or the standard ones."""
    objBrowser = opened.browser()
    objSettings = opened.objEngine.settings

    def sheet() -> str:
        """The colors as a browser gets them."""
        intStatus, bytSaid = objBrowser.ask("GET", "/theme.css")
        assert intStatus == 200
        return bytSaid.decode()

    # The landscape behind the page gives the standard colors its light.
    strUsual = colors.look(False, colors.THEME, None, {}, "hills").window
    assert strUsual in sheet()
    objSettings.objInterface.strThemeFile = "midnight"
    assert "#0B1020" in sheet()
    objSettings.objSite.strThemeFile = "none"
    assert strUsual in sheet()
    objSettings.objSite.strThemeFile = "forest"
    assert "#111712" in sheet()


def test_shapes_and_background_follow_the_app(opened: Open) -> None:
    """Each system gets its own corners, the landscape is the one of the app, and a picture of the user's own stays there."""
    objBrowser, objSettings = opened.browser(), opened.objEngine.settings
    objLook = objSettings.objInterface

    def sheet() -> str:
        """The shapes as a browser gets them."""
        return objBrowser.ask("GET", "/theme.css")[1].decode()

    assert ":root[data-os=ios]" in sheet()
    assert ":root[data-os=windows]" in sheet()
    objLook.dicLook = {"shape.cards": 31, "background.place": "header", "background.dim": 20, "background.motion": False}
    assert "--corner: 31px;" in sheet()
    objLook.strLandscape = "sea"
    dicSaid = objBrowser.ask("GET", "/api/hello")[1]
    assert [dicSaid[strOne] for strOne in ("landscape", "whole", "moves", "dim")] == ["sea", False, False, 20]
    objLook.strLandscape, objLook.strPicture = "own", "/home/annie/family.jpg"
    objAnswer = objBrowser.ask("GET", "/api/hello")[1]
    assert objAnswer["landscape"] == "hills"
    assert "annie" not in str(objAnswer)
    # With a theme of its own, the control panel does not follow what was changed by hand in the app.
    objSettings.objSite.strThemeFile = "forest"
    assert "--corner: 31px;" not in sheet()
    assert objBrowser.ask("GET", "/api/hello")[1]["whole"]


def test_a_flood_of_sign_ins_holds_nothing_up(opened: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only two passwords of one address are checked at once, and the rest of the site goes on answering."""
    objHold, lstBusy, lstSaid = threading.Event(), [], []
    fncCheck = opened.host.objPeople.check

    def check(*lstWith: str) -> object:
        """Takes as long as the test wants."""
        lstBusy.append(1)
        objHold.wait(20)
        return fncCheck(*lstWith)

    monkeypatch.setattr(opened.host.objPeople, "check", check)

    def attack() -> None:
        """One try with a wrong password."""
        lstSaid.append(opened.browser().sign_in("The owner", "a wrong password")[0])

    lstTries = [threading.Thread(target=attack) for _intNumber in range(12)]
    for thrTry in lstTries:
        thrTry.start()
    until(lambda: len(lstSaid) == 12 - signing.TRIES_EACH)
    assert set(lstSaid) == {429} and len(lstBusy) == signing.TRIES_EACH
    assert opened.browser().ask("GET", "/api/hello")[0] == 200
    objHold.set()
    for thrTry in lstTries:
        thrTry.join()
    assert sorted(lstSaid)[: signing.TRIES_EACH] == [403] * signing.TRIES_EACH
    assert opened.browser().sign_in("The owner")[0] == 200


def test_guessing_an_invitation_counts_as_a_wrong_sign_in(opened: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """Both ways to try one, looking at it and answering it."""
    lstWrong: list[str] = []
    monkeypatch.setattr(opened.host.objShield, "wrong", lambda objAddress, _strName: lstWrong.append(str(objAddress)))
    assert opened.browser().ask("POST", "/api/invitation", {"invite": "guessed"})[0] == 400
    assert opened.browser().ask("POST", "/api/accept", {"invite": "guessed", "password": PASSWORD})[0] == 400
    assert lstWrong == ["127.0.0.1"] * 2


def test_somebody_blocked_during_an_upload_adds_nothing(opened: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """Their rights are looked at again once the whole file is there."""
    objBrowser, objPeople = opened.browser("admin"), opened.host.objPeople
    fncReceive = uploads.Uploads._receive

    async def receive(*lstWith: Any) -> None:
        """The account is blocked while the last piece arrives."""
        await fncReceive(*lstWith)
        objPeople.stop(next(objOne.strId for objOne in objPeople.everyone() if objOne.strName == "The admin"), True)

    monkeypatch.setattr(uploads.Uploads, "_receive", staticmethod(receive))
    strPlace = "/api/files/upload?" + urlencode({"path": "", "name": "late.txt"})
    assert objBrowser.ask("PUT", strPlace, b"too late")[0] in (401, 403)
    assert not (opened.pthFiles / "late.txt").exists()


def test_the_page_travels_light(opened: Open) -> None:
    """Text is packed, and the fonts are the small ones made for browsers."""
    objBrowser = opened.browser("owner")
    for strPlace in ("/", "/site/site.js", "/site/site.css", "/site/pages/world.js", "/api/settings"):
        objAnswer = objBrowser.whole("GET", strPlace, Accept_Encoding="gzip")
        assert objAnswer.status == 200 and objAnswer.headers["Content-Encoding"] == "gzip", strPlace
    objFont = objBrowser.whole("GET", "/site/Inter-Regular.woff2")
    assert objFont.headers["Content-Type"] == "font/woff2" and len(objFont.read()) < 100_000
    assert "max-age" in objFont.headers["Cache-Control"]


def test_many_open_pages_cost_one_answer(opened: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """How the server is doing is put together once for all of them."""
    opened.objBench.up()
    lstOpen = [opened.browser("owner").whole("GET", "/api/live") for _intNumber in range(4)]
    lstBuilt = []
    monkeypatch.setattr(live, "state_row", lambda *_lstWith: lstBuilt.append(1) or {"only": "once"})
    opened.server.objLive._heard(opened.objEngine.objSnapshot)
    assert len(lstBuilt) >= 1
    for objAnswer in lstOpen:
        while b'"only"' not in objAnswer.readline():
            pass
    assert len(lstBuilt) < len(lstOpen) * 2


def test_a_page_loaded_again_gets_whole_answers(opened: Open) -> None:
    """The browser asks if its copies are still the newest. A "yes" is empty, and nothing of it reaches the next answer."""
    objLink = http.client.HTTPConnection("127.0.0.1", opened.server.intPort, timeout=20)
    lstNames = ["/control", "/site/site.js", "/site/site.css", "/site/sky/tones.js", "/icons/pencil.svg"]
    dicMarks = {}
    for strName in lstNames:
        objLink.request("GET", strName, headers={"Accept-Encoding": "gzip, deflate"})
        objAnswer = objLink.getresponse()
        bytSaid = objAnswer.read()
        assert (objAnswer.status, objAnswer.headers["Content-Encoding"]) == (200, "gzip")
        assert gzip.decompress(bytSaid)
        dicMarks[strName] = objAnswer.headers["ETag"]
    # All of it goes over one connection, as in a browser.
    for strName in lstNames * 2:
        objLink.request("GET", strName, headers={"Accept-Encoding": "gzip, deflate", "If-None-Match": dicMarks[strName]})
        objAnswer = objLink.getresponse()
        assert (objAnswer.status, objAnswer.read()) == (304, b"")
        objLink.request("GET", strName, headers={"If-None-Match": '"something older"'})
        objAnswer = objLink.getresponse()
        assert objAnswer.status == 200
        assert "Content-Encoding" not in objAnswer.headers
        assert len(objAnswer.read()) == int(objAnswer.headers["Content-Length"])
