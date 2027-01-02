"""Who plays how well, and the house rules: what the games answer, what is counted, and who is warned or sent off."""

from __future__ import annotations

import re
import struct
from pathlib import Path

from conftest import until
from test_games_server import _events, add_standin, games  # noqa: F401 - the fixture is used by its name
from xkpal.core.games import asking, houserules, manners, rating
from xkpal.core.games.asking import Player
from xkpal.core.games.ladder import Ladder, Standing, write_standings
from xkpal.core.games.server import ON
from xkpal.core.settings import GameServerSettings

ALL = b"\xff\xff\xff\xff"


def test_what_the_games_tell() -> None:
    """Points, ping and team, and nothing where a game says nothing."""
    bytSteam = (
        ALL
        + b"D\x02"
        + b"".join(
            b"\0" + strName + b"\0" + struct.pack("<if", intPoints, 60.0)
            for strName, intPoints in ((b"Ann", 7), (b"Bob", -1))
        )
    )
    assert asking.read_names(bytSteam) == [Player("Ann", 7), Player("Bob", -1)]
    bytQuake = ALL + b'statusResponse\n\\sv_hostname\\^1Here\\mapname\\q3dm6\\sv_maxclients\\8\n12 45 "^2Ann"\nodd "Bob"\n'
    objNow = asking.read_quake(bytQuake)
    assert objNow.lstHere == [Player("Ann", 12, 45), Player("Bob")] and objNow.strMap == "q3dm6"
    strHalo = (
        "\\hostname\\Here\\mapname\\bloodgulch\\maxplayers\\16\\numplayers\\2\\teamplay\\1"
        "\\player_0\\Ann\\score_0\\1:23\\ping_0\\40\\team_0\\0\\player_1\\Bob\\score_1\\5\\ping_1\\\\team_1\\1\\final\\"
    )
    objNow = asking.read_halo(strHalo.encode("latin-1"))
    assert objNow.lstHere == [Player("Ann", 83, 40, "Red"), Player("Bob", 5, None, "Blue")]
    assert objNow.lstNames == ["Ann", "Bob"]


def _ladder(pthFolder: Path) -> Ladder:
    """An empty one."""
    return Ladder(pthFolder / "ladder.json")


def test_rounds_time_and_wins(tmp_path: Path) -> None:
    """A round ends with another map or with everybody back at nothing. Time counts only while somebody is there."""
    objLadder = _ladder(tmp_path)
    for intAt in range(5):
        objLadder.look([Player("Ann", intAt * 2), Player("Bob", intAt)], "one", 1000.0 + intAt * 15)
    objLadder.look([Player("Ann", 0), Player("Bob", 0)], "one", 1075.0)
    dicAll = {objOne.strName: objOne for objOne in objLadder.best()}
    assert (dicAll["Ann"].intWins, dicAll["Ann"].intRounds, dicAll["Ann"].intPoints) == (1, 1, 8)
    assert (dicAll["Bob"].intWins, dicAll["Bob"].intRounds, dicAll["Bob"].intBest) == (0, 1, 4)
    assert dicAll["Ann"].dblPlayed == 75
    # The game did not say its map this time, which is no end of a round.
    objLadder.look([Player("Ann", 1), Player("Bob", 3)], "", 1090.0)
    objLadder.look([Player("Ann", 1), Player("Bob", 3)], "two", 1105.0)
    assert (dicAll["Bob"].intWins, dicAll["Bob"].intRounds) == (1, 2)
    # Bob is away for an hour. That is no time played, and his coming back is another visit.
    objLadder.look([Player("Ann", 2)], "two", 1120.0)
    objLadder.look([Player("Ann", 2), Player("Bob", 0)], "two", 4700.0)
    assert dicAll["Bob"].dblPlayed == 105 and dicAll["Bob"].intVisits == 2


