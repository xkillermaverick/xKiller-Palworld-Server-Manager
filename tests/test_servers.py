"""Several servers as one: linking two managers, jobs in turns, shared bans, copied settings and the way in."""

from __future__ import annotations

import asyncio
import gzip
import ipaddress
import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Any

import pytest

from conftest import Bench, Pair, until
from shelf import zipped
from xkpal.core.engine import Engine
from xkpal.core.events import Kind
from xkpal.core.linked import line, turns
from xkpal.core.linked.code import LinkCode, LinkError, mark, proof, read_code, read_key_line, tidy_address
from xkpal.core.linked.copying import Part
from xkpal.core.linked.line import Line, Place, Reach
from xkpal.core.linked.sharing import agree
from xkpal.core.linked.spare import Spare
from xkpal.core.modstore.keeper import Origin
from xkpal.core.parts import servers
from xkpal.core.parts.servers import HERE
from xkpal.core.settings import AppSettings, SiteSettings
from xkpal.core.site.managers import Managers
from xkpal.core.site.people import SiteError
from xkpal.core.site.shield import Shield


def test_a_code_survives_copying() -> None:
    """Spaces and line breaks do no harm, half a code does."""
    objCode = LinkCode("0123456789abcdef", "s" * 43, ("https://10.0.0.5:8480", "https://pal.example.com"))
    strWritten = str(objCode)
    assert read_code(f" Paste this:\n{strWritten[:30]}\n {strWritten[30:]} ") == objCode
    for strBad in ("", "hello", strWritten[:-9], strWritten.replace("palworld-link.", "")):
        with pytest.raises(LinkError):
            read_code(strBad)


def test_addresses_are_tidied() -> None:
    """An address without a way is meant to be encrypted, and nothing may stand behind it."""
    assert tidy_address(" 10.0.0.5:8480/ ") == "https://10.0.0.5:8480"
    assert tidy_address("http://[::1]:81") == "http://[::1]:81"
    for strBad in ("ftp://a", "https://a/b", "https://user@a", "https://a:99999", "https://"):
        with pytest.raises(LinkError):
            tidy_address(strBad)


def test_the_proof_needs_the_secret_and_the_certificate() -> None:
    """Another secret, another question or another certificate gives another proof."""
    strRight = proof(mark("a" * 30), "n" * 32, "aa")
    assert strRight == proof(mark("a" * 30), "n" * 32, "aa")
    assert len({strRight, proof(mark("b" * 30), "n" * 32, "aa"), proof(mark("a" * 30), "m" * 32, "aa")}) == 3
    assert strRight != proof(mark("a" * 30), "n" * 32, "ab")
    assert read_key_line("Bearer abc") == ("", "")


def test_a_link_code_works_once(tmp_path: Path) -> None:
    """After that, after ten minutes, or when it was withdrawn, it is worth nothing."""
    objManagers = Managers(tmp_path / "managers.json")
    strId, strSecret = objManagers.make_offer("viewer")
    with pytest.raises(SiteError):
        objManagers.accept(strId, "x" * 40, "Guess", "10.0.0.9", "1")
    objManager, strKey = objManagers.accept(strId, strSecret, "Den", "10.0.0.9", "1")
    assert objManagers.recognize(objManager.strId, strKey, "10.0.0.9") is objManager
    with pytest.raises(SiteError):
        objManagers.accept(strId, strSecret, "Again", "10.0.0.9", "1")
    assert strKey not in (tmp_path / "managers.json").read_text()
    objAgain = Managers(tmp_path / "managers.json")
    assert objAgain.recognize(objManager.strId, strKey, "10.0.0.9")
    objAgain.stop(objManager.strId, True)
    assert objAgain.recognize(objManager.strId, strKey, "10.0.0.9") is None
    objAgain.remove(objManager.strId)
    assert not objAgain.everyone()


def test_what_changed_is_what_counts() -> None:
    """New bans go everywhere, lifted ones are lifted everywhere, and a newcomer brings its own along."""
    assert agree({}, {"a": {"x": None}, "b": {"y": 5.0}}, {}) == {"x": None, "y": 5.0}
    dicBefore = {"a": ["x", "y"], "b": ["x", "y"]}
    dicAgreed = {"x": None, "y": 5.0}
    assert agree(dicAgreed, {"a": {"x": None}, "b": dicAgreed}, dicBefore) == {"x": None}
    assert agree(dicAgreed, {"a": dicAgreed | {"z": None}, "b": dicAgreed}, dicBefore) == {**dicAgreed, "z": None}
    # A server that was closed when a ban was made still gets it later.
    assert agree({**dicAgreed, "z": None}, {"b": dicAgreed}, dicBefore) == {**dicAgreed, "z": None}


