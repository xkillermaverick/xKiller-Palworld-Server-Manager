"""A server of another game, from the list to its end, with a stand-in that speaks like one of Minecraft."""

from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

import pytest

from conftest import free_port, until
from xkpal.core.events import Kind
from xkpal.core.games import catalog, fetch, server, worlds
from xkpal.core.games.server import OFF, ON, GameError
from xkpal.core.games.talking import TalkError
from xkpal.core.tasks import Task
from xkpal.core.websites import copies

_STANDIN = Path(__file__).with_name("standin_game.py")


@pytest.fixture
def games(bench, monkeypatch: pytest.MonkeyPatch):
    """The part, turned on. Nothing is fetched, and nobody waits long."""
    monkeypatch.setattr(fetch.Fetcher, "run", lambda _objSelf: False)
    monkeypatch.setattr(server, "_ASK_EVERY", 0.2)
    monkeypatch.setattr(server, "_FORCED", 1)
    monkeypatch.setattr(worlds, "_QUIET", 0)
    monkeypatch.setattr(catalog.Game, "patience", 3)
    bench.enable("games")
    until(lambda: bench.objEngine.objFeatures.get("games"))
    objPart = bench.objEngine.objFeatures.get("games")
    yield objPart
    for objServer in list(objPart.dicServers.values()):
        objServer.objOwn.blnAgain = objServer.objOwn.blnOn = False
        until(lambda objServer=objServer: objServer.objTask is None, 30)
        objServer.objRunner.end()


def _folder(pthRoot: Path) -> Path:
    """A folder with the stand-in where Java would be."""
    pthJava = pthRoot / "java" / "bin" / "java"
    pthJava.parent.mkdir(parents=True)
    pthJava.write_text(f'#!/bin/sh\nexec "{sys.executable}" -u "{_STANDIN}" "$@"\n', "utf-8")
    pthJava.chmod(0o755)
    (pthRoot / "server.jar").write_bytes(b"")
    return pthRoot


def add_standin(objPart, pthRoot: Path):
    """Puts the stand-in on the list, with a port that nobody uses."""
    objServer = objPart.add(catalog.of("minecraft-java"), "My world", str(_folder(pthRoot)), blnAgreed=True)
    objServer.objOwn.dicChosen["$ServerPort"] = str(free_port())
    return objServer


@pytest.fixture
def mine(games, tmp_path: Path):
    """One server on the list."""
    return add_standin(games, tmp_path / "mine")


def _wait(objServer, fncIs, dblMost: float = 15) -> bool:
    """Gives the server its turn until something is so."""
    dblEnd = time.monotonic() + dblMost
    while time.monotonic() < dblEnd:
        objServer.tick(time.time())
        if fncIs():
            return True
        time.sleep(0.05)
    return False


def _run(objServer) -> None:
    """Starts it, and waits until players could come."""
    objServer.want(True)
    assert _wait(objServer, lambda: objServer.strState == ON and objServer.objTask is None), objServer.strProblem


def _events(bench) -> list[str]:
    """What was told."""
    return [f"{objEvent.strKind} {objEvent.strTitle}" for objEvent in bench.objEngine.objHistory.recent()]


def test_it_starts_speaks_and_stops(bench, mine) -> None:
    """Its ports and its password are in its own file before it starts. Its log tells who comes and goes."""
    _run(mine)
    strFile = (mine.root / "server.properties").read_text("utf-8")
    assert f"server-port={mine.port}" in strFile
    assert mine.objRunner.pthLog.read_text("utf-8").startswith("Words: ")
    assert "-jar" in mine.lstLines[0]
    mine.tell("list")
    assert _wait(mine, lambda: any("20 players" in strLine for strLine in mine.lstLines))
    mine.objRunner.press("join Mia")
    assert _wait(mine, lambda: mine.names == ["Mia"] and mine.players == 1)
    assert _wait(mine, lambda: mine.objNow is not None and mine.objNow.strVersion == "1.2.3")
    mine.say('Hello "you"; stop')
    assert _wait(mine, lambda: any("[Server] Hello you stop" in strLine for strLine in mine.lstLines)), "one sentence"
    mine.objRunner.press("leave Mia")
    assert _wait(mine, lambda: not mine.names)
    mine.want(False)
    assert _wait(mine, lambda: mine.strState == OFF and mine.objTask is None)
    assert (mine.root / "world" / "level.dat").read_bytes() == b"saved at the end"
    lstTold = _events(bench)
    for strEvent in (
        f"{Kind.STARTED} My world is running",
        f"{Kind.PLAYER_JOINED} Mia joined My world",
        f"{Kind.PLAYER_LEFT} Mia left My world",
        f"{Kind.STOPPED} My world stopped",
    ):
        assert lstTold.count(strEvent) == 1, strEvent
    assert not any(strOne.startswith(Kind.CRASHED) for strOne in lstTold)
    with pytest.raises(TalkError, match="not running"):
        mine.tell("list")


