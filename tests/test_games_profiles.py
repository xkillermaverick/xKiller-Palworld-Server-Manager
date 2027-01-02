"""What a game or an account tells about a player: whom it asks, how often, and what it makes of the answer."""

from __future__ import annotations

import json
import urllib.error
from pathlib import Path
from typing import Any

import pytest

from conftest import spin, until
from test_games_server import add_standin, games  # noqa: F401 - the fixture is used by its name
from xkpal.core.download import DownloadError
from xkpal.core.games import asking, catalog, profiles
from xkpal.core.games.ladder import Ladder
from xkpal.core.games.profiles import Profile, Profiles
from xkpal.core.settings import GameServerSettings

ANN, BOB = "76561198000000001", "76561198000000002"


@pytest.mark.parametrize(
    ("strLine", "strIs"),
    [
        ('L 01/01/2027 - 10:00:00: "Ann<2><[U:1:39734273]><>" entered the game', ANN),
        ('L 01/01/2027 - 10:00:00: "Ann<2><STEAM_0:1:19867136><>" entered the game', ANN),
        (f"PlayerSpawnedInWorld (OwnerID='Steam_{ANN}', PlayerName='Ann')", ANN),
        (f"Ann [{ANN}] has entered the game", ANN),
        ("Ann joined the game", ""),
        ("Ann 12345678901234567 joined", ""),
        # A name can look like an account of somebody else. Two different ones in a line say nothing.
        (f'"{BOB}<2><[U:1:39734273]><>" entered the game', ""),
    ],
)
def test_the_account_in_a_line(strLine: str, strIs: str) -> None:
    """Games write it in three ways."""
    assert profiles.steam_of(strLine) == strIs


def test_where_somebody_comes_from() -> None:
    """Players come from consoles and other shops too. A name says nothing about that."""
    for strLine, strName, strIs in (
        (f"Ann [{ANN}] has entered the game", "Ann", "PC (Steam)"),
        ("Ann [UniqueNetId:0002abc Platform:XSX] joined this ARK!", "Ann", "Xbox"),
        ("Player connected: Ann, xuid: 2535412345678901", "Ann", ""),
        ("Ann [UniqueNetId:0002abc Platform:PS5] joined this ARK!", "Ann", "PlayStation"),
        ("Ann [UniqueNetId:0002abc Platform:WinGDK] joined this ARK!", "Ann", "PC (Microsoft Store)"),
        ("XboxFan joined the game", "XboxFan", ""),
    ):
        assert profiles.from_of(strLine, strName) == strIs


def test_what_somebody_begins_with() -> None:
    """Hours and kills say a little, a level on FACEIT more, and nothing puts anybody near the top."""
    assert Profile().begin == 0 and Profile(intHours=3).begin == 1
    assert [Profile(intHours=intOne).begin for intOne in (100, 1000, 5000)] == [7, 13, 18]
    assert Profile(intHours=1000, dblKills=1.5).begin == 20 and Profile(intHours=1000, dblKills=0.1).begin == 8
    assert Profile(intHours=90000, dblKills=9).begin == profiles.HIGHEST
    assert Profile(strShown="FACEIT 7", intRank=21, intHours=9000).begin == 21 and Profile(intRank=50).begin == 30


def test_only_the_game_itself_counts() -> None:
    """A collection and an add-on have the hours of other games. They are shown, and change no rank."""
    for strId in profiles.ELSEWHERE:
        objGame = catalog.of(strId)
        assert objGame is not None and objGame.number("play") and profiles.app_of(objGame) == 0, strId
    assert profiles.app_of(catalog.of("rust")) == 252490
    assert Profile(strOther="Rust 9,000 h").begin == 0
    assert Profile(intHours=100, strOther="Rust 9,000 h").begin == Profile(intHours=100).begin