class Pretend(Line):
    """A connection to nobody. It does what it is told, or fails."""

    def __init__(self, strProblem: str = "", *, blnRuns: bool = True) -> None:
        """Is there at once."""

        async def nowhere() -> Place:
            """Never asked for."""
            raise LinkError("Nowhere")

        super().__init__(nowhere, lambda *_varNews: None)
        self.enmReach, self.dicMe = Reach.HERE, {"rights": ["power", "talk"]}
        self.strFails = strProblem
        self.dicState = {"running": blnRuns, "link": "ready" if blnRuns else "off", "ended": {"number": 4, "problem": ""}}
        self.lstBusy: list[Pretend] = []
        self.intMost = 0

    async def call(self, strWay: str, strPath: str, dicWith: dict[str, Any] | None = None) -> Any:
        """A job that takes a moment."""
        asyncio.get_running_loop().create_task(self._work())
        return {"said": "Restarting.", "job": True}

    async def _work(self) -> None:
        """Counts how many work at the same time."""
        self.lstBusy.append(self)
        self.intMost = len(self.lstBusy)
        await asyncio.sleep(0.6)
        self.lstBusy.remove(self)
        self.dicState = {"running": True, "link": "ready", "ended": {"number": 5, "problem": self.strFails}}


def _play(strJob: str, dicLines: dict[str, Any], intTogether: int = 1, *, blnStop: bool = True) -> turns.Round:
    """Plays one round."""
    lstBusy: list[Pretend] = []
    for objLine in dicLines.values():
        objLine.lstBusy = lstBusy
    objRound = turns.Round(turns.BY_ID[strJob], [turns.Turn(strId, strId) for strId in dicLines], {}, intTogether, blnStop)
    asyncio.run(turns.play(objRound, dicLines, lambda: None))
    return objRound


def test_one_after_the_other() -> None:
    """In turns only one server is away at a time. All at once they work together."""
    dicLines = {strId: Pretend() for strId in "abc"}
    objRound = _play("restart", dicLines)
    assert [objTurn.enmStep for objTurn in objRound.lstTurns] == ["done"] * 3
    assert max(objLine.intMost for objLine in dicLines.values()) == 1
    dicLines = {strId: Pretend() for strId in "abc"}
    _play("restart", dicLines, 0)
    assert max(objLine.intMost for objLine in dicLines.values()) == 3


def test_a_mistake_stops_the_round() -> None:
    """Nobody else goes down when the first one did not come back, unless the user wants that."""
    objRound = _play("restart", {"a": Pretend("The port is taken."), "b": Pretend(), "c": Pretend()})
    assert [objTurn.enmStep for objTurn in objRound.lstTurns] == ["failed", "left out", "left out"]
    assert objRound.lstTurns[0].strNote == "The port is taken."
    assert "1 went wrong" in objRound.words
    objRound = _play("restart", {"a": Pretend("The port is taken."), "b": Pretend()}, blnStop=False)
    assert [objTurn.enmStep for objTurn in objRound.lstTurns] == ["failed", "done"]


class Updated(Pretend):
    """A server that does what the test wants after its update."""

    def __init__(self, fncAfter: Callable[[dict[str, Any]], None] | None = None, *, blnRuns: bool = True) -> None:
        """``fncAfter`` changes its state a moment after the update."""
        super().__init__(blnRuns=blnRuns)
        self.dicMe = {"rights": ["update"]}
        self.dicState |= {"broke": 7.0}
        self.lstAsked: list[str] = []
        self.fncAfter = fncAfter

    async def call(self, strWay: str, strPath: str, dicWith: dict[str, Any] | None = None) -> Any:
        """Writes down what was asked."""
        self.lstAsked.append((dicWith or {})["action"])
        return await super().call(strWay, strPath, dicWith)

    async def _work(self) -> None:
        """The state after each job counts one job more."""
        intJobs = self.dicState["ended"]["number"] + 1
        await super()._work()
        self.dicState = {"running": True, "link": "ready", "broke": 7.0, "ended": {"number": intJobs, "problem": ""}}
        if self.fncAfter is not None and len(self.lstAsked) == 1:
            asyncio.get_running_loop().call_later(0.6, self.fncAfter, self.dicState)