def test_it_is_found_again_and_still_listens(games, mine) -> None:
    """The app was closed and opened again. The server went on, and hears what is typed."""
    _run(mine)
    objAgain = server.GameServer(games, mine.objOwn, mine.objGame)
    assert objAgain.strState == ON
    assert objAgain.objRunner.press("join Ben")
    assert _wait(objAgain, lambda: objAgain.names == ["Ben"])
    objAgain.want(False)
    assert _wait(objAgain, lambda: objAgain.strState == OFF and objAgain.objTask is None)


def test_one_that_ends_at_once_has_crashed_too(bench, mine, monkeypatch: pytest.MonkeyPatch) -> None:
    """It was gone before the app had finished starting it. It once stayed off then, and nobody heard of it."""
    fncStart = mine.objRunner.start

    def start(*lstWith) -> None:
        """Starts it, and comes back when it has ended already."""
        fncStart(*lstWith)
        until(lambda: not mine.objRunner.running)

    monkeypatch.setattr(mine.objRunner, "start", start)
    (mine.root / "trouble").touch()
    mine.want(True)
    assert _wait(mine, lambda: not mine.objOwn.blnOn)
    assert _events(bench).count(f"{Kind.CRASHED} My world crashed") == 3


def test_after_a_crash_it_comes_back_but_not_for_ever(bench, mine) -> None:
    """Twice it is started again. After the third time it stays off, and says so."""
    _run(mine)
    intFirst = mine.objRunner._prcSeen.pid
    mine.objRunner.press("crash")
    assert _wait(mine, lambda: mine.strState == ON and mine.objRunner._prcSeen.pid != intFirst and mine.objTask is None)
    (mine.root / "trouble").touch()
    mine.objRunner.press("crash")
    assert _wait(mine, lambda: not mine.objOwn.blnOn)
    lstTold = _events(bench)
    assert lstTold.count(f"{Kind.CRASHED} My world crashed") == 3
    assert f"{Kind.GAVE_UP} My world stays off" in lstTold
    assert mine.strState == OFF


def test_typing_stop_is_no_crash(bench, mine) -> None:
    """Somebody ends it in its console. Then it is off because somebody wanted that."""
    _run(mine)
    mine.tell("stop")
    assert _wait(mine, lambda: mine.strState == OFF)
    assert not mine.objOwn.blnOn
    assert not any(strOne.startswith(Kind.CRASHED) for strOne in _events(bench))


def test_one_that_does_not_listen_is_ended(mine) -> None:
    """First the word of its game, then Ctrl+C, then by force."""
    (mine.root / "stubborn").touch()
    _run(mine)
    mine.objGame._dicRaw = {**mine.objGame._dicRaw, "stop": "nothing"}
    mine.want(False)
    assert _wait(mine, lambda: mine.strState == OFF and mine.objTask is None, 40)
    assert not mine.objRunner.running
    catalog.all_games.cache_clear()
    catalog._by_id.cache_clear()


def test_a_damaged_world_stays_closed(mine) -> None:
    """After a crash the world is looked at, because a game would begin a new one instead."""
    _run(mine)
    (mine.root / "world").mkdir(exist_ok=True)
    (mine.root / "world" / "level.dat").write_bytes(bytes(70000))
    mine.objOwn.blnAgain = False
    mine.objRunner.press("crash")
    assert _wait(mine, lambda: mine.strState == OFF)
    mine.want(True)
    assert _wait(mine, lambda: mine.objTask is None)
    assert "stays off: world/level.dat" in mine.strProblem
    assert not mine.objRunner.running
    assert not mine.objOwn.blnOn
    mine.anyway()
    assert _wait(mine, lambda: mine.strState == ON)


