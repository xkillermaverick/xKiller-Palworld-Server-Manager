"""What the app does about a server of another game on its own: sleep, wake, new versions, copies, and bans on all of them."""

from __future__ import annotations

import json
import socket
import time
from pathlib import Path
from typing import Any

import pytest

from conftest import free_port, until
from test_games_server import _run, _wait, add_standin, games, mine  # noqa: F401 - the fixtures are used by their names
from xkpal.core import steamcmd
from xkpal.core.games import asking, catalog, door, reasons, workshop
from xkpal.core.games.server import ASLEEP, OFF, ON, GameError
from xkpal.core.site.design.values import Values
from xkpal.core.steamcmd import SteamError
from xkpal.core.tasks import Task
from xkpal.core.websites import copies

_MANIFEST = '"AppState"\n{{\n\t"buildid"\t\t"{0}"\n\t"UserConfig"\n\t{{\n\t\t"BetaKey"\t\t"{1}"\n\t}}\n}}\n'


def _asleep(objServer: Any) -> None:
    """Lets it run, and then sleep."""
    objServer.objOwn.intSleep = 5
    _run(objServer)
    assert _wait(objServer, lambda: objServer.objCare.tells)
    objServer.objCare.dblBusy -= 600
    assert _wait(objServer, lambda: objServer.state == ASLEEP and objServer.objTask is None), objServer.strProblem
    assert _wait(objServer, lambda: objServer.objCare._objDoor is not None)


def test_an_empty_server_sleeps_and_wakes(mine: Any) -> None:  # noqa: F811
    """Its place in Minecraft's list says that it sleeps. Looking does not wake it, and joining does."""
    _asleep(mine)
    assert mine.objOwn.blnOn and not mine.objRunner.running
    objSeen = asking.look(mine.objGame, mine.port)
    assert objSeen is not None and (objSeen.intPlayers, objSeen.intMost) == (0, mine.most)
    time.sleep(0.5)
    assert not mine.objCare._objDoor.blnKnocked
    bytHello = b"\0" + asking.packed(770) + b"\x01a" + b"\x63\xdd" + b"\x02"
    with socket.create_connection(("127.0.0.1", mine.port), timeout=5) as sckOne:
        sckOne.sendall(asking.packed(len(bytHello)) + bytHello)
        bytSaid = sckOne.recv(1000)
    assert json.loads(bytSaid[3:])["text"] == "The server wakes up. Try again in a minute."
    assert _wait(mine, lambda: mine.strState == ON and mine.objTask is None), mine.strProblem
    assert not mine.objOwn.blnAsleep and mine.objCare._objDoor is None


def test_nobody_is_sent_to_bed(mine: Any) -> None:  # noqa: F811
    """Somebody plays, or nobody knows who does."""
    mine.objOwn.intSleep = 5
    _run(mine)
    mine.objRunner.press("join Mia")
    assert _wait(mine, lambda: mine.players == 1)
    mine.objCare.dblBusy -= 600
    mine.objCare.on(time.time())
    assert mine.objTask is None
    mine.objRunner.press("leave Mia")
    assert _wait(mine, lambda: not mine.players)
    mine.objNow, mine._dblStarted = None, 0.0
    assert not mine.objCare.tells, "the app found it again and does not know who was there before"
    mine.objCare.dblBusy -= 600
    mine.objCare.on(time.time())
    assert mine.objTask is None


def test_somebody_else_may_end_its_sleep(games: Any, mine: Any) -> None:  # noqa: F811
    """Stop is stop, and a closed app has no door."""
    _asleep(mine)
    games.stop()
    assert mine.objCare._objDoor is None and mine.objOwn.blnAsleep
    mine.want(False)
    assert _wait(mine, lambda: mine.objTask is None)
    assert mine.state == OFF and not mine.objOwn.blnAsleep and not mine.objOwn.blnOn


def test_the_door() -> None:
    """One packet or a line without a word is somebody who searches the internet. Trying again and again is a game."""
    intPort = free_port()
    objDoor = door.Door([(intPort, "both")])
    try:
        sckOne = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sckOne.sendto(b"hello", ("127.0.0.1", intPort))
        with socket.create_connection(("127.0.0.1", intPort), timeout=5) as sckWeb:
            sckWeb.sendall(b"GET / HTTP/1.1\r\n\r\n")
        time.sleep(0.7)
        assert not objDoor.blnKnocked
        for _intAt in range(3):
            sckOne.sendto(b"hello", ("127.0.0.1", intPort))
            time.sleep(0.1)
        until(lambda: objDoor.blnKnocked)
    finally:
        objDoor.close()
        sckOne.close()
    objAgain = door.Door([(intPort, "tcp")])
    with socket.create_connection(("127.0.0.1", intPort), timeout=5) as sckGame:
        sckGame.sendall(b"Terraria279")
    until(lambda: objAgain.blnKnocked)
    objAgain.close()


