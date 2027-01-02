"""The servers of other games on the control panel: what the page shows, every change, and what it refuses."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

from conftest import Bench, until
from test_games_server import add_standin, games  # noqa: F401 - the fixture is used by its name
from test_site_server import PASSWORD, Browser, Open
from xkpal.core.access import Role
from xkpal.core.games import catalog
from xkpal.core.games.server import OFF, ON, GameServer


@pytest.fixture
def shown(bench: Bench, games: Any, tmp_path: Path) -> tuple[Open, GameServer]:  # noqa: F811
    """An open control panel, and one server with the stand-in."""
    objOpen = Open(bench, tmp_path)
    return objOpen, add_standin(games, tmp_path / "mine")


def send(objBrowser: Browser, strWhat: str, objServer: GameServer, **dicMore: Any) -> tuple[int, dict[str, Any]]:
    """One change to a server."""
    return objBrowser.ask("POST", f"/api/games/{strWhat}", {"id": objServer.objOwn.strId} | dicMore)


def read(objBrowser: Browser, strWhat: str, objServer: GameServer) -> dict[str, Any]:
    """One answer about a server."""
    return objBrowser.ask("GET", f"/api/games/{strWhat}?id={objServer.objOwn.strId}")[1]


def _idle(objServer: GameServer, strState: str) -> None:
    """Waits until it is so, and nothing is being done any more. The engine gives it its turns."""
    until(lambda: objServer.strState == strState and objServer.objTask is None, 20)


def test_the_page_starts_speaks_and_stops(shown: tuple[Open, GameServer]) -> None:
    """Everything a day needs, and nothing about the folder."""
    objOpen, objServer = shown
    objBrowser = objOpen.browser("owner")
    assert "games" in objBrowser.ask("GET", "/api/me")[1]["pages"]
    dicAll = objBrowser.ask("GET", "/api/games")[1]
    (dicRow,) = dicAll["servers"]
    assert (dicRow["name"], dicRow["state"], dicRow["on"], dicRow["there"]) == ("My world", OFF, False, True)
    assert objServer.objOwn.strFolder not in str(dicAll)
    assert send(objBrowser, "turn", objServer, what="start")[0] == 200
    _idle(objServer, ON)
    assert send(objBrowser, "tell", objServer, text="join Mia")[0] == 200
    until(lambda: objBrowser.ask("GET", "/api/games")[1]["servers"][0]["names"] == ["Mia"], 20)
    until(lambda: [dicOne["name"] for dicOne in read(objBrowser, "ranking", objServer)["ranking"]] == ["Mia"], 20)
    assert any("Mia joined" in strLine for strLine in read(objBrowser, "console", objServer)["lines"])
    assert send(objBrowser, "act", objServer, what="say", text="Hello")[0] == 200
    until(lambda: any("[Server] Hello" in strLine for strLine in objServer.lstLines))
    assert send(objBrowser, "act", objServer, what="save-all", text="")[0] == 400
    assert send(objBrowser, "act", objServer, what="ban", text="Mia", why="threw things")[0] == 200
    (dicRow,) = objBrowser.ask("GET", "/api/games")[1]["servers"]
    assert [dicRow["banned"][0][0], dicRow["banned"][0][2]] == ["Mia", "threw things"] and "unban" in dicRow["can"]
    assert send(objBrowser, "act", objServer, what="unban", text="Mia")[0] == 200
    assert objBrowser.ask("GET", "/api/games")[1]["servers"][0]["banned"] == []
    assert send(objBrowser, "turn", objServer, what="copy")[0] == 200
    until(lambda: objServer.objTask is None)
    (dicCopy,) = read(objBrowser, "copies", objServer)["copies"]
    assert dicCopy["why"] == "Manual"
    assert send(objBrowser, "restore", objServer, copy=dicCopy["id"])[0] == 200
    _idle(objServer, ON)
    assert send(objBrowser, "turn", objServer, what="stop")[0] == 200
    _idle(objServer, OFF)
    assert send(objBrowser, "turn", objServer, what="explode")[0] == 400
    assert objBrowser.ask("POST", "/api/games/turn", {"id": "nobody", "what": "start"})[0] == 400
    assert send(objBrowser, "turn", objServer, what="another")[0] == 200
    until(lambda: len(objBrowser.ask("GET", "/api/games")[1]["servers"]) == 2, 20)


def test_settings_from_afar(shown: tuple[Open, GameServer]) -> None:
    """What stands in the game's own files can be changed. Free words for the start of a program cannot."""
    objOpen, objServer = shown
    objBrowser = objOpen.browser("owner")
    dicFields = {dicOne["id"]: dicOne for dicOne in read(objBrowser, "form", objServer)["fields"]}
    assert dicFields["motd"]["kind"] == "text"
    assert send(objBrowser, "save", objServer, settings={"motd": "From afar"})[0] == 200
    assert "motd=From afar" in (objServer.root / "server.properties").read_text("utf-8")
    assert send(objBrowser, "save", objServer, settings={"Jar": "evil.jar"})[0] == 400
    assert send(objBrowser, "save", objServer, settings={"motd": "two\nlines"})[0] == 400
    assert send(objBrowser, "save", objServer, settings="nothing")[0] == 400


