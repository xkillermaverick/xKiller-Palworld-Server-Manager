"""Signs of cheating on servers of other games. The rules in here are made up: the real ones come from the website."""

from __future__ import annotations

import copy
import time
from pathlib import Path
from typing import Any

import pytest

from conftest import Bench
from test_games_server import _events, _run, _wait, games, mine  # noqa: F401 - the fixtures are used by their names
from xkpal.core.events import Kind
from xkpal.core.files import write_json
from xkpal.core.games import catalog, signs
from xkpal.core.games.neighbours import Neighbours, address
from xkpal.core.games.signs import BAN, KICK, WATCH, read_rules

RULES: dict[str, Any] = {
    "kinds": [{"id": "speed", "words": "fast"}, {"id": "reach", "words": "arm"}],
    "lines": [
        {"find": r"(?<by>Guard) says (?<name>\w+) (?<text>.+)", "weight": 1},
        {"find": r"(?<name>\w+) (?<text>never could do that)", "weight": 3, "from": "The server"},
        {"find": r"(?<name>\w+) (?<text>only there)", "weight": 3, "games": ["rust"]},
    ],
    "near": r"\bcheat",
    "sure": 3,
    "ban": 2,
    "day": 2,
    "month": 5,
}
_JAVA = catalog.of("minecraft-java")


def _read(strLine: str, objGame: catalog.Game = _JAVA) -> signs.Sign | None:
    """What one line says."""
    return read_rules(RULES).read(objGame, strLine, ["Ben", "Benno", "Cheata"], 1000)


def test_lines_that_say_something() -> None:
    """By a program that looks for cheaters, by the server, and by a word beside a name."""
    objSign = _read("[12:00:00]: Guard says Ben walks fast")
    assert (objSign.strWho, objSign.strFrom, objSign.strCheat, objSign.dblWeight) == ("Ben", "Guard", "a speed hack", 1)
    assert _read("[12:00:00]: Ben never could do that").strFrom == "The server"
    assert _read("[12:00:00]: Benno was seen cheating").strWho == "Benno"
    assert _read("[12:00:00]: Ben only there") is None
    assert _read("[12:00:00]: Cheata joined the game") is None, "a name is no sign"
    assert _read("[12:00:00]: the world cheats") is None, "nobody is named"


def test_what_players_write_never_counts() -> None:
    """Otherwise anybody could have another one kicked."""
    for strText in ("Guard says Ben walks fast", "Ben never could do that", "Ben is a cheater"):
        assert _read(f"[12:00:00] [Server thread/INFO]: <Mia> {strText}") is None
    # Without a way to tell the chat of a game apart, only the sure lines count.
    objOther = next(objGame for objGame in catalog.all_games() if not objGame.says("chat"))
    assert _read("Mia: Ben is a cheater", objOther) is None
    assert _read("Guard says Ben walks fast", objOther) is not None


def test_when_it_is_enough() -> None:
    """Hints end with a kick, however many there are. Only what is certain bans."""
    objRules = read_rules(RULES)

    def judge(*tupSigns: tuple[float, float]) -> str:
        """Each with its weight and how long ago."""
        lstSigns = [signs.Sign("Ben", 10 * signs.DAY - dblAgo, "x", "", "", dblWeight) for dblWeight, dblAgo in tupSigns]
        return objRules.judge(lstSigns, 10 * signs.DAY).strDo

    assert judge((1, 0)) == WATCH
    assert judge((1, 0), (1, 100)) == KICK
    assert judge((1, 0), (1, 2 * signs.DAY)) == WATCH
    assert judge(*[(1, 0)] * 50) == KICK
    assert judge((3, 0)) == KICK
    assert judge((3, 0), (3, 5 * signs.DAY)) == BAN


@pytest.mark.parametrize(
    "dicWrong",
    [
        {"lines": [{"find": "(", "weight": 1}]},
        {"ban": 0},
        {"ban": 1},
        {"kinds": None},
        {"kinds": [{"id": "new", "words": "x"}]},
        {"near": "x" * 5000},
        {"day": "much"},
    ],
)
def test_rules_that_make_no_sense_are_left_out(dicWrong: dict[str, Any]) -> None:
    """All of them, so that no half of them bans somebody."""
    assert read_rules(copy.deepcopy(RULES) | dicWrong) is None
    assert read_rules(None) is None
    assert read_rules([RULES]) is None