class _Services:
    """Steam and FACEIT."""

    def __init__(self) -> None:
        """Know Ann."""
        self.lstAsked: list[tuple[str, dict]] = []
        self.dicRefuse: dict[str, int] = {}

    def fetch(self, strUrl: str, *, dicHeaders: dict | None = None, **_dicMore: Any) -> Any:
        """Answers."""
        self.lstAsked.append((strUrl, dicHeaders or {}))
        for strPart, intCode in self.dicRefuse.items():
            if strPart in strUrl:
                raise DownloadError("no") from (
                    urllib.error.HTTPError("x", intCode, "", None, None) if intCode else OSError()
                )
        if "GetOwnedGames" in strUrl:
            lstGames = [
                {"appid": 730, "name": "Counter-Strike 2", "playtime_forever": 74460},
                {"appid": 10, "name": "Counter-Strike", "playtime_forever": 59},
                {"appid": 440, "name": "Team Fortress 2", "playtime_forever": 6000},
                {"appid": 976730, "name": "Halo: The\nMaster Chief Collection", "playtime_forever": 600000},
                {"appid": 70, "playtime_forever": 900000},
            ]
            return {"response": {"games": lstGames} if ANN in strUrl else {}}
        if "GetUserStatsForGame" in strUrl:
            lstStats = [{"name": "total_kills", "value": 300}, {"name": "total_deaths", "value": 200}]
            return {"playerstats": {"stats": lstStats}} if ANN in strUrl else {"playerstats": {}}
        return {"games": {"cs2": {"skill_level": 7, "faceit_elo": 1500}}}


@pytest.fixture
def services(monkeypatch: pytest.MonkeyPatch) -> _Services:
    """Nothing leaves this computer."""
    objServices = _Services()
    monkeypatch.setattr(profiles, "fetch_json", objServices.fetch)
    monkeypatch.setattr(profiles, "_BETWEEN", 0)
    return objServices


def _make(pthRoot: Path, **dicKeys: str) -> Profiles:
    """Asks at once instead of in the background."""
    return Profiles(pthRoot / "profiles.json", lambda strName: dicKeys.get(strName, ""), lambda fncWork: fncWork())


def test_it_asks_once_and_remembers(services: _Services, tmp_path: Path) -> None:
    """Three questions for Counter-Strike 2, and none again for days, also after a restart."""
    objAll = _make(tmp_path, steam_key="S", faceit_key="F")
    assert objAll.of(730, ANN) is None, "the first time nobody waits for it"
    objAnn = objAll.of(730, ANN)
    assert (objAnn.strShown, objAnn.intRank, objAnn.intHours, objAnn.dblKills) == ("FACEIT 7", 21, 1241, 1.5)
    assert len(services.lstAsked) == 3 and services.lstAsked[-1][1] == {"Authorization": "Bearer F"}
    assert _make(tmp_path, steam_key="S", faceit_key="F").of(730, ANN).intHours == 1241 and len(services.lstAsked) == 3
    assert objAnn.strOther == "Halo: The Master Chief Collection (10,000\u00a0h), Team Fortress 2 (100\u00a0h)"
    # Another game: no FACEIT there, and without hours no question about kills.
    objAll.of(252490, ANN)
    objRust = objAll.of(252490, ANN)
    assert len(services.lstAsked) == 4 and (objRust.intHours, objRust.dblKills, objRust.begin) == (0, 0.0, 0)
    assert "Counter-Strike 2 (1,241\u00a0h)" in objRust.strOther, "what somebody did elsewhere is only shown"
    assert set(json.loads((tmp_path / "profiles.json").read_text("utf-8"))) == {f"730:{ANN}", f"252490:{ANN}"}


def test_without_a_key_nobody_is_asked(services: _Services, tmp_path: Path) -> None:
    """And nobody is asked about somebody without an account."""
    assert _make(tmp_path).of(730, ANN) is None and not services.lstAsked
    objAll = _make(tmp_path, steam_key="S")
    assert objAll.of(730, "") is None and objAll.of(0, "") is None and not services.lstAsked
    # A game without a number of its own: one question, for what else somebody plays.
    objAll.of(0, ANN)
    assert len(services.lstAsked) == 1 and objAll.of(0, ANN).strOther and not objAll.of(0, ANN).begin