def _update(objFirst: Updated, *, blnBack: bool = True) -> tuple[turns.Round, Updated]:
    """Updates two servers, and watches the first one for a moment."""
    objOther = Updated()
    dicLines = {"a": objFirst, "b": objOther}
    for objLine in dicLines.values():
        objLine.lstBusy = []
    lstTurns = [turns.Turn(strId, strId) for strId in dicLines]
    objRound = turns.Round(turns.BY_ID["update"], lstTurns, {}, 0, False, 1, blnBack)
    asyncio.run(turns.play(objRound, dicLines, lambda: None))
    return objRound, objOther


@pytest.fixture
def soon(monkeypatch: pytest.MonkeyPatch) -> None:
    """A minute of watching takes two seconds, and a server is silent after half a second."""
    monkeypatch.setattr(turns, "LOOKS_EVERY", 0.05)
    monkeypatch.setattr(turns, "SILENT_FOR", 0.5)
    monkeypatch.setattr(turns, "MINUTE", 2.0)


@pytest.mark.usefixtures("soon")
def test_the_others_follow_a_healthy_server() -> None:
    """The first one is updated and watched before anybody else begins."""
    objFirst = Updated()
    objRound, objOther = _update(objFirst)
    assert [objTurn.enmStep for objTurn in objRound.lstTurns] == ["done", "done"]
    assert objFirst.lstAsked == objOther.lstAsked == ["update"]


@pytest.mark.usefixtures("soon")
@pytest.mark.parametrize(
    ("dicLater", "strWords"), [({"broke": 9.0}, "It crashed."), ({"link": "waiting"}, "stopped answering")]
)
def test_a_sick_server_keeps_the_others_away(dicLater: dict[str, Any], strWords: str) -> None:
    """It goes back by itself, and nobody else is updated."""
    objFirst = Updated(lambda dicState: dicState.update(dicLater))
    objRound, objOther = _update(objFirst)
    assert [objTurn.enmStep for objTurn in objRound.lstTurns] == ["failed", "left out"]
    assert strWords in objRound.lstTurns[0].strNote and "went back" in objRound.lstTurns[0].strNote
    assert objFirst.lstAsked == ["update", "undo_update"] and not objOther.lstAsked
    objFirst = Updated(lambda dicState: dicState.update(dicLater))
    _update(objFirst, blnBack=False)
    assert objFirst.lstAsked == ["update"]


@pytest.mark.usefixtures("soon")
def test_a_closed_server_cannot_go_first() -> None:
    """It would say nothing about the update, so nothing is done at all."""
    objFirst = Updated(blnRuns=False)
    objRound, objOther = _update(objFirst)
    assert [objTurn.enmStep for objTurn in objRound.lstTurns] == ["failed", "left out"]
    assert not objFirst.lstAsked and not objOther.lstAsked


def test_nothing_is_done_twice_or_without_the_right() -> None:
    """A server that runs is not started, and one that gave no right is left alone."""
    objRound = _play("start", {"a": Pretend()})
    assert (objRound.lstTurns[0].enmStep, objRound.lstTurns[0].strNote) == ("done", "It was already running.")
    objRound = _play("backup", {"a": Pretend()})
    assert objRound.lstTurns[0].enmStep == "failed"
    assert "right" in objRound.lstTurns[0].strNote


# Two managers


def test_two_managers(pair: Pair) -> None:
    """Linking, seeing, the rights that were given, a job for both, and the end of the link."""
    pair.objFar.up()
    pair.link("moderator")
    until(lambda: pair.far.dicState["link"] == "ready" and pair.near.enmReach is Reach.HERE)
    assert pair.far.strTitle
    assert "talk" in pair.far.setRights
    assert "power" in pair.near.setRights
    assert not pair.part.objBook.linked()[0].strAddress.endswith(":0")
    # The near one has no world yet, and says so in its own words.
    objRound = pair.part.begin("backup", [pair.far.strId, pair.near.strId], blnStop=False)
    until(lambda: objRound.over, 60)
    assert [objTurn.enmStep for objTurn in objRound.lstTurns] == ["done", "failed"]
    assert "no world to back up" in objRound.lstTurns[1].strNote
    lstManagers = pair.host.objManagers.everyone()
    assert len(lstManagers) == 1
    # More rights count from the next connection on, and less at once.
    pair.host.objManagers.set_role(lstManagers[0].strId, "viewer")
    with pytest.raises(LinkError):
        pair.part.ask(pair.far.strId, "POST", "/api/act", {"action": "say", "with": {"message": "Hello"}})
    pair.part.unlink(pair.far.strId)
    until(lambda: not pair.host.objManagers.everyone())
    assert all(objOne.blnHere for objOne in pair.part.everyone())
    assert not pair.objNear.objEngine.objSecrets.get("link.anything")
    assert any("ended its link" in strTitle for strTitle in pair.objFar.titles())