def test_teams_win_together(tmp_path: Path) -> None:
    """All of the team with more points win, and nobody when both have as many."""
    objLadder = _ladder(tmp_path)
    lstAll = [Player("Ann", 1, strTeam="Red"), Player("Cat", 9, strTeam="Red"), Player("Bob", 8, strTeam="Blue")]
    objLadder.look(lstAll, "one", 1000.0)
    objLadder.look([], "two", 1015.0)
    assert {objOne.strName: objOne.intWins for objOne in objLadder.best()} == {"Ann": 1, "Cat": 1, "Bob": 0}
    lstEven = [Player("Ann", 3, strTeam="Red"), Player("Bob", 3, strTeam="Blue")]
    objLadder.look(lstEven, "two", 1030.0)
    objLadder.end()
    assert {objOne.strName: objOne.intWins for objOne in objLadder.best()} == {"Ann": 1, "Cat": 1, "Bob": 0}


def test_levels_and_the_file(tmp_path: Path) -> None:
    """A new level is told once. Everything is there again after the app was closed, and a broken file is no trouble."""
    objLadder = _ladder(tmp_path)
    lstTold = []
    for intAt in range(60):
        lstTold += [(objOne.strName, objOne.level) for objOne in objLadder.look([Player("Ann")], "", 1000.0 + intAt * 15)]
    # Twelve minutes are level 2.
    assert lstTold == [("Ann", 2)]
    objLadder.close()
    objAgain = _ladder(tmp_path)
    assert [(objOne.strName, objOne.level, objOne.intRounds) for objOne in objAgain.best()] == [("Ann", 2, 0)]
    write_standings(objAgain, tmp_path / "all.csv")
    assert "Ann,,,N/A,N/A,N/A,N/A,2,0.2,1," in (tmp_path / "all.csv").read_text("utf-8-sig")
    objAgain.forget()
    assert not _ladder(tmp_path).best()
    (tmp_path / "ladder.json").write_text(
        '[{"name": 5}, {"name": "Ann", "played": "x"}, 3, {"name": "Bob", "rank": 99}]', "utf-8"
    )
    assert [(objOne.strName, objOne.intRank) for objOne in _ladder(tmp_path).best()] == [("Bob", 50)]


class _Rules:
    """The rules of a server, and what they wanted done."""

    def __init__(self, **dicOwn: object) -> None:
        """With these settings."""
        self.lstDone: list[tuple[str, str]] = []
        objOwn = GameServerSettings(strName="Here", **dicOwn)
        self.dicAll: dict[str, Standing] = {}
        self.objManners = manners.Manners(
            objOwn, lambda objOrder: self.lstDone.append((objOrder.strDo, objOrder.strWho)), self.dicAll.get
        )
        self.dblNow, self.blnFull = 1000.0, False

    def look(self, *lstNow: Player, strMap: str = "one") -> None:
        """Fifteen seconds later."""
        self.dblNow += 15
        self.objManners.look(lstNow, strMap, self.dblNow, blnFull=self.blnFull)


def test_rules_of_a_real_server(games, bench, tmp_path: Path) -> None:  # noqa: F811
    """The words arrive in the game, and the one who was told so does not stay."""
    objServer = add_standin(games, tmp_path / "mine")
    objServer.objOwn.intPing, objServer.objOwn.blnLevels = 200, True
    objServer.want(True)
    until(lambda: objServer.strState == ON and objServer.objTask is None, 20)
    objServer._mind(manners.Order(manners.WARN, "Mia", "Mia is slow", "Mia, your ping is 900."))
    until(lambda: any("[Server] Mia, your ping is 900." in strLine for strLine in objServer.lstLines))
    objServer._mind(manners.Order(manners.KICK, "Mia", "Mia is slow"))
    until(lambda: sum("Mia is slow" in strOne for strOne in _events(bench)) == 2)


def test_a_slow_line() -> None:
    """Once slow is nothing. When it stays slow there is a warning, and only then somebody goes. The team stays."""
    objRules = _Rules(intPing=200, lstTrusted=["cat"])
    for intPing in (50, 900, 60, 50, 900, 50, 900):
        objRules.look(Player("Ann", 1, intPing), Player("Cat", 1, 900))
    assert objRules.lstDone == []
    objRules.look(Player("Ann", 1, 900))
    assert objRules.lstDone == [("warn", "Ann")]
    for _intAt in range(3):
        objRules.look(Player("Ann", 1, 900))
    assert objRules.lstDone == [("warn", "Ann"), ("kick", "Ann")]
    # The host can look at it for longer, and only mind it when somebody else waits for the place.
    objRules = _Rules(intPing=200, intPingSeconds=90, strPingWhen="full", strPingThen="tell")
    for intAt in range(11):
        assert not objRules.lstDone
        objRules.blnFull = intAt > 9
        objRules.look(Player("Ann", 1, 900))
    assert objRules.lstDone == [("tell", "Ann")]


