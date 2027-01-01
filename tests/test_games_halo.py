"""The servers of Halo: who plays there and with how many points, and the rank from 1 to 50 that comes of it."""

from __future__ import annotations

import http.server
import json
import os
import struct
import sys
import threading
from pathlib import Path

import psutil
import pytest

from test_games_listening import Halo
from xkpal.core.games import asking, catalog, halo2, rating, talking
from xkpal.core.games.asking import Player
from xkpal.core.games.ladder import Ladder


def test_what_a_round_is_worth() -> None:
    """Even opponents give and take a hundred. Beating a better one brings more, and at the start losing costs nothing."""
    assert [rating.begins(intRank) for intRank in (1, 2, 13, 14, 17, 18, 50)] == [0, 100, 1200, 1400, 2000, 2250, 10250]
    assert rating.change(20, [(20, 1)]) == 100 and rating.change(29, [(29, -1)]) == -100
    assert rating.change(1, [(1, -1)]) == 0 and rating.change(10, [(10, -1)]) == -40
    assert rating.change(20, [(30, 1)]) == 144 and rating.change(30, [(20, 1)]) == 56
    assert rating.change(30, [(40, -1)]) == -56 and rating.change(30, [(10, -1)]) == -150
    assert rating.change(50, [(50, 1)]) == 50
    # Twice better and once worse, over three opponents.
    assert rating.change(29, [(29, 1), (29, 1), (29, -1)]) == 33 and rating.change(5, []) == 0
    assert rating.rank(0, 0) == rating.rank(99, 1) == 1 and rating.rank(100, 1) == 2 and rating.rank(99999, 49) == 50
    # It is lost only below the middle of the one before.
    assert rating.rank(1950, 17) == 17 and rating.rank(1899, 17) == 16


def _play(objLadder: Ladder, dblAt: float, *lstEnd: Player, dblLong: float = 90.0) -> float:
    """A round that ends like this. Gives when the next one may begin."""
    for dblStep in (0.0, dblLong / 2, dblLong):
        objLadder.look([Player(objOne.strName, 0, strTeam=objOne.strTeam) for objOne in lstEnd], "one", dblAt + dblStep)
    objLadder.look(lstEnd, "one", dblAt + dblLong)
    objLadder.end()
    return dblAt + dblLong + 15


def test_a_rank_goes_up_and_down(tmp_path: Path) -> None:
    """The better one climbs. Who was there for a moment only, and a game without points, change nothing."""
    objLadder, dblAt = Ladder(tmp_path / "ladder.json"), 1000.0
    dblAt = _play(objLadder, dblAt, Player("Ann", 25), Player("Bob", 10), dblLong=20)
    dblAt = _play(objLadder, dblAt, Player("Ann", 0), Player("Bob", 0))
    dblAt = _play(objLadder, dblAt, Player("Ann"), Player("Bob"))
    assert {objOne.intRank for objOne in objLadder.best()} == {0}
    dblAt = _play(objLadder, dblAt, Player("Ann", 25), Player("Bob", 10))
    dicAll = {objOne.strName: objOne for objOne in objLadder.best()}
    assert [objOne.strName for objOne in objLadder.lstRose] == ["Ann"]
    assert (dicAll["Ann"].intRank, dicAll["Ann"].intXp) == (2, 100) and (dicAll["Bob"].intRank, dicAll["Bob"].intXp) == (
        1,
        0,
    )
    for _intAt in range(40):
        dblAt = _play(objLadder, dblAt, Player("Ann", 25), Player("Bob", 10))
    intHigh = dicAll["Ann"].intRank
    assert intHigh > 15 and [objOne.strName for objOne in objLadder.best()] == ["Ann", "Bob"]
    for _intAt in range(5):
        dblAt = _play(objLadder, dblAt, Player("Ann", 1), Player("Bob", 10))
    assert dicAll["Ann"].intRank < intHigh and dicAll["Bob"].intRank > 1
    objLadder.close()
    assert Ladder(tmp_path / "ladder.json").best()[0].intRank == dicAll["Ann"].intRank


def test_friends_are_no_opponents(tmp_path: Path) -> None:
    """In teams the points of the team count, also for the one who made the fewest."""
    objLadder = Ladder(tmp_path / "ladder.json")
    lstAll = [Player("Ann", 1, strTeam="Red"), Player("Cat", 30, strTeam="Red"), Player("Bob", 20, strTeam="Blue")]
    _play(objLadder, 1000.0, *lstAll)
    assert {objOne.strName: objOne.intXp for objOne in objLadder.best()} == {"Ann": 100, "Cat": 100, "Bob": 0}


def _page(dicIs: dict) -> http.server.ThreadingHTTPServer:
    """The page of a Halo Online server."""

    class _Door(http.server.BaseHTTPRequestHandler):
        """Gives the page to everybody."""

        def do_GET(self) -> None:
            """The page."""
            bytIs = json.dumps(dicIs).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(bytIs)))
            self.end_headers()
            self.wfile.write(bytIs)

        def log_message(self, *_tupSaid: object) -> None:
            """Says nothing."""

    objDoor = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Door)
    threading.Thread(target=objDoor.serve_forever, daemon=True).start()
    return objDoor