def test_a_round_over_both(pair: Pair) -> None:
    """One restarts, and only when it is back the other one does."""
    pair.objFar.up()
    pair.objNear.up()
    pair.link()
    until(lambda: pair.far.dicState["link"] == pair.near.dicState.get("link") == "ready")
    dblBefore = pair.near.dicState["since"], pair.far.dicState["since"]
    objRound = pair.part.begin("restart", [pair.near.strId, pair.far.strId])
    with pytest.raises(LinkError):
        pair.part.begin("save", [pair.near.strId])
    until(lambda: objRound.over, 90)
    assert [objTurn.enmStep for objTurn in objRound.lstTurns] == ["done", "done"], objRound.lstTurns
    until(lambda: pair.near.dicState["since"] > dblBefore[0] and pair.far.dicState["since"] > dblBefore[1])
    assert pair.far.dicState["since"] > pair.near.dicState["since"]
    until(lambda: any("2 of 2 done" in strTitle for strTitle in pair.objNear.titles()))


def test_shared_bans(pair: Pair, monkeypatch: pytest.MonkeyPatch) -> None:
    """A ban on one server is on both, and so is letting the player in again."""
    monkeypatch.setattr(servers, "_SHARE", 0.5)
    pair.objFar.up()
    pair.objNear.up()
    pair.link()
    until(lambda: pair.far.dicState["link"] == pair.near.dicState.get("link") == "ready")

    def banned(objBench: Bench) -> set[str]:
        """Who is banned."""
        return set(objBench.objEngine.banned())

    pair.objNear.objEngine.ban_id("steam_76561198000000001", "Griefing")
    for objOne in (pair.near, pair.far):
        pair.part.share(objOne.strId, True)
    until(lambda: "steam_76561198000000001" in banned(pair.objFar))
    pair.objFar.objEngine.unban("steam_76561198000000001")
    until(lambda: "steam_76561198000000001" not in banned(pair.objNear))
    time.sleep(1.5)
    assert not banned(pair.objNear) | banned(pair.objFar)


def test_the_events_and_alerts_of_both(pair: Pair) -> None:
    """One log for both, and the alerts of the other one from here. Nothing goes round in circles."""
    objFar, objNear = pair.link(), pair.objNear.objEngine
    pair.objFar.objEngine.announce_event(Kind.CRASHED, "Something far fell over", "With a reason", "error")
    objNear.announce_event(Kind.NOTE, "Something near")
    until(lambda: len({strTitle for strTitle, _objEvent in pair.part.events()}) == 2)
    lstAll = pair.part.events("fell")
    assert [(strTitle, objEvent.strTitle, objEvent.strLevel) for strTitle, objEvent in lstAll] == [
        (objFar.strTitle, "Something far fell over", "error")
    ]
    pair.objNear.enable("notifications")
    until(lambda: objNear.objFeatures.get("notifications"))
    lstSent: list[str] = []
    objNear.objFeatures.get("notifications")._heard = lambda objEvent: lstSent.append(objEvent.strTitle)
    pair.objFar.objEngine.announce_event(Kind.CRASHED, "Too early")
    time.sleep(0.8)
    assert not lstSent
    pair.part.objBook.set_alerts(True)
    pair.objFar.objEngine.announce_event(Kind.CRASHED, "It fell again")
    until(lambda: lstSent)
    assert lstSent == [f"{objFar.strTitle}: It fell again"]
    assert not any("again" in objEvent.strTitle for objEvent in objNear.objHistory.recent())


