"""The servers of Halo: who plays there and with how many points, and the rank from 1 to 50 that comes of it."""

from __future__ import annotations

import configparser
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
from xkpal.core.games import asking, catalog, finding, halo2, rating, sheets, talking
from xkpal.core.games.asking import Player
from xkpal.core.games.ladder import Ladder, write_standings
from xkpal.core.games.profiles import Profile
from xkpal.core.games.ranks import Ranks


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
        halo2._RECORDS: b"",
    }


def _record(strName: str, intRank: int) -> bytes:
    """What a server of Halo 2 keeps about somebody, from the name on. The rank stands behind the team."""
    return (strName.encode("utf-16-le").ljust(124, b"\0") + bytes([1, 0, intRank, 255])).ljust(164, b"\0")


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


def test_the_rank_the_game_shows() -> None:
    """Project Cartographer gives ranks of its own. They are found by the name, and nothing but 1 to 50 is one."""
    dicMemory = _board(("Ann", 25, 1), ("Bob", 3, 2), ("Cat", 1, 2), ("Dan", 0, 2))
    dicMemory[halo2._RECORDS] = b"".join(
        _record(*tupOne) for tupOne in (("Cat", 255), ("Gone", 44), ("", 7), ("Ann", 12), ("Bob", 0), ("Dan", 51))
    ).ljust(16 * 164, b"\0")
    assert [(objOne.strName, objOne.intGameRank) for objOne in _look(dicMemory).lstHere] == [
        ("Ann", 12),
        ("Bob", 0),
        ("Cat", 0),
        ("Dan", 0),
    ]
    # A server that keeps them elsewhere still has its scoreboard.
    del dicMemory[halo2._RECORDS]

    def refuse(intPlace: int, intMany: int) -> bytes:
        """Nothing is there."""
        if intPlace not in dicMemory:
            raise OSError
        return dicMemory[intPlace][:intMany]

    assert [objOne.intPoints for objOne in halo2.read(refuse).lstHere] == [25, 3, 1, 0]


def test_the_games_own_rank_is_kept_beside_ours(tmp_path: Path) -> None:
    """The last one seen stays, also after a restart and in the table for a spreadsheet."""
    objLadder = Ladder(tmp_path / "ladder.json")
    objLadder.look([Player("Ann", 0)], "one", 1000.0)
    objLadder.know("Ann", Profile("12", 12))
    objLadder.know("Ann", Profile())
    objLadder.close()
    objAnn = Ladder(tmp_path / "ladder.json").best()[0]
    assert (objAnn.about, objAnn.known, objAnn.rank) == ("12", ["In-game rank 12"], "≈ 12")
    write_standings(objLadder, tmp_path / "all.csv")
    assert "In-game rank" in (tmp_path / "all.csv").read_text("utf-8-sig").splitlines()[0]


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


def _pair(pthRoot: Path, strWhere: str) -> tuple[Ranks, Ladder, Ladder]:
    """Two servers of one owner that share their ranks."""
    objRanks = Ranks(pthRoot / strWhere / "ranks.json")
    return objRanks, *(Ladder(pthRoot / strWhere / f"{strOne}.json", lambda: objRanks) for strOne in ("one", "two"))


def test_a_rank_goes_along_to_the_next_server(tmp_path: Path) -> None:
    """What was won on one server counts on the other, and both begin anew together."""
    objRanks, objOne, objTwo = _pair(tmp_path, "here")
    dblAt = 1000.0
    for _intAt in range(12):
        dblAt = _play(objOne, dblAt, Player("Ann", 25), Player("Bob", 10))
    intRank = objOne.best()[0].intRank
    assert intRank > 8 and objTwo.best() == []
    objTwo.look([Player("ANN", 0), Player("Cat", 0)], "one", dblAt)
    assert {objHis.strName: objHis.intRank for objHis in objTwo.best()} == {"ANN": intRank, "Cat": 0}
    _play(objTwo, dblAt + 15, Player("Cat", 9), Player("Ann", 1))
    objCat = next(objHis for objHis in objTwo.best() if objHis.strName == "Cat")
    assert objCat.intXp > 140, "a win over somebody far above brings more"
    assert objOne.best()[0].intXp == objTwo.best()[0].intXp == objRanks.of("ann").intXp < 1200
    objOne.forget()
    assert objRanks.of("Ann") is None and objRanks.parcel([])["anew"] is True


class _Website:
    """Adds up what the computers tell, as the website does it."""

    def __init__(self) -> None:
        """Knows nobody."""
        self.dicXp: dict[str, list[int]] = {}
        self.dicParcel: dict[int, int] = {}
        self.strMark = "7:1"

    def ask(self, intWho: int, objRanks: Ranks, *tupHere: str, blnLost: bool = False) -> None:
        """One report. When it is lost, the website has it but the computer never hears that."""
        dicParcel = json.loads(json.dumps(objRanks.parcel(tupHere)))
        blnNew = dicParcel["no"] > self.dicParcel.get(intWho, 0)
        for strName, intXp, intRounds, intChange, intMore in dicParcel["gains"] if blnNew else ():
            lstHis = self.dicXp.get(strName.casefold())
            lstNow = [intXp, intRounds] if lstHis is None else [max(lstHis[0] + intChange, 0), lstHis[1] + intMore]
            self.dicXp[strName.casefold()] = lstNow
        self.dicParcel[intWho] = max(dicParcel["no"], self.dicParcel.get(intWho, 0))
        for strName, intXp, intRounds in dicParcel["here"]:
            self.dicXp.setdefault(strName.casefold(), [intXp, intRounds])
        setNames = {lstOne[0] for lstOne in dicParcel["gains"] + dicParcel["here"]}
        if not blnLost:
            dicXp = {strName: self.dicXp[strName.casefold()] for strName in setNames}
            objRanks.heard(dicParcel, {"mark": self.strMark, "anew": False, "xp": dicXp})


