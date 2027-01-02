"""The maps of the servers of Halo: in the file and with the words each of them wants, and nothing lost that was there."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtWidgets import QPushButton

from conftest import spin, words
from test_games_listening import Halo
from test_games_server import games  # noqa: F401 - the fixture is used by its name
from xkpal.core.games import catalog, talking
from xkpal.core.games.rounds import Round, Rounds, RoundsError, possible
from xkpal.ui.gamewindow import GameWindow, tabs

_TWO = [Round("bloodgulch", "ctf", 4, 0), Round("sidewinder", "team_slayer")]


@pytest.fixture
def one(games: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
    """Makes a server of Halo. Most of them only run on Windows, so the name of the program is taken from there."""
    monkeypatch.setattr(catalog.Game, "program", property(lambda objSelf: objSelf.text("win")))

    def make(strGame: str, dicFiles: dict[str, str | bytes] | None = None) -> Rounds:
        """In a folder with these files."""
        pthRoot = tmp_path / strGame
        for strName, varIs in {catalog.of(strGame).program: "", **(dicFiles or {})}.items():
            (pthRoot / strName).parent.mkdir(parents=True, exist_ok=True)
            (pthRoot / strName).write_bytes(varIs if isinstance(varIs, bytes) else varIs.encode())
        return Rounds(games.add(catalog.of(strGame), "", str(pthRoot)))

    return make


def _map(intMade: int, strName: str, intKind: int = 1) -> bytes:
    """The beginning of a map."""
    bytHead = bytearray(2048)
    bytHead[:8], bytHead[2044:] = b"daeh" + intMade.to_bytes(4, "little"), b"toof"
    bytHead[0x20 : 0x20 + len(strName)] = strName.encode()
    bytHead[0x60] = bytHead[0x14C] = intKind
    return bytes(bytHead)


def test_halo_1(one: Any) -> None:
    """Its own commands between the others, or the file of SAPP with the start of SAPP beside it."""
    objPlain = one(
        "halo-pc", {"init.txt": 'sv_name "Us"\r\nsv_mapcycle_add wizard slayer\r\nsv_mapcycle_begin\r\nsv_public 1\r\n'}
    )
    assert objPlain.read() == [Round("wizard", "slayer")] and not objPlain.sized and not objPlain.take
    objPlain.keep(_TWO)
    assert objPlain.file.read_bytes().decode().split("\r\n") == [
        'sv_name "Us"',
        'sv_mapcycle_add bloodgulch "ctf"',
        'sv_mapcycle_add sidewinder "team_slayer"',
        "sv_mapcycle_begin",
        "sv_public 1",
        "",
    ]
    assert objPlain.file.with_name("init.txt.before").is_file()
    objPlain.keep([])
    assert "mapcycle" not in objPlain.file.read_text()

    dicFiles = {"SAPP.dll": "", "init.txt": "sv_mapcycle_begin\r\nsv_public 1\r\n"}
    dicFiles |= {
        "maps/arena.map": _map(609, "arena"),
        "maps/a10.map": _map(609, "a10", 0),
        "maps/bitmaps.map": _map(609, "b"),
    }
    objSapp = one("halo-ce", dicFiles)
    objSapp.keep(_TWO)
    assert objSapp.file.read_bytes() == b"bloodgulch:ctf:4:16\r\nsidewinder:team_slayer:0:16\r\n"
    assert objSapp.read() == _TWO and objSapp.sized == 16 and objSapp.take == "mapcycle_begin"
    assert (objSapp.objServer.root / "init.txt").read_bytes() == b"sv_public 1\r\nload\r\nmapcycle_begin\r\n"
    lstMaps, lstKinds = objSapp.names()
    assert lstMaps[0] == ("arena", "arena") and ("bloodgulch", "Blood Gulch") in lstMaps and "ctf" in lstKinds
    assert not {"a10", "b"} & {strMap for strMap, _strName in lstMaps}


def test_halo_2(one: Any) -> None:
    """Game types somebody made stay, and how often a game comes too. The setting gets the name of a new playlist."""
    strOld = "; ours\n[Playlist]\nShuffle = On\n[Custom Variant]\nName = Ours\nBase Variant = Slayer\n\n[Match]\nVariant = Ours\nMap = Lockout\nWeight = 3\n"
    objOld = one(
        "halo-2", {"mine.hpl": strOld, "h2serverconfig1.ini": "[H2ConfigurationVersion:1]\nserver_playlist = mine.hpl\n"}
    )
    assert objOld.read() == [Round("Lockout", "Ours")] and objOld.take == f'play "{objOld.file}"'
    objOld.keep([Round("Turf", "Slayer", 2, 8), *objOld.read()])
    strNew = objOld.file.read_bytes().decode()
    assert strNew.startswith(
        "; ours\r\n[Playlist]\r\nShuffle = On\r\n[Custom Variant]\r\nName = Ours\r\nBase Variant = Slayer\r\n\r\n"
    )
    assert strNew.endswith(
        "[Match]\r\nVariant = Slayer\r\nMap = Turf\r\nMinimum Players = 2\r\nMaximum Players = 8\r\n\r\n"
        "[Match]\r\nVariant = Ours\r\nMap = Lockout\r\nWeight = 3\r\n"
    )
    assert objOld.read() == [Round("Turf", "Slayer", 2, 8), Round("Lockout", "Ours")]
    objNew = one("halo-2-lan", {"maps/needle.map": _map(8, "")})
    objNew.keep([Round("Uplift", "Swords")])
    assert objNew.file.name == "outpost.hpl" and objNew.read() == [Round("Uplift", "Swords")]
    assert objNew.names()[0][0] == ("Uplift", "Uplift")


def test_the_master_chief_collection(one: Any) -> None:
    """What the app does not know of a game stays, and missions too. A server with a playlist names no single map."""
    dicOld = {
        "name": "Ours",
        "games": [{"map": "Guardian", "game": "Slayer", "rules": "x", "players": "8"}, {"mission": "a10"}],
    }
    strToml = 'game = "game"\n[[server]]\nname = "A"\nmap = "The Pit"\nplaylist = "mine.json"\n[[server]]\nmap = "B"\n'
    objOne = one("halo3-project-reclaimer", {"mine.json": json.dumps(dicOld), "dedicated.toml": strToml})
    assert objOne.read() == [Round("Guardian", "Slayer", 8, 8)] and objOne.voted and objOne.sized == 127
    objOne.keep([Round("halo2_lockout", "slayer", 4, 0), Round("Guardian", "Slayer")])
    dicNew = json.loads(objOne.file.read_text("utf-8"))
    assert dicNew["name"] == "Ours" and dicNew["games"] == [
        {"map": "halo2_lockout", "game": "slayer", "players": "4-127"},
        {"map": "Guardian", "game": "Slayer", "rules": "x"},
        {"mission": "a10"},
    ]
    lstServers = tomllib.loads((objOne.objServer.root / "dedicated.toml").read_text("utf-8"))["server"]
    assert lstServers == [{"name": "A", "playlist": "mine.json"}, {"map": "B"}]
    with pytest.raises(RoundsError, match="there already"):
        objOne.keep([Round("Guardian", "Slayer"), Round("guardian", "slayer")])
    with pytest.raises(RoundsError, match="Choose a map"):
        objOne.keep([Round("../../x", "Slayer")])


def test_a_campaign_together(one: Any) -> None:
    """It excludes a playlist and bots, and both come back without it. A group somebody wrote in one line is replaced."""
    strToml = 'game = "game"\n\n[defaults]\ncombat_bots = 4\n\n[[server]]\nname = "A"\ncampaign = { mission = "a10" }\n'
    objServer = one("halo3-project-reclaimer", {"dedicated.toml": strToml}).objServer
    pthToml = objServer.root / "dedicated.toml"

    def now() -> dict[str, Any]:
        """Its first server and what counts for all."""
        dicAll = tomllib.loads(pthToml.read_text("utf-8"))
        return dicAll["server"][0] | {"bots": dicAll["defaults"].get("combat_bots")}

    assert objServer.change({"playlist": "p.json", "campaign_difficulty": "heroic"}) == ""
    assert now()["playlist"] == "p.json" and now()["bots"] == 4
    assert objServer.change({"campaign": "03a_oldmombasa"}) == ""
    assert now() == {"name": "A", "campaign": {"mission": "03a_oldmombasa", "difficulty": "heroic"}, "bots": None}
    assert "# combat_bots = 4" in pthToml.read_text("utf-8"), "only the file knew it"
    assert objServer.form()[0]["campaign"] == "03a_oldmombasa"
    assert objServer.change({"campaign": ""}) == ""
    assert now() == {"name": "A", "playlist": "p.json", "bots": None}


def test_the_others(one: Any) -> None:
    """OpenCE and Halo 4 have settings for it, and the players of Halo Online vote."""
    objOpen = one("halo-opence", {"config.toml": '[server]\nrotation = "wizard:ctf+score=5"\n'})
    assert objOpen.read() == [Round("wizard", "ctf+score=5")]
    objOpen.keep([Round("mcc_maps\\1\\Lava", "king"), *objOpen.read()])
    dicServer = tomllib.loads((objOpen.objServer.root / "config.toml").read_text("utf-8"))["server"]
    assert dicServer["rotation"] == "mcc_maps\\1\\Lava:king, wizard:ctf+score=5" and objOpen.read()[0].strKind == "king"
    with pytest.raises(RoundsError, match="at least one"):
        objOpen.keep([])

    objFour = one(
        "halo-4", {"server.cfg": "map_pool = ca_canyon\nmap_variants = ca_canyon:ctf\nmap = x\ngame_variant = y\n"}
    )
    assert objFour.read() == [Round("ca_canyon", "ctf")]
    objFour.keep([Round("ca_basin", "swat"), *objFour.read()])
    strNew = (objFour.objServer.root / "server.cfg").read_text("utf-8")
    assert (
        "map_pool = ca_basin,ca_canyon\nmap_variants = ca_basin:swat,ca_canyon:ctf\nmap = ca_basin\ngame_variant = swat"
        in strNew
    )

    dicVotes = {"Maps": [{"mapName": "guardian", "displayName": "G"}], "Types": [{"typeName": "Slayer", "commands": ["x"]}]}
    objVotes = one("halo-online", {"mods/server/voting.json": json.dumps(dicVotes)})
    assert objVotes.read() == [Round("guardian", "Slayer")]
    objVotes.keep([*objVotes.read(), Round("chill", "Team BRs")])
    dicNew = json.loads(objVotes.file.read_text("utf-8"))
    assert dicNew["Maps"] == [{"mapName": "guardian", "displayName": "G"}, {"displayName": "Narrows", "mapName": "chill"}]
    assert dicNew["Types"][0]["commands"] == ["x"] and [objOne.strMap for objOne in objVotes.read()] == ["guardian", "chill"]
    objVotes.file.write_text("{", "utf-8")
    with pytest.raises(RoundsError, match="cannot be read"):
        objVotes.read()
    strIni = "[server]\nname=x\n[playlist]\n1=Team Slayer | Lockout | score=25\n2=Oddball | Turf\n\n[web]\nport=8080\n"
    objXbox = one("halo-2-recomp", {"halo2_recomp.exe": "", "server/server.ini": strIni})
    assert objXbox.read() == [Round("Lockout", "Team Slayer"), Round("Turf", "Oddball")]
    objXbox.keep([Round("Zanzibar", "1 Flag CTF"), objXbox.read()[0]])
    assert objXbox.file.read_bytes().decode().split("\r\n") == [
        *["[server]", "name=x", "[playlist]", "1=1 Flag CTF | Zanzibar", "2=Team Slayer | Lockout | score=25", ""],
        *["[web]", "port=8080", ""],
    ]
    assert ("Lockout", "Lockout") in objXbox.names()[0] and not possible("minecraft-java")


def test_what_a_server_has() -> None:
    """Project Reclaimer gives data, and OpenCE a list for people."""
    for strTalk, dicSays in (
        (
            "reclaimer",
            {
                "maps": {"data": {"entries": [{"name": "Lockout", "reference": "halo2_lockout"}, {"name": "Guardian"}]}},
                "modes": {"data": {"entries": [{"name": "Slayer"}]}},
            },
        ),
        ("opence", {"sv_maps": {"text": "Maps:\nbloodgulch  Blood Gulch\nwizard"}, "sv_gametypes": {"text": "ctf, flags"}}),
    ):
        objHalo = Halo(strTalk)
        try:
            objHalo.dicSays = dicSays
            lstMaps, lstKinds = talking.has(strTalk, objHalo.intPort, "secret")
            assert (lstMaps, lstKinds) in ((["halo2_lockout", "Guardian"], ["Slayer"]), (["bloodgulch", "wizard"], ["ctf"]))
            assert talking.has(strTalk, objHalo.intPort, "wrong") == ([], [])
        finally:
            objHalo.close()


def test_the_tab(one: Any, window: Any, answers: list) -> None:
    """Maps are added, moved and deleted, and the settings show the new playlist at once."""
    objRounds = one("halo-ce", {"SAPP.dll": "", "init.txt": "load\r\nmapcycle_begin\r\n"})
    frmOne = GameWindow(window, objRounds.objServer)
    frmOne.show()
    assert "Maps" in tabs(objRounds.objServer)
    frmOne.wgtTabs.pick(tabs(objRounds.objServer).index("Maps"))
    pnlMaps = frmOne.wgtStack.currentWidget()
    spin(lambda: "No maps chosen yet." in words(pnlMaps.pnlGames))

    def choose(strMap: str, strKind: str) -> None:
        """Adds one and waits for its line."""

        def fill(frmAsk: Any) -> bool:
            """What a person types."""
            frmAsk.cboMap.setCurrentText(strMap)
            frmAsk.cboKind.setCurrentText(strKind)
            frmAsk.numHigh.setValue(8)
            frmAsk.accept()
            return True

        intBefore = len(objRounds.read())
        answers.append(fill)
        pnlMaps._choose()
        spin(lambda: len(objRounds.read()) == intBefore + 1)

    choose("Blood Gulch", "ctf")
    choose("myownmap", "slayer")
    spin(lambda: "ctf · Up to 8 players" in words(pnlMaps.pnlGames) and "myownmap" in words(pnlMaps.pnlGames))
    assert objRounds.read() == [Round("bloodgulch", "ctf", 0, 8), Round("myownmap", "slayer", 0, 8)]
    dicButtons: dict[str, list[QPushButton]] = {}
    for btnOne in pnlMaps.pnlGames.findChildren(QPushButton):
        dicButtons.setdefault(btnOne.text(), []).append(btnOne)
    assert [btnOne.isEnabled() for btnOne in dicButtons["Up"]] == [False, True]
    dicButtons["Up"][1].click()
    assert [objOne.strMap for objOne in objRounds.read()] == ["myownmap", "bloodgulch"]
    dicButtons["Delete"][0].click()
    assert [objOne.strMap for objOne in objRounds.read()] == ["myownmap"]
    frmOne.close()
    frmOne.deleteLater()