def test_shared_invited_players(pair: Pair, monkeypatch: pytest.MonkeyPatch) -> None:
    """An invitation counts on both, also while the servers are closed, and so does taking it back."""
    monkeypatch.setattr(servers, "_SHARE", 0.5)
    pair.link()
    until(lambda: pair.near.enmReach is pair.far.enmReach is Reach.HERE)
    objNear, objFar = (objBench.objEngine for objBench in (pair.objNear, pair.objFar))
    objNear.invite("steam_76561198000000001", "Ana")
    objFar.invite("steam_76561198000000002")
    for objOne in (pair.near, pair.far):
        pair.part.share_guests(objOne.strId, True)
    dicBoth = {"steam_76561198000000001": "Ana", "steam_76561198000000002": ""}
    until(lambda: objNear.settings.objGuests.dicAllowed == objFar.settings.objGuests.dicAllowed == dicBoth)
    objFar.uninvite("steam_76561198000000001")
    until(lambda: [*objNear.settings.objGuests.dicAllowed] == ["steam_76561198000000002"])
    pair.part.share_guests(pair.far.strId, False)
    objFar.uninvite("steam_76561198000000002")
    time.sleep(1.2)
    assert objNear.settings.objGuests.dicAllowed


def test_settings_are_copied(pair: Pair) -> None:
    """Only what is different is changed, and the name stays."""
    pair.link()
    until(lambda: pair.near.enmReach is Reach.HERE)
    objNear, objFar = pair.objNear.objEngine, pair.objFar.objEngine
    objNear.change_world_settings({"ExpRate": "3.000000", "ServerName": '"Near"'})
    lstFound = pair.part.differences(pair.near.strId, pair.far.strId, {Part.WORLD})
    assert [objOne.strKey for objOne in lstFound] == ["ExpRate"]
    assert "1 setting changed" in pair.part.copy(pair.near.strId, [pair.far.strId], {Part.WORLD})
    assert objFar.objWorld
    assert float(objFar.objWorld.raw()["ExpRate"]) == 3
    assert "Near" not in objFar.objWorld.raw()["ServerName"]
    assert "already" in pair.part.copy(pair.near.strId, [pair.far.strId], {Part.WORLD})


def test_speed_and_mods_are_copied(pair: Pair, tmp_path: Path) -> None:
    """What is missing or older there is brought, with where it came from. What only the other server has stays."""
    pair.link()
    until(lambda: pair.near.enmReach is Reach.HERE)
    objNear, objFar = pair.objNear.objEngine, pair.objFar.objEngine
    setAll = {Part.SPEED, Part.MODS}

    def put(objEngine: Engine, strName: str, strText: str, strVersion: str = "") -> None:
        """One mod with one file."""
        objFrom = Origin(strName, "nexus", "77", "9", strVersion) if strVersion else Origin(strName)
        objEngine.add_mod(zipped(tmp_path / f"{strName}{strVersion}.zip", {f"{strName}_P.pak": strText}), objFrom)

    put(objFar, "Theirs", "only there")
    put(objFar, "Cool", "old", "1.0")
    put(objNear, "Cool", "new and longer", "1.1")
    put(objNear, "Sleepy", "off")
    objNear.switch_mod(next(objOne for objOne in objNear.shown_mods() if objOne.strName == "Sleepy"), False)
    objNear.change_tuning({"intTickRate": 90, "blnRaisedData": True})

    lstFound = pair.part.differences(pair.near.strId, pair.far.strId, setAll)
    assert [(objOne.strLabel, objOne.varHere, objOne.varThere) for objOne in lstFound] == [
        ("Ticks each second", 90, "Normal"),
        ("More data per player", True, False),
        ("Cool", "1.1", "1.0"),
        ("Sleepy", "Installed", "Missing"),
    ]
    strSaid = pair.part.copy(pair.near.strId, [pair.far.strId], setAll)
    assert "2 settings changed" in strSaid
    assert "2 mods changed" in strSaid
    dicThere = {objOne.strName: objOne for objOne in objFar.shown_mods()}
    assert set(dicThere) == {"Theirs", "Cool", "Sleepy"}
    assert (dicThere["Cool"].strVersion, dicThere["Cool"].on, dicThere["Sleepy"].on) == ("1.1", True, False)
    objKept = dicThere["Cool"].objKept
    assert objKept
    assert (objKept.strSource, objKept.strMod) == ("nexus", "77")
    assert objFar.objTuning
    assert objFar.objTuning.wanted().intTickRate == 90
    assert not pair.part.differences(pair.near.strId, pair.far.strId, setAll)
    assert "already" in pair.part.copy(pair.near.strId, [pair.far.strId], setAll)
    for objEngine in (objNear, objFar):
        assert not list((objEngine.objPaths.pthRoot).rglob("mod-*.zip"))


def test_mods_need_their_right(pair: Pair) -> None:
    """A link that may only look cannot bring anything."""
    pair.link("viewer")
    until(lambda: pair.near.enmReach is Reach.HERE and pair.far.enmReach is Reach.HERE)
    assert not pair.part.differences(pair.near.strId, pair.far.strId, set(Part))
    assert "right" in pair.part.copy(pair.near.strId, [pair.far.strId], set(Part))