def test_backups_come_back(bench, mine) -> None:
    """A backup of the running server, and back to it. What is no world stays as it is now."""
    _run(mine)
    objCopy = mine.copy_now(Task("Backing up"))
    assert (mine.root / "world" / "level.dat").read_bytes() == b"saved"
    (mine.root / "world" / "level.dat").write_bytes(b"something new")
    (mine.root / "logs").mkdir()
    (mine.root / "logs" / "latest.log").write_text("a diary", "utf-8")
    mine.put_back(objCopy, Task("Restoring"))
    assert _wait(mine, lambda: mine.strState == ON), "it runs again, as before"
    assert (mine.root / "world" / "level.dat").read_bytes() == b"saved"
    assert (mine.root / "logs" / "latest.log").is_file()
    assert (mine.root / "java" / "bin" / "java").is_file()
    assert {objOne.strWhy for objOne in copies.all_in(mine.kept)} == {copies.BY_HAND, copies.BEFORE}
    assert f"{Kind.RESTORED} My world was restored" in _events(bench)


def test_settings_reach_the_file_and_passwords_do_not(bench, games, mine) -> None:
    """What the form changes stands in the game's own file. What somebody wrote there by hand stays at the next start."""
    assert mine.change({"motd": "Welcome"}) == ""
    _run(mine)
    pthFile = mine.root / "server.properties"
    assert "motd=Welcome" in pthFile.read_text("utf-8")
    mine.want(False)
    assert _wait(mine, lambda: mine.strState == OFF and mine.objTask is None)
    pthFile.write_text(pthFile.read_text("utf-8").replace("motd=Welcome", "motd=By hand"), "utf-8")
    assert mine.form()[0]["motd"] == "By hand"
    _run(mine)
    assert "motd=By hand" in pthFile.read_text("utf-8")
    assert "exist" in mine.change({"nonsense": "1"})
    assert "ServerPort" in mine.change({"$ServerPort": "70000"})
    strSaved = bench.objEngine.objPaths.settings.read_text("utf-8")
    assert mine.password() not in strSaved


def test_a_new_one_gets_its_own_place(games, mine, tmp_path: Path) -> None:
    """A name, a folder and ports that no other one has, and no folder with something else in it."""
    objGame = catalog.of("minecraft-java")
    with pytest.raises(GameError, match="Minecraft"):
        games.add(objGame, "", "")
    objNew = games.add(objGame, "", "", blnAgreed=True)
    assert objNew.objOwn.strName == objGame.strName
    assert objNew.root.is_relative_to(games.pthOwn / "servers")
    assert objNew.port != mine.port
    lstBoth = [games.add(catalog.of("rust"), "", "") for _intOne in range(2)]
    assert lstBoth[0].objGame.talk == "rust"
    assert len({intPort for objOne in lstBoth for intPort in (objOne.port, objOne.ask_port, objOne.talk_port)}) == 6
    (tmp_path / "full").mkdir()
    (tmp_path / "full" / "letter.txt").touch()
    with pytest.raises(GameError, match="something else"):
        games.add(objGame, "", str(tmp_path / "full"), blnAgreed=True)
    with pytest.raises(GameError, match="on the list"):
        games.add(objGame, "", mine.objOwn.strFolder, blnAgreed=True)
    with pytest.raises(GameError, match="own files"):
        games.add(objGame, "", str(games.objEngine.objPaths.pthRoot), blnAgreed=True)
    with pytest.raises(GameError, match="did not make"):
        games.remove(mine, blnFiles=True)
    games.remove(objNew, blnFiles=True)
    assert not objNew.root.exists()
    games.remove(mine, blnFiles=False)
    assert mine.root.is_dir()
    assert len(games.dicServers) == 2


def test_what_was_there_is_taken_over(games, tmp_path: Path) -> None:
    """The port and the settings of a server that ran before stay as they were."""
    pthRoot = _folder(tmp_path / "old")
    (pthRoot / "server.properties").write_text("server-port=25999\nmotd=Mine\n", "utf-8")
    objServer = games.add(catalog.of("minecraft-java"), "", str(pthRoot), blnAgreed=True)
    assert objServer.port == 25999
    assert objServer.form()[0]["motd"] == "Mine"