def test_idle_only_while_others_play() -> None:
    """Nobody is idle while nobody makes a point, however long that takes, nor right after such a time."""
    objRules = _Rules(intIdle=2, strIdleThen="tell")
    for _intAt in range(40):
        objRules.look(Player("Ann", 5), Player("Bob", 5))
    objRules.look(Player("Ann", 6), Player("Bob", 5))
    assert objRules.lstDone == []
    for intAt in range(9):
        objRules.look(Player("Ann", 7 + intAt), Player("Bob", 5))
    assert objRules.lstDone == [("tell", "Bob")]


def test_uneven_teams_and_people_to_watch() -> None:
    """Going to the larger team is told, but not when a new map mixes the teams. A watched one is told when they come."""
    objRules = _Rules(intUneven=1, lstWatched=["DAN"])
    objAnn, objBob, objCat = (
        Player(strName, 0, strTeam=strTeam) for strName, strTeam in (("Ann", "Red"), ("Bob", "Blue"), ("Cat", "Red"))
    )
    objDan = Player("Dan", 0, strTeam="Blue")
    objRules.look(objAnn, objBob, objCat, objDan)
    assert objRules.lstDone == [("tell", "Dan")]
    objRules.look(objAnn, Player("Bob", 0, strTeam="Red"), objCat, objDan)
    assert objRules.lstDone[1:] == [("warn", "Bob")]
    objRules.look(objAnn, objBob, objCat, Player("Dan", 0, strTeam="Red"), strMap="two")
    assert len(objRules.lstDone) == 2


def test_ranks_that_may_play_here() -> None:
    """Too low or too high is warned and then removed. Somebody new may stay, unless the host does not want that."""
    objRules = _Rules(intRankLow=10, intRankHigh=30)
    objRules.dicAll |= {
        "Ann": Standing("Ann", intRank=20, intRated=90),
        "Low": Standing("Low", intRank=4, intRated=90),
        "High": Standing("High", intRank=31, intRated=3),
        "New": Standing("New", intRank=2, intRated=9),
    }
    lstAll = [Player(strOne) for strOne in ("Ann", "Low", "High", "New", "Nobody")]
    for _intAt in range(5):
        objRules.look(*lstAll)
    assert objRules.lstDone == [("warn", "Low"), ("warn", "High"), ("kick", "Low"), ("kick", "High")]
    # Whoever rises while playing may go on.
    objRules.lstDone.clear()
    for _intAt in range(12):
        objRules.look(Player("Ann"))
    objRules.dicAll["Ann"].intRank = 40
    for _intAt in range(6):
        objRules.look(Player("Ann"))
    assert not objRules.lstDone
    objRules = _Rules(intRankLow=10, intNewRounds=0, strRankThen="tell")
    objRules.look(Player("Nobody"))
    objRules.look(Player("Nobody"))
    assert objRules.lstDone == [("tell", "Nobody")]


def test_a_ban_for_the_rank_ends_by_itself() -> None:
    """Whoever was banned is sent off at once when they come back, until the rank fits. Then they may play again."""
    objRules = _Rules(intRankLow=10, strRankThen="ban", intGrace=0)
    objRules.dicAll["Low"] = Standing("Low", intRank=4, intRated=90)
    objRules.look(Player("Low"))
    objRules.look(Player("Low"))
    assert objRules.lstDone == [("kick", "Low")] and objRules.objManners._objOwn.lstRankBanned == ["Low"]
    objRules.look(Player("Ann"))
    objRules.look(Player("Ann"), Player("Low"))
    objRules.look(Player("Ann"), Player("Low"))
    assert objRules.lstDone == [("kick", "Low"), ("kick", "Low")]
    # A few wins on another server.
    objRules.dicAll["Low"].intRank = 11
    objRules.look(Player("Ann"))
    assert objRules.lstDone[2:] == [("tell", "Low")] and not objRules.objManners._objOwn.lstRankBanned
    for _intAt in range(4):
        objRules.look(Player("Ann"), Player("Low"))
    assert len(objRules.lstDone) == 3