def _ask(strAddress: str, strCookie: str = "", **dicMore: str) -> tuple[int, Any, bytes]:
    """Asks like a browser that does not follow by itself."""

    class Stay(urllib.request.HTTPRedirectHandler):
        """Stays where it is."""

        def redirect_request(self, *_varAll: Any) -> None:
            """Never goes elsewhere."""
            return

    dicHeaders = {strName.replace("_", "-"): strValue for strName, strValue in dicMore.items()}
    if strCookie:
        dicHeaders["Cookie"] = strCookie
    bytBody = dicHeaders.pop("body", "").encode() or None
    objAsked = urllib.request.Request(strAddress, bytBody, dicHeaders)
    try:
        with urllib.request.build_opener(Stay).open(objAsked, timeout=20) as objAnswer:
            return objAnswer.status, objAnswer.headers, objAnswer.read()
    except urllib.error.HTTPError as excError:
        return excError.code, excError.headers, excError.read()


def test_the_way_in(pair: Pair) -> None:
    """The site of a linked server opens here, once per word, and only for this browser."""
    pair.link("moderator")
    strEntry = pair.part.open(pair.far.strId)
    strBase = strEntry.split("/?")[0]
    assert _ask(f"{strBase}/")[0] == 403
    intStatus, dicHeaders, _ = _ask(strEntry)
    assert intStatus == 303
    assert _ask(strEntry)[0] == 403
    objCookie = SimpleCookie(dicHeaders["Set-Cookie"])
    strCookie = "; ".join(f"{strName}={objPart.value}" for strName, objPart in objCookie.items())
    intStatus, dicHeaders, bytPage = _ask(f"{strBase}/", strCookie)
    assert intStatus == 200
    assert b"<html" in bytPage
    assert "default-src" in dicHeaders["Content-Security-Policy"]
    # Packed answers come through as they are, and somebody who cannot unpack them gets them plain.
    _, dicHeaders, bytPacked = _ask(f"{strBase}/site/site.js", strCookie, Accept_Encoding="gzip")
    assert dicHeaders["Content-Encoding"] == "gzip"
    _, dicHeaders, bytPlain = _ask(f"{strBase}/site/site.js", strCookie, Accept_Encoding="identity")
    assert "Content-Encoding" not in dicHeaders and gzip.decompress(bytPacked) == bytPlain
    dicMe = json.loads(_ask(f"{strBase}/api/me", strCookie)[2])
    assert dicMe["linked"]
    assert not dicMe["needs_two_step"]
    assert _ask(f"{strBase}/api/me", strCookie, Host="evil.example:80")[0] == 421
    dicPage = {"Content_Type": "application/json", "X_Palworld_Site": "1"}
    strBody = json.dumps({"action": "stop", "with": {}})
    strHost = strBase.removeprefix("http://")
    assert _ask(f"{strBase}/api/act", strCookie, body=strBody, Origin="http://evil.example", **dicPage)[0] == 403
    assert (
        _ask(f"{strBase}/api/act", strCookie, body=strBody, Origin=f"http://{strHost}", Content_Type="application/json")[0]
        == 403
    )
    # It got through, but a moderator may not stop a server.
    intStatus, _, bytSaid = _ask(f"{strBase}/api/act", strCookie, body=strBody, Origin=strBase, **dicPage)
    assert intStatus == 403, bytSaid


def test_another_computer_at_the_address(pair: Pair, monkeypatch: pytest.MonkeyPatch) -> None:
    """When another certificate answers, the key is never sent."""
    pair.link()
    until(lambda: pair.far.enmReach is Reach.HERE)
    lstAsked: list[str] = []
    fncFetch = line.fetch

    async def listen(objSession: Any, strWay: str, strAddress: str, *varMore: Any, **dicMore: Any) -> Any:
        """Writes down every question."""
        lstAsked.append(strAddress)
        return await fncFetch(objSession, strWay, strAddress, *varMore, **dicMore)

    monkeypatch.setattr(line, "fetch", listen)
    # The far one forgets its links, as if somebody else sat at its address.
    pair.host.objManagers._objKept.lstManagers.clear()
    pair.site.stop()
    until(lambda: pair.far.enmReach is Reach.AWAY)
    pair.site.start()
    pair.part.look_now()
    until(lambda: pair.far.enmReach is Reach.REFUSED)
    objPlace = pair.part._dicLines[pair.far.strId].objPlace
    assert objPlace
    lstFar = [strAddress for strAddress in lstAsked if strAddress.startswith(objPlace.strAddress)]
    assert lstFar
    assert all("/api/link/proof" in strAddress for strAddress in lstFar), lstFar