def _own(pthRoot: Path) -> dict[str, str]:
    """What a host says about a game of their own."""
    pthRoot.mkdir()
    pthProgram = pthRoot / "server.sh"
    pthProgram.write_text(
        '#!/bin/sh\necho "Words: $*"\nwhile read line; do [ "$line" = quit ] && exit 0; echo "$line"; done\n'
    )
    pthProgram.chmod(0o755)
    strPort = str(free_port())
    return {"name": "My game", "program": "server.sh", "line": "-port {port} -x", "port": strPort, "stop": "quit"}


def test_a_game_that_is_not_on_the_list(games: Any, tmp_path: Path) -> None:  # noqa: F811
    """It starts with its port and ends with its own word, and comes back after the app was closed."""
    dicOwn = _own(tmp_path / "own")
    for strKey, strIs in (("program", "../x"), ("program", "/bin/sh"), ("port", "70000"), ("steam", "abc"), ("name", "")):
        with pytest.raises(GameError):
            games.add(catalog.own(dicOwn | {strKey: strIs}), "", str(tmp_path / "own"), dicOwn=dicOwn | {strKey: strIs})
    objServer = games.add(catalog.own(dicOwn), "Mine", str(tmp_path / "own"), dicOwn=dicOwn)
    objServer.want(True)
    assert _wait(objServer, lambda: any("Words" in strLine for strLine in objServer.lstLines)), objServer.strProblem
    assert f"Words: -port {dicOwn['port']} -x" in objServer.lstLines
    with pytest.raises(GameError, match="Stop it first"):
        games.explain(objServer, dicOwn)
    objServer.want(False)
    assert _wait(objServer, lambda: objServer.strState == OFF and objServer.objTask is None)
    games.explain(objServer, dicOwn | {"line": "-other"})
    objNew = games.dicServers[objServer.objOwn.strId]
    assert objNew is not objServer and objNew.objGame.line == "-other" and objNew.objGame.strId == "own-my-game"