def test_the_host_chooses_how_the_rank_counts(tmp_path: Path) -> None:
    """What a win is worth, what a loss costs, how many must have played, and for how long."""
    objOwn = GameServerSettings(intWinWorth=200, intLossPart=50, intRankPlayers=3, intRankSeconds=10)
    objLadder = Ladder(tmp_path / "ladder.json", objOwn=objOwn)
    for lstAll in ([Player("Ann", 9), Player("Bob", 1)], [Player("Ann", 9), Player("Bob", 1), Player("Cat", 1)]):
        for intAt in range(2):
            objLadder.look(lstAll, "one", 1000.0 + intAt * 15)
        objLadder.end()
    assert {objOne.strName: objOne.intXp for objOne in objLadder.best()} == {"Ann": 200, "Bob": 0, "Cat": 0}
    assert rating.change(29, [(29, -1)], 200, 50) == -100


def test_the_host_writes_the_words(games, bench, tmp_path: Path) -> None:  # noqa: F811
    """What is known is filled in, and what nobody knows stays. Settings that make no sense are left out."""
    objServer = add_standin(games, tmp_path / "mine")
    objOwn = objServer.objOwn
    dicNew = {
        "say.rank": "  {player}: {rank}/{MMR}, here {low}-{high} on {server}.\n{nothing} ",
        "intRankLow": "12",
        "intPing": "-5",
    }
    assert houserules.change(objOwn, dicNew | {"strRankThen": "ban", "strPingThen": "ban", "strCheaters": "ban"})
    assert (objOwn.intRankLow, objOwn.intPing, objOwn.strRankThen, objOwn.strPingThen) == (12, 0, "ban", "kick")
    assert objOwn.strCheaters == "tell" and not houserules.change(objOwn, {"intRankLow": 12})
    objServer.objLadder.look([Player("Mia", 1)], "one", 1000.0)
    objServer.objLadder.of("Mia").intRank, objServer.objLadder.of("Mia").intXp = 4, 350
    assert objServer._worded("rank", "Mia", "usual") == "Mia: 4/350, here 12-50 on My world. {nothing}"
    assert objServer._worded("ping", "Mia", "usual", {"ping": 90}) == "usual"
    objOwn.dicSayings["ping"] = "{ping} ms is too much. {limit}"
    assert objServer._worded("ping", "Mia", "usual", {"ping": 90, "limit": 50}) == "90 ms is too much. 50"
    for objSaying in houserules.SAYINGS:
        strGaps = houserules.EVERYWHERE + objSaying.strMore
        assert all(strGap in strGaps for strGap in re.findall(r"\{\w+\}", houserules.usual(objSaying, objSaying.strUsual)))


def test_somebody_asks_for_their_rank(games, bench, tmp_path: Path) -> None:  # noqa: F811
    """!rank in the chat is answered for everybody to read, once in a while."""
    objServer = add_standin(games, tmp_path / "mine")
    objServer.want(True)
    until(lambda: objServer.strState == ON and objServer.objTask is None, 20)
    objServer.objLadder.look([Player("Mia", 1)], "one", 1000.0)
    objServer.objLadder.of("Mia").intRank, objServer.objLadder.of("Mia").intXp = 12, 1150
    for strSaid in ("<Mia> !rank", "<Mia> !RANK", "<Ben> !mmr", "<Ben> what is !rank"):
        objServer.objRunner.press(f"raw {strSaid}")
    until(lambda: any("Mia: rank 12, MMR 1150" in strLine for strLine in objServer.lstLines))
    until(lambda: any("Ben: no rank yet" in strLine for strLine in objServer.lstLines))
    assert sum("Mia: rank" in strLine for strLine in objServer.lstLines) == 1