def test_a_server_tells_kicks_and_bans(bench: Bench, mine) -> None:  # noqa: F811
    """As far as somebody wants it, and never those who are trusted."""
    bench.objEngine.objWebsite.objSigns = read_rules(RULES)
    mine.objOwn.lstTrusted = ["olive"]
    _run(mine)
    for strName in ("Ben", "Olive"):
        mine.objRunner.press(f"join {strName}")
    assert _wait(mine, lambda: mine.players == 2)
    lstTold: list[tuple[str, str]] = []
    mine.act = lambda strWhat, strWho: lstTold.append((strWhat, strWho))
    mine.objRunner.press("raw Olive never could do that")
    mine.objRunner.press("raw Ben never could do that")
    assert _wait(mine, lambda: f"{Kind.PLAYER_RULE} Ben probably uses a cheat on My world" in _events(bench))
    assert lstTold == [], "by itself it only tells"
    mine.objOwn.strCheaters = "ban"
    mine._lstSigns[0].dblAt -= 100
    mine.objRunner.press("raw Ben never could do that")
    assert _wait(mine, lambda: lstTold == [("ban", "Ben")])
    mine._lstSigns[1].dblAt -= 100
    mine.objOwn.strCheaters = "kick"
    mine.objRunner.press("raw Ben never could do that")
    assert _wait(mine, lambda: lstTold[1:] == [("kick", "Ben")])
    assert not any("Olive probably" in strOne for strOne in _events(bench))
    # It is known after the app was opened again, for a month.
    assert len(mine._signs_before()) == 3
    assert signs.fresh(mine._lstSigns, time.time() + 31 * signs.DAY) == []


def test_stones_for_each_diamond(bench: Bench, mine) -> None:  # noqa: F811
    """What somebody mined between two looks counts, and the limits are not in the app."""
    dicOre = {"diamonds": 5, "stones": 3, "anew": 100, "weight": 1}
    objRules = read_rules(RULES | {"ore": dicOre})
    assert objRules.dig((10, 1000), (15, 1014)) == (True, "5 diamonds in only 14 stones")
    assert objRules.dig((10, 1000), (15, 1015)) == (False, "")
    assert objRules.dig((10, 1000), (14, 1000)) == (False, "") and objRules.dig((0, 0), (1, 101)) == (True, "")
    assert read_rules(RULES).dig((0, 0), (500, 0)) == (False, ""), "without the rule nobody is suspected"
    bench.objEngine.objWebsite.objSigns = objRules
    _run(mine)
    mine.objRunner.press("join Ben")
    assert _wait(mine, lambda: mine.players == 1)
    pthStats = mine.worlds / "stats" / "0a1b-2c3d.json"
    pthStats.parent.mkdir(parents=True)
    write_json(mine.root / "usercache.json", [{"name": "Ben", "uuid": "0a1b-2c3d"}])
    for intDiamonds, intStones in ((2, 900), (9, 905)):
        dicMined = {
            "minecraft:diamond_ore": 1,
            "minecraft:deepslate_diamond_ore": intDiamonds - 1,
            "minecraft:stone": intStones,
        }
        write_json(pthStats, {"stats": {"minecraft:mined": dicMined}})
        mine._dig(time.time())
    strTitle = f"{Kind.PLAYER_RULE} Ben probably uses X-ray on My world"
    assert strTitle in _events(bench)
    assert mine._lstSigns[-1].strText == "7 diamonds in only 5 stones"


def test_the_address_of_a_banned_one(bench: Bench, mine, tmp_path: Path) -> None:  # noqa: F811
    """Only told, without the address itself in any file, and never for addresses at home."""
    objAll = Neighbours(tmp_path / "addresses.json")
    assert [address(strOne) for strOne in ("/8.8.8.8:5555", "[2001:4860:4860::8888]:7", "192.168.1.4", "x", "")] == [
        "8.8.8.8",
        "2001:4860:4860::8888",
        "",
        "",
        "",
    ]
    assert objAll.came("Ben", "8.8.8.8:1") == ""
    objAll.ban("ben")
    objAll.ban("Nobody")
    assert "8.8.8.8" not in (tmp_path / "addresses.json").read_text()
    assert objAll.came("Ben", "8.8.8.8:2") == "" and objAll.came("Bennett", "8.8.8.8:3") == "ben"
    assert Neighbours(tmp_path / "addresses.json").came("Mia", "8.8.8.8") == "ben"
    objAll.unban("BEN")
    assert objAll.came("Mia", "8.8.8.8") == ""
    mine._objNeighbours = objAll
    objAll.ban("Ben")
    mine._neighbour("Mia", "8.8.8.8")
    assert any("Mia has the same address as Ben" in strOne for strOne in _events(bench))