def test_who_keeps_it_private(services: _Services, tmp_path: Path) -> None:
    """Nothing is known then, which is remembered too."""
    services.dicRefuse = {"GetUserStatsForGame": 403}
    objAll = _make(tmp_path, steam_key="S")
    objAll.of(730, BOB)
    intAsked = len(services.lstAsked)
    assert objAll.of(730, BOB) == Profile(dblAt=objAll.of(730, BOB).dblAt) and len(services.lstAsked) == intAsked
    assert not objAll.strProblem


def test_a_wrong_key_and_a_service_that_is_down(services: _Services, tmp_path: Path) -> None:
    """Both make a pause. Only the key is something the host can do something about."""
    services.dicRefuse = {"GetOwnedGames": 403}
    objAll = _make(tmp_path, steam_key="S")
    for _intAt in range(5):
        assert objAll.of(730, ANN) is None
    assert len(services.lstAsked) == 1 and objAll.strProblem == "Steam does not accept your key."
    services.dicRefuse = {"GetOwnedGames": 0}
    objAll = _make(tmp_path, steam_key="S")
    objAll.of(730, ANN), objAll.of(730, BOB)
    assert len(services.lstAsked) == 2 and not objAll.strProblem


def test_somebody_new_begins_where_they_belong(tmp_path: Path) -> None:
    """Only until they played a round that counts, and only when the host wants that."""
    objOwn = GameServerSettings()
    objLadder = Ladder(tmp_path / "ladder.json", objOwn=objOwn)
    objLadder.look([asking.Player("Ann", 0), asking.Player("Bob", 0)], "one", 1000.0)
    objLadder.know("Ann", Profile("FACEIT 7", 21, 1240, 1.5, strOther="Rust 90 h"))
    objAnn = objLadder.of("Ann")
    assert (objAnn.intRank, objAnn.intXp, objAnn.about, objAnn.rank) == (21, 3000, "FACEIT 7", "≈ 21")
    assert objAnn.known == ["FACEIT 7", "1,240 hours", "K/D 1.5", "Also plays Rust 90 h"]
    assert objLadder.of("Bob").rank == "" and objLadder.of("Bob").about == "N/A"
    # A guess stands below everybody who really played.
    objLadder.of("Bob").intRank, objLadder.of("Bob").intRated = 2, 1
    assert [objOne.strName for objOne in objLadder.best()] == ["Bob", "Ann"]
    objLadder.know("Bob", Profile("FACEIT 9", 27))
    assert objLadder.of("Bob").intRank == 2, "who has a rank keeps it"
    objOwn.strNewBegin = ""
    objLadder.look([asking.Player("Cat", 0)], "one", 1010.0)
    objLadder.know("Cat", Profile("FACEIT 9", 27))
    assert objLadder.of("Cat").intRank == 0 and objLadder.of("Cat").about == "FACEIT 9"


def test_the_server_learns_it(games, services: _Services, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """From the line of the log to the player, without anybody waiting for it. A level comes from the game itself."""
    objServer = add_standin(games, tmp_path / "mine")
    games.objEngine.objSecrets.set("steam_key", "S")
    monkeypatch.setattr(profiles, "app_of", lambda _objGame: 730)
    monkeypatch.setattr(type(objServer), "_tell", lambda _objSelf, strLine: "Ann has 30 experience levels")
    objServer._understand(f"[10:00:00] [Server thread {ANN}]: Ann joined the game")
    objServer._look_at_players()
    until(lambda: objServer.objPart.objProfiles.of(730, ANN))
    spin(lambda: objServer._look_at_players() or objServer.objLadder.of("Ann").intHours == 1241)
    objAnn = objServer.objLadder.of("Ann")
    spin(lambda: objServer._look_at_players() or objAnn.about == "Level 30")
    assert objAnn.rank == "≈ 21"
    games.objEngine.objSecrets.set("steam_key", "")