def test_halo_online() -> None:
    """Its page names everybody with points. The team counts only when there are teams."""
    dicIs = {
        "name": "Here",
        "map": "Guardian",
        "variant": "Slayer",
        "numPlayers": 2,
        "maxPlayers": 16,
        "eldewritoVersion": "0.7.1",
        "players": [{"name": "Ann", "score": 25, "team": 0}, {"name": "Bob\u202e", "score": -2, "team": 1}, {"name": ""}, 5],
    }
    objDoor = _page(dicIs)
    try:
        objNow = asking.look(catalog.of("halo-online"), objDoor.server_port)
        assert objNow is not None and objNow.lstHere == [Player("Ann", 25), Player("Bob", -2)]
        assert (objNow.strMap, objNow.intPlayers, objNow.intMost) == ("Guardian, Slayer", 2, 16)
        dicIs["teamScores"] = [25, -2]
        objNow = asking.look(catalog.of("halo-online"), objDoor.server_port)
        assert objNow is not None and [objOne.strTeam for objOne in objNow.lstHere] == ["Red", "Blue"]
        dicIs.pop("eldewritoVersion")
        assert asking.look(catalog.of("halo-online"), objDoor.server_port) is None
    finally:
        objDoor.shutdown()


def test_the_newer_ones_tell_it_for_a_password() -> None:
    """OpenCE writes JSON as text, and Project Reclaimer beside it."""
    dicNow = {"name": "Here", "map": "bloodgulch", "variant": "CTF", "teams": True, "players": 1, "max_players": 16}
    lstWho = [{"name": "Ann", "team": 1, "score": 3, "ping": 40}]
    lstSame = [Player("Ann", 3, 40, "Blue")]
    for strTalk, dicSays in (
        (
            "opence",
            {
                "sv_status --json": {"lines": [json.dumps(dicNow)]},
                "sv_players --json": {"lines": [json.dumps({"players": lstWho})]},
            },
        ),
        ("reclaimer", {"status": {"text": "x", "data": dicNow}, "players": {"text": "x", "data": lstWho}}),
    ):
        objHalo = Halo(strTalk)
        try:
            assert talking.who(strTalk, objHalo.intPort, "secret") is None, "it refuses"
            objHalo.dicSays = dicSays
            objNow = talking.who(strTalk, objHalo.intPort, "secret")
            assert objNow is not None and objNow.lstHere == lstSame and objNow.strMap == "bloodgulch, CTF"
            assert talking.who(strTalk, objHalo.intPort, "wrong") is None
        finally:
            objHalo.close()


def _board(*lstAll: tuple[str, int, int], blnTeams: bool = True, intCount: int | None = None) -> dict[int, bytes]:
    """The memory of a server of Halo 2 with these on its scoreboard."""
    lstFull = [*lstAll, *[("", 0, 0)] * (16 - len(lstAll))]
    return {
        halo2._COUNT: struct.pack("<i", len(lstAll) if intCount is None else intCount),
        halo2._NAMES: b"".join(strName.encode("utf-16-le").ljust(64, b"\0") for strName, _intPoints, _intTeam in lstFull),
        halo2._POINTS: struct.pack("<16i", *(intPoints for _strName, intPoints, _intTeam in lstFull)),
        halo2._TEAMS: b"".join(bytes([intTeam, 9]) for _strName, _intPoints, intTeam in lstFull),
        halo2._IN_TEAMS: bytes([blnTeams]),
    }


def _look(dicMemory: dict[int, bytes]) -> asking.Now | None:
    """Reads it out of there."""
    return halo2.read(lambda intPlace, intMany: dicMemory[intPlace][:intMany])


def test_the_scoreboard_of_halo_2() -> None:
    """Names, points and teams. When something cannot be a scoreboard, nobody believes any of it."""
    objNow = _look(_board(("Ann", 25, 1), ("Bób", -1, 2)))
    assert objNow is not None and objNow.lstHere == [Player("Ann", 25, None, "Blue"), Player("Bób", -1, None, "Yellow")]
    objNow = _look(_board(("Ann", 25, 1), blnTeams=False))
    assert objNow is not None and objNow.lstHere == [Player("Ann", 25)]
    assert _look(_board()) == asking.Now()
    assert _look(_board(("Ann", 1, 0), intCount=2)) is None, "the second one has no name"
    assert _look(_board(("Ann", 1, 0), intCount=900)) is None
    assert _look(_board(("A\1nn", 1, 0))) is None and _look(_board(("Ann", 2_000_000, 0))) is None


def test_only_its_own_server_is_read() -> None:
    """A program that is no such server has no scoreboard. On Windows its memory is opened for real."""
    assert halo2.look(None) is None
    assert halo2.look(psutil.Process()) is None


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has this way to read")
def test_the_memory_of_a_program() -> None:
    """A program begins with MZ, and nothing is where no program is."""
    with halo2._Memory(os.getpid()) as objMemory:
        assert objMemory.read(0, 2) == b"MZ"
        with pytest.raises(OSError):
            objMemory.read(-4096 * 1024 * 1024, 4)