def test_a_silent_computer_is_reported_once(pair: Pair, monkeypatch: pytest.MonkeyPatch) -> None:
    """Three minutes without an answer are worth an alert, and so is that it is back."""
    monkeypatch.setattr(servers, "_SILENT", 1.0)
    pair.link()
    until(lambda: pair.part._setSeen)
    pair.site.stop()
    until(lambda: any(objEvent.strKind == Kind.UNREACHABLE for objEvent in pair.objNear.lstEvents))
    pair.site.start()
    pair.part.look_now()
    until(lambda: any("answers again" in strTitle for strTitle in pair.objNear.titles()))
    assert sum(objEvent.strKind == Kind.UNREACHABLE for objEvent in pair.objNear.lstEvents) == 1


def test_the_switch_is_off_at_first(bench: Bench) -> None:
    """Nobody can link to a manager before its user allows it, and nothing of this is loaded."""
    assert not AppSettings().objSite.blnManagers
    assert "servers" not in {strId for strId, blnOn in AppSettings().dicFeatures.items() if blnOn}
    assert isinstance(bench.objEngine, Engine)
    assert not bench.objEngine.objDoor.open
    assert HERE == "here:"


def test_the_limit_is_for_visitors_and_not_for_managers(tmp_path: Path) -> None:
    """A stranger who asks too much has to wait. A manager with a right key takes its questions out of the count."""
    objShield = Shield(
        tmp_path / "blocks.json", SiteSettings(strReach="world", intPerMinute=60), lambda _strNet, _strWhy: None
    )
    objStranger, objManager = ipaddress.ip_address("203.0.113.1"), ipaddress.ip_address("203.0.113.2")
    for _intTime in range(200):
        assert not objShield.look(objManager, "/api/state").intStatus
        objShield.uncount(objManager)
    lstSaid = [objShield.look(objStranger, "/api/state").intStatus for _intTime in range(80)]
    assert lstSaid[:60] == [0] * 60 and lstSaid[-1] == 429


def test_a_world_moves_with_one_short_stop(pair: Pair) -> None:
    """The far one gets the world and opens it. The near one stays closed and keeps everything."""
    objNear, objFar = pair.objNear, pair.objFar
    objNear.up()
    pair.link()
    until(lambda: pair.near.dicState.get("link") == "ready")
    pthWorld = next(objNear.objEngine.objLayout.worlds.iterdir())
    (pthWorld / "Players").mkdir(exist_ok=True)
    (pthWorld / "Players" / "moved.sav").write_bytes(b"she built a castle")
    objRound = pair.part.move(pair.near.strId, pair.far.strId, 0)
    with pytest.raises(LinkError):
        pair.part.move(pair.near.strId, pair.far.strId, 0)
    until(lambda: objRound.over, 120)
    assert objRound.lstTurns[0].enmStep == "done", objRound.lstTurns
    assert (
        objFar.objEngine.objLayout.worlds / pthWorld.name / "Players" / "moved.sav"
    ).read_bytes() == b"she built a castle"
    until(lambda: pair.far.dicState["running"] and not pair.near.dicState["running"])
    assert pthWorld.is_dir()
    assert any("World moved" in strTitle for strTitle in objNear.titles())


def test_a_move_that_fails_gives_the_players_their_server_back(pair: Pair, monkeypatch: pytest.MonkeyPatch) -> None:
    """The world never arrives, so the old server opens again."""
    pair.objNear.up()
    pair.link()
    until(lambda: pair.near.dicState.get("link") == "ready")

    async def broken(*_varAsked: Any) -> None:
        """The line breaks in the middle of the file."""
        raise LinkError("The connection was cut off.")

    monkeypatch.setattr(Line, "give", broken)
    objRound = pair.part.move(pair.near.strId, pair.far.strId, 0)
    until(lambda: objRound.over, 120)
    (objTurn,) = objRound.lstTurns
    assert (objTurn.enmStep, objTurn.strNote) == ("failed", "The connection was cut off. The server runs where it was.")
    until(lambda: pair.near.dicState["running"])