def test_no_game_lets_free_words_into_its_start_line() -> None:
    """For every game: what can be typed from afar never becomes a word behind its program."""
    from xkpal.core.site.answers.games import _open_here

    for objGame in catalog.all_games():
        strLine = f"{objGame.line} {' '.join(objGame.surroundings.values())}"
        for objField in _open_here(objGame):
            if objField.strKind not in ("yes", "choice", "number"):
                assert not objField.blnStart, f"{objGame.strId} {objField.strId}"
                assert f"{{{{{objField.strId}}}}}" not in strLine, f"{objGame.strId} {objField.strId}"


def test_adding_one_from_afar(shown: tuple[Open, GameServer]) -> None:
    """Only into a folder that the app makes, and only with the rules agreed to."""
    objOpen, _objServer = shown
    objBrowser, objPart = objOpen.browser("owner"), objOpen.objEngine.objFeatures.get("games")
    dicOffered = objBrowser.ask("GET", "/api/games/offered")[1]
    assert ["minecraft-java", "Minecraft Java Edition"] in dicOffered["games"]
    assert not any(catalog.of(strId).needs_account for strId, _strName in dicOffered["games"])
    dicNew = {"game": "minecraft-java", "name": "Second"}
    assert objBrowser.ask("POST", "/api/games/add", dicNew)[0] == 400
    assert objBrowser.ask("POST", "/api/games/add", dicNew | {"agreed": True})[0] == 200
    objNew = next(objOne for objOne in objPart.dicServers.values() if objOne.objOwn.strName == "Second")
    assert objNew.root.is_relative_to(objPart.pthOwn)
    assert objBrowser.ask("POST", "/api/games/add", {"game": "nonsense"})[0] == 400
    until(lambda: objNew.objTask is None)
    shutil.rmtree(objNew.root)


def test_only_people_with_the_right_get_in(shown: tuple[Open, GameServer]) -> None:
    """A moderator of the Palworld server has nothing to do with the others."""
    objOpen, objServer = shown
    assert objOpen.browser("moderator").ask("GET", "/api/games")[0] == 403
    objOpen.objEngine.settings.objAccess.lstRoles.append(Role("play", "Games", ["view", "games"]))
    objOpen.host.objPeople.add("The play", "play", PASSWORD)
    assert read(objOpen.browser("play"), "console", objServer)["lines"] == []


def test_mods_can_only_be_turned_on_and_off(shown: tuple[Open, GameServer]) -> None:
    """New ones come from the app, because a mod is a program."""
    objOpen, objServer = shown
    objServer.objOwn.dicChosen["Maker"] = "paper"
    objBrowser = objOpen.browser("owner")
    assert read(objBrowser, "mods", objServer) == {"mods": [], "missing": ""}
    (objServer.root / "plugins").mkdir()
    (objServer.root / "plugins" / "Kits.jar").write_bytes(b"1")
    assert send(objBrowser, "mod", objServer, mod="Kits", on=False) == (200, {"said": "Saved."})
    assert read(objBrowser, "mods", objServer)["mods"] == [{"name": "Kits", "on": False, "size": 1}]
    assert (objServer.root / "plugins" / "Kits.jar.disabled").exists()
    assert send(objBrowser, "mod", objServer, mod="../server", on=False)[0] == 400


def test_the_rules_for_players(shown: tuple[Open, GameServer]) -> None:
    """The same ones as in the app, and they count at once."""
    objOpen, objServer = shown
    objBrowser = objOpen.browser("owner")
    dicSaid = read(objBrowser, "rules", objServer)
    dicAll = {dicOne["id"]: dicOne for dicOne in dicSaid["fields"]}
    assert dicAll["intRankLow"]["high"] == 50 and ["ban", "Warn, then ban"] in dicAll["strRankThen"]["choices"]
    assert "{player}, your rank is {rank}" in dicAll["say.rank"]["help"] and "{address}" in dicSaid["gaps"]
    assert send(objBrowser, "rule", objServer, settings={"intRankLow": "20", "say.welcome": "Hello {player}"})[0] == 200
    assert objServer.objOwn.intRankLow == 20 and objServer.objOwn.dicSayings["welcome"] == "Hello {player}"
    assert (
        send(objBrowser, "rule", objServer, settings={"strCheaters": "ban"})[0] == 400
        and objServer.objOwn.strCheaters == "tell"
    )