def test_a_rank_goes_along_to_another_computer(tmp_path: Path) -> None:
    """Nothing is counted twice or lost, also when an answer never came and when both play at once."""
    objSite = _Website()
    (objHere, objOne, _objOther), (objThere, objTwo, _objNone) = _pair(tmp_path, "here"), _pair(tmp_path, "there")
    dblAt = 1000.0
    for _intAt in range(5):
        dblAt = _play(objOne, dblAt, Player("Ann", 25), Player("Bob", 10))
    objHere.parcel([])
    # This round belongs to the next parcel: the first one is packed already.
    dblAt = _play(objOne, dblAt, Player("Ann", 25), Player("Bob", 10))
    objSite.ask(1, objHere, blnLost=True)
    objSite.ask(1, objHere)
    assert objSite.dicXp["ann"][0] < objHere.of("Ann").intXp
    objSite.ask(1, objHere)
    intXp = objHere.of("Ann").intXp
    assert objSite.dicXp["ann"] == [intXp, 6] and intXp > 400 and objHere.parcel([])["gains"] == []
    objTwo.look([Player("Ann", 0), Player("Cat", 0)], "one", 1000.0)
    objSite.ask(2, objThere, "Ann", "Cat")
    assert objThere.of("Ann").intXp == intXp and objSite.dicXp["cat"] == [0, 0]
    # Both computers play before the website hears of it.
    _play(objOne, dblAt, Player("Ann", 25), Player("Bob", 10))
    _play(objTwo, 1100.0, Player("Ann", 25), Player("Cat", 10))
    intFirst, intSecond = objHere.of("Ann").intXp - intXp, objThere.of("Ann").intXp - intXp
    objSite.ask(1, objHere)
    objSite.ask(2, objThere)
    objSite.ask(1, Ranks(tmp_path / "here" / "ranks.json"), "Ann")
    assert objSite.dicXp["ann"] == [objThere.of("Ann").intXp, 8] == [intXp + intFirst + intSecond, 8]
    # Somebody presses "Start over" on the website.
    objThere.heard(objThere.parcel([]), {"mark": "7:2", "anew": True, "xp": {}})
    assert objThere.of("Ann") is None


def test_a_broken_file_of_ranks_is_no_trouble(tmp_path: Path) -> None:
    """What can be read counts."""
    strBad = '{"players": [{"name": "Ann", "xp": 500, "rank": 99}, {"name": 5}, 7], "new": [], "parcel": "x"}'
    (tmp_path / "ranks.json").write_text(strBad, "utf-8")
    objRanks = Ranks(tmp_path / "ranks.json")
    assert objRanks.of("ann").intRank == 50 and objRanks.parcel(["Ann"])["here"] == [["Ann", 500, 0]]


def test_the_server_of_the_first_halo_2(tmp_path: Path) -> None:
    """Its settings land where it reads them, and it can be told from the others that start with the same program."""
    objGame = catalog.of("halo-2-recomp")
    assert objGame is not None and objGame.line == "-cli" and objGame.talk == "console" and not objGame.installs
    dicOwn = sheets.own_values(objGame, {"$WebPort": "8081"}, "secret")
    sheets.write(objGame, tmp_path, {}, dicOwn | {"name": "Blood Gulch nights", "bots": "4"}, "secret")
    filIni = configparser.ConfigParser(strict=True)
    filIni.read_string((tmp_path / "server/server.ini").read_text("utf-8"))
    assert dict(filIni["web"]) == {"enabled": "1", "port": "8081", "password": "secret"}
    assert dict(filIni["server"]) == {"enabled": "1", "name": "Blood Gulch nights", "bots": "4"}


@pytest.mark.parametrize(
    ("strBeside", "strIs"), [("halo2_recomp.exe", "halo-2-recomp"), ("h2serverconfig1.ini", "halo-2"), ("other.txt", "")]
)
def test_which_halo_2_it_is(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, strBeside: str, strIs: str) -> None:
    """Three servers start with h2server.exe. A file that only one of them has tells which one it is."""
    monkeypatch.setattr(catalog, "WINDOWS", True)
    monkeypatch.setattr(catalog, "SYSTEM", "win")
    finding._shared.cache_clear()
    for strName in ("h2server.exe", strBeside):
        (tmp_path / strName).touch()
    objFound = finding.game_in(tmp_path)
    finding._shared.cache_clear()
    assert (objFound.strId if objFound else "") == strIs


def test_every_halo_says_what_players_need() -> None:
    """Some of them need more than the game, and others only run one version of it."""
    assert [
        objGame.strId for objGame in catalog.all_games() if objGame.strName.startswith("Halo") and not objGame.needs
    ] == []


def test_no_server_gets_our_name() -> None:
    """The name in the public list is the host's own business, and the title of each Halo says which one it is."""
    lstHalo = [objGame for objGame in catalog.all_games() if objGame.strId.startswith("halo")]
    assert len({objGame.strName for objGame in lstHalo}) == 9 and all(objGame.about for objGame in lstHalo)
    for objGame in catalog.all_games():
        assert "xkiller" not in json.dumps(objGame._dicRaw).casefold(), objGame.strId