def test_players_hear_of_a_restart(mine, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ten, five and one minute before, and each only once."""
    _run(mine)
    mine.objRunner.press("join Mia")
    assert _wait(mine, lambda: mine.players == 1)
    lstSaid: list[str] = []
    monkeypatch.setattr(mine, "say", lstSaid.append)
    monkeypatch.setattr(mine, "restart", lambda: lstSaid.append("now"))
    dblAt = time.time() + 5000
    monkeypatch.setattr(mine, "_next_restart", lambda: dblAt + 86400)
    mine._dblRestart = dblAt
    for dblBefore in (700, 599, 598, 299, 200, 59, 30, -1, -2):
        mine._restart_due(dblAt - dblBefore)
    assert lstSaid == ["Restart in 10 minutes.", "Restart in 5 minutes.", "Restart in 1 minute.", "now"]


# The worlds alone


def test_broken_files_are_seen(tmp_path: Path) -> None:
    """What a power cut leaves, and what only looks strange."""
    import gzip
    import sqlite3
    import zipfile

    pthData = tmp_path / "world.db"
    with sqlite3.connect(pthData) as objData:
        objData.execute("CREATE TABLE a (b TEXT)")
        objData.executemany("INSERT INTO a VALUES (?)", [("x" * 500,) for _intRow in range(200)])
    objData.close()
    with zipfile.ZipFile(tmp_path / "good.zip", "w") as filZip:
        filZip.writestr("a", b"b" * 1000)
    (tmp_path / "good.dat").write_bytes(gzip.compress(os.urandom(5000)))
    (tmp_path / "good.json").write_text('{"a": 1}', "utf-8")
    (tmp_path / "remarks.json").write_text('{"a": 1, // one\n}', "utf-8")
    (tmp_path / "empty.dat").touch()
    (tmp_path / "region.mca").write_bytes(b"x" + bytes(100000))
    assert worlds.hurt(tmp_path) == []
    for strName in ("world.db", "good.zip", "good.dat", "good.json"):
        pthFile = tmp_path / strName
        bytAll = pthFile.read_bytes()
        pthFile.write_bytes(bytAll[: len(bytAll) // 2])
        assert worlds.broken(pthFile), strName
        pthFile.write_bytes(bytAll)
    (tmp_path / "power.sav").write_bytes(os.urandom(50000) + bytes(50000))
    assert worlds.hurt(tmp_path) == ["power.sav"]


def test_the_folder_of_the_worlds_is_found(tmp_path: Path) -> None:
    """Of everything a server wrote, the one folder with a name like that."""
    dblSince = time.time() - 10
    for strFile in ("Saves/one/world.sav", "logs/saves.log", "bin/game.dll", "settings.ini", "Cache/save.tmp"):
        (tmp_path / strFile).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / strFile).write_text("x", "utf-8")
    assert worlds.learn(tmp_path, dblSince) == "Saves"
    assert worlds.learn(tmp_path, time.time() + 100) == ""
    (tmp_path / "profiles").mkdir()
    (tmp_path / "profiles" / "a.txt").write_text("x", "utf-8")
    assert worlds.learn(tmp_path, dblSince) == "", "two of them are none"
    shutil.rmtree(tmp_path / "profiles")


def test_too_much_memory(bench, mine, monkeypatch: pytest.MonkeyPatch) -> None:
    """More than somebody allows, and it starts again. Without a limit nobody looks."""
    from xkpal.core.process import Usage

    _run(mine)
    lstAgain: list[str] = []
    monkeypatch.setattr(mine, "restart", lambda: lstAgain.append("again"))
    mine.objUse = Usage(1.0, 3 * 1024**3)
    mine._mind_memory()
    assert not lstAgain
    mine.objOwn.intMemory = 2
    mine._mind_memory()
    assert lstAgain == ["again"]
    assert f"{Kind.MEMORY_HIGH} My world uses too much memory" in _events(bench)


@pytest.mark.skipif(sys.platform == "darwin", reason="No server here has a program for a Mac")
def test_servers_that_are_here_already(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """One with a program of its own, one that only Steam's note tells apart, one of Minecraft, and nothing else."""
    from xkpal.core.games import finding

    def put(strFolder: str, *tupFiles: str) -> Path:
        """A folder with files in it."""
        for strFile in tupFiles:
            (tmp_path / strFolder / strFile).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / strFolder / strFile).touch()
        return tmp_path / strFolder

    objValve = catalog.of("counter-strike-source")
    lstAll = [
        put("valheim", catalog.of("valheim").program),
        put("css", objValve.program, f"steamapps/appmanifest_{objValve.steam}.acf"),
        put("unclear", objValve.program),
        put("mine", "server.properties", "server.jar"),
        put("plugins", "server.jar"),
        put("valheim/inside", "nothing.txt"),
    ]
    monkeypatch.setattr(finding, "steam_libraries", list)
    monkeypatch.setattr(finding.folders, "usual", lambda **_dicMore: iter([*lstAll, lstAll[0]]))
    lstFound = [(objPlace.objGame.strId, objPlace.pthFolder.name) for objPlace in finding.look([])]
    assert lstFound == [("counter-strike-source", "css"), ("minecraft-java", "mine"), ("valheim", "valheim")]
    assert [objPlace.pthFolder.name for objPlace in finding.look([lstAll[0]])] == ["css", "mine"]