def test_new_versions(games: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Told once, and brought when nobody plays. One that does not arrive is not tried again every hour."""
    dicOwn = _own(tmp_path / "own") | {"steam": "123"}
    objServer = games.add(catalog.own(dicOwn), "Mine", str(tmp_path / "own"), dicOwn=dicOwn)
    pthManifest = objServer.root / "steamapps" / "appmanifest_123.acf"
    pthManifest.parent.mkdir()
    pthManifest.write_text(_MANIFEST.format(10, "public-test"))
    assert steamcmd.installed(objServer.root, 123) == ("10", "public-test")
    lstAsked: list[tuple[int, str]] = []
    monkeypatch.setattr(
        type(objServer.objEngine.steamcmd),
        "latest_build",
        lambda _objSelf, _objTask, intApp, strBranch: lstAsked.append((intApp, strBranch)) or "11",
    )
    objServer.objCare._look()
    assert lstAsked == [(123, "")] and objServer.objCare.strNewer == "11"
    lstDone: list[str] = []
    monkeypatch.setattr(objServer, "update", lambda: lstDone.append("update") or True)
    monkeypatch.setattr(objServer, "close_at", lambda _dblAt, strDo: lstDone.append(strDo))
    objServer.objCare.on(time.time())
    assert not lstDone, "only told"
    objServer.objOwn.strNewVersion = "empty"
    objServer.objCare.on(time.time())
    assert not lstDone, "nobody knows if somebody plays"
    objServer.objNow = asking.Now(intPlayers=0)
    objServer.objCare.on(time.time())
    assert lstDone == ["update"] and not objServer.objCare.strNewer
    objServer.objCare._look()
    assert not objServer.objCare.strNewer
    objServer.objCare._strBrought, objServer.objOwn.strNewVersion = "", "always"
    objServer.objNow = asking.Now(intPlayers=2)
    objServer.objCare._look()
    objServer.objCare.on(time.time())
    assert lstDone == ["update", "update"]


def test_another_version_at_steam(monkeypatch: pytest.MonkeyPatch) -> None:
    """Whoever goes back to the usual one has to say so, and nothing else gets into the command."""
    assert steamcmd.branch_words("", "") == steamcmd.branch_words("", "public") == []
    assert steamcmd.branch_words("", "public-test") == ["-beta", "public"]
    assert steamcmd.branch_words("public-test open!", "") == ["-beta", "public-test", "-betapassword", "open!"]
    for strBad in ("+quit", "-validate", 'a "b"', "a b +quit"):
        with pytest.raises(SteamError):
            steamcmd.branch_words(strBad, "")
    strSaid = '"branches"\n{\n"public"\n{\n"buildid" "1"\n}\n"public-test"\n{\n"buildid" "2"\n"pwdrequired" "1"\n}\n}'
    assert (steamcmd.public_build(strSaid), steamcmd.public_build(strSaid, "public-test")) == ("1", "2")
    monkeypatch.setattr(steamcmd.SteamCmd, "ensure", lambda *_lstWith: None)
    monkeypatch.setattr(steamcmd.SteamCmd, "_run", lambda *_lstWith, **_dicMore: (0, strSaid.splitlines()))
    objSteam = steamcmd.SteamCmd(Path("nowhere"))
    assert objSteam.versions(Task("Looking"), 1) == ["public-test"]
    assert objSteam.latest_build(Task("Looking"), 1, "public-test secret") == "2"


def test_another_version_begins_with_a_backup(games: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Only when the version is another one, because an older one may not read the world any more."""
    dicOwn = _own(tmp_path / "own") | {"steam": "123"}
    objServer = games.add(catalog.own(dicOwn), "Mine", str(tmp_path / "own"), dicOwn=dicOwn)
    (objServer.root / "save").mkdir()
    (objServer.root / "save" / "world").write_bytes(b"ours")
    objServer.objOwn.strWorld = "save"
    lstAsked: list[str] = []
    monkeypatch.setattr(
        type(objServer.objEngine.steamcmd), "install_game", lambda *_lstWith, strBranch: lstAsked.append(strBranch)
    )
    objServer._install(Task("Updating"))
    assert not copies.all_in(objServer.kept)
    objServer.objOwn.strBranch = "v2.6"
    objServer._install(Task("Updating"))
    assert lstAsked == ["", "v2.6"] and len(copies.all_in(objServer.kept)) == 1


def test_a_copy(games: Any, mine: Any) -> None:  # noqa: F811
    """With its world and its settings, on ports of its own, and off."""
    (mine.root / "world").mkdir()
    (mine.root / "world" / "level.dat").write_bytes(b"ours")
    mine.objOwn.strChannel, mine.objOwn.dicChosen["Motd"] = "123", "Hi"
    assert games.copy(mine)
    until(lambda: len(games.dicServers) == 2 and mine.objTask is None)
    objNew = next(objServer for objServer in games.dicServers.values() if objServer is not mine)
    assert (objNew.root / "world" / "level.dat").read_bytes() == b"ours"
    assert objNew.objOwn.strName == "My world 2" and objNew.root != mine.root and objNew.there
    assert objNew.port != mine.port and objNew.objOwn.dicChosen["Motd"] == "Hi"
    assert not objNew.objOwn.strChannel and mine.objOwn.strChannel == "123"
    _run(mine)
    with pytest.raises(GameError, match="Stop it first"):
        games.copy(mine)


def test_a_ban_on_all_of_them(games: Any, mine: Any, tmp_path: Path) -> None:  # noqa: F811
    """Only where the host wants it. One that is off does it once it runs."""
    objOther, objThird = add_standin(games, tmp_path / "other"), add_standin(games, tmp_path / "third")
    mine.objOwn.strBans = objOther.objOwn.strBans = "all"
    _run(mine)
    mine.act("ban", "Mia Sue")
    mine.act("ban", "Ben")
    mine.act("unban", "Ben")
    assert objOther.objOwn.lstBanLater == ["ban Mia Sue", "unban Ben"] and not objThird.objOwn.lstBanLater
    lstTold: list[str] = []
    objOther._tell = lstTold.append
    _run(objOther)
    assert _wait(objOther, lambda: not objOther.objOwn.lstBanLater)
    assert lstTold[:2] == ["ban Mia Sue", "pardon Ben"]


def test_why_it_ended(mine: Any) -> None:  # noqa: F811
    """In words that somebody understands who never read a log."""
    for strLine, strWhy in (
        ("java.lang.OutOfMemoryError: Java heap space", "It ran out of memory."),
        ("**** FAILED TO BIND TO PORT!", "Another program uses one of its ports."),
        ("java.lang.UnsupportedClassVersionError: net/minecraft/Main", "It needs another version of Java."),
        ("./server: /lib/libc.so.6: version `GLIBC_2.38' not found", "It needs a newer version of Linux."),
        (
            "net.fabricmc.loader.impl.discovery.ModResolutionException",
            "A mod does not fit. Turn off the one that came last.",
        ),
        ("Mia left the game", ""),
    ):
        assert reasons.why(["Starting", strLine], 1) == strWhy
    _run(mine)
    mine.objOwn.blnAgain = False
    mine.objRunner.press("raw java.net.BindException: Address already in use")
    mine.objRunner.press("crash")
    assert _wait(mine, lambda: mine.strState == OFF)
    assert mine.strProblem == "Another program uses one of its ports."


def test_collections(monkeypatch: pytest.MonkeyPatch) -> None:
    """One number becomes many, also one inside of another. Without Steam it stays as it is."""
    dicInside = {"1": [("2", 0), ("3", 2)], "3": [("4", 0), ("2", 0)]}

    def answer(_strUrl: str, *, bytBody: bytes, **_dicMore: Any) -> bytes:
        """What Steam would say."""
        lstAll = [
            {
                "publishedfileid": strOne,
                "children": [{"publishedfileid": strIn, "filetype": intIs} for strIn, intIs in lstIn],
            }
            for strOne, lstIn in dicInside.items()
            if f"={strOne}".encode() in bytBody.replace(b"collectioncount=1&", b"")
        ]
        return json.dumps({"response": {"collectiondetails": [*lstAll, {"publishedfileid": "9", "result": 9}]}}).encode()

    monkeypatch.setattr(workshop, "fetch_bytes", answer)
    assert workshop.opened(["9", "1"]) == ["9", "2", "4"]
    monkeypatch.setattr(workshop, "fetch_bytes", lambda *_lstWith, **_dicMore: b"<html>")
    assert workshop.opened(["9", "1"]) == ["9", "1"]
    assert workshop.opened([]) == []


def test_players_vote(mine: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """Only when the host allows it, only who plays, each once, and never about the team."""
    monkeypatch.setitem(vars(mine.objGame), "actions", (("Next map", "skip-it"),))
    _run(mine)
    for strName in ("Mia", "Ben", "Ana", "Boss"):
        mine.objRunner.press(f"join {strName}")
    assert _wait(mine, lambda: len(mine.names) == 4)
    lstDone: list[str] = []
    monkeypatch.setattr(mine, "_tell", lambda strLine: lstDone.append(strLine) or "")
    objVotes = mine._objVotes
    assert not objVotes.heard("Mia", "!votekick Ben"), "nobody allowed it"
    mine.objOwn.strVotes, mine.objOwn.lstTrusted = "all", ["boss"]
    for strWho, strText in (("Mia", "!votekick Boss"), ("Mia", "!votekick Mia"), ("Eve", "!votekick Ben"), ("Mia", "!yes")):
        objVotes.heard(strWho, strText)
    assert not lstDone
    mine._wrote("Mia", "!votekick be")
    assert lstDone == ["say Mia wants to remove Ben. Type !yes to agree. Votes needed: 3."]
    for strWho in ("Ana", "Ana", "Ben", "Eve"):
        objVotes.heard(strWho, "!YES")
    assert len(lstDone) == 1, "Ana once, and Ben has no say"
    objVotes.heard("Boss", "!yes")
    assert lstDone[1:] == ["kick Ben"]
    objVotes.look(time.time())
    assert lstDone[2:] == ["kick Ben"], "he came back at once"
    objVotes.look(time.time() + 700)
    assert not objVotes.dicOut and len(lstDone) == 3
    objVotes.heard("Mia", "!skip")
    assert len(lstDone) == 3, "whoever asked just now waits"
    objVotes.heard("Ana", "!skip")
    objVotes.look(time.time() + 100)
    assert lstDone[3:] == ["say Ana wants the next map. Type !yes to agree. Votes needed: 3.", "say The vote did not pass."]
    objVotes.heard("Boss", "!skip")
    for strWho in ("Ana", "Mia"):
        objVotes.heard(strWho, "!yes")
    assert lstDone[-1] == "skip-it"


def test_visitors_see_what_is_open(bench: Any, mine: Any) -> None:  # noqa: F811
    """Names only when the host shows them, and nothing about one that is off."""
    objValues = Values(bench.objEngine)
    assert objValues.of("games", {}) == []
    _run(mine)
    mine.objRunner.press("join Mia")
    assert _wait(mine, lambda: mine.names == ["Mia"])
    (dicSeen,) = objValues.of("games", {"names": False, "address": "a"})
    assert (dicSeen["name"], dicSeen["up"], dicSeen["players"], dicSeen["names"]) == ("My world", True, 1, [])
    (dicSeen,) = objValues.of("games", {"names": True})
    assert dicSeen["names"] == [["Mia", 0]] and dicSeen["port"] == mine.port