def test_a_move_needs_the_right(pair: Pair) -> None:
    """Somebody who may only look cannot put a world there."""
    pair.link("viewer")
    until(lambda: pair.near.enmReach is Reach.HERE)
    with pytest.raises(LinkError, match="not given the right"):
        pair.part.move(pair.near.strId, pair.far.strId, 0)


def test_only_backups_come_in(pair: Pair, tmp_path: Path) -> None:
    """Another name, or something that is no world, is refused."""
    pair.link()
    objLine = pair.part._need(pair.far.strId)
    (tmp_path / "x").write_bytes(b"no world")

    def give(strName: str) -> None:
        """Sends the file under a name."""
        pair.part._wait(objLine.give("/api/backups/upload", {"name": strName}, tmp_path / "x"))

    for strName in ("holiday.zip", "../20260101-000000-manual.zip"):
        with pytest.raises(LinkError):
            give(strName)
    pthFolder = pair.objFar.objEngine.backup_folder
    assert not pthFolder.is_dir() or not any(pthFolder.iterdir())


def test_a_spare_server_takes_over_and_gives_back(pair: Pair, monkeypatch: pytest.MonkeyPatch) -> None:
    """It gets a copy, opens when the other computer is silent, and keeps that one closed when it is back."""
    monkeypatch.setattr(servers, "_SILENT", 0.5)
    monkeypatch.setattr(servers.Servers, "_online", staticmethod(lambda: True))
    objNear, objFar = pair.objNear, pair.objFar
    objFar.up()
    pair.link()
    until(lambda: pair.far.dicState.get("link") == "ready" and pair.near.enmReach is Reach.HERE)
    pthWorld = next(objFar.objEngine.objLayout.worlds.iterdir())
    (pthWorld / "Players").mkdir(exist_ok=True)
    (pthWorld / "Players" / "ada.sav").write_bytes(b"a castle")
    strFar, strNear = pair.far.strId, pair.near.strId
    pair.part.set_spare(strFar, Spare(strFar, strNear, intSilent=1))
    objBook = pair.part.objBook
    until(lambda: objBook.spare_of(strFar).strCopy and objBook.spare_of(strFar).blnRan, 60)
    # Its computer is gone. A minute is long for a test.
    objBook.spare_of(strFar).intSilent = 0.01
    pair.site.stop()
    until(lambda: objBook.spare_of(strFar).blnTook, 90)
    until(lambda: objNear.objEngine.objSnapshot.running)
    assert (objNear.objEngine.objLayout.worlds / pthWorld.name / "Players" / "ada.sav").read_bytes() == b"a castle"
    assert any("took over" in strTitle for strTitle in objNear.titles())
    # It comes back, and its server still runs: two copies of one world must not live on.
    pair.site.start()
    pair.part.look_now()
    until(lambda: not objFar.objEngine.objSnapshot.running, 60)
    until(lambda: any("was closed, because" in strTitle for strTitle in objNear.titles()))
    until(lambda: pair.far.enmReach is Reach.HERE and pair.near.dicState.get("link") == "ready" and not pair.part.busy)
    objRound = pair.part.move(strNear, strFar, 0)
    until(lambda: objRound.over, 120)
    assert objRound.lstTurns[0].enmStep == "done", objRound.lstTurns
    until(lambda: not objBook.spare_of(strFar).blnTook)


@pytest.mark.parametrize("strWhy", ["closed", "offline"])
def test_a_spare_server_stays_closed(pair: Pair, monkeypatch: pytest.MonkeyPatch, strWhy: str) -> None:
    """When the other one was closed on purpose, or when it is this computer that is cut off."""
    monkeypatch.setattr(servers, "_SILENT", 0.5)
    monkeypatch.setattr(servers.Servers, "_online", staticmethod(lambda: strWhy == "closed"))
    pair.link()
    until(lambda: pair.far.dicState and pair.near.enmReach is Reach.HERE)
    strFar = pair.far.strId
    pair.part.set_spare(strFar, Spare(strFar, pair.near.strId, intSilent=1, strCopy="x", blnRan=strWhy == "offline"))
    until(lambda: pair.part._setSeen)
    objSpare = pair.part.objBook.spare_of(strFar)
    until(lambda: objSpare.dblLooked)
    pair.site.stop()
    until(lambda: strFar in pair.part._setSilent)
    objSpare.intSilent, objSpare.blnRan = 0.01, strWhy == "offline"
    time.sleep(3)
    assert not objSpare.blnTook
    assert not pair.objNear.objEngine.objSnapshot.running
