"""What runs beside a server: the script that hears the chat of Halo 1, and a program of the host's own."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest

from conftest import until
from test_games_rounds import one  # noqa: F401 - the fixture is used by its name
from test_games_server import _run, _wait, games, mine  # noqa: F401
from xkpal.core.games import catalog, helper, sapp
from xkpal.core.games.mods import Mods
from xkpal.core.games.server import ON


def test_the_script_is_put_in_and_taken_out(tmp_path: Path) -> None:
    """Two commands at the end of SAPP's own file, and every other line stays. Who turned scripts off gets none."""
    pthInit, pthScript = tmp_path / "sapp" / "init.txt", tmp_path / "sapp" / "lua" / "outpost.lua"
    pthInit.parent.mkdir()
    pthInit.write_bytes(b"afk_kick 300\r\nlua_load votekick\r\nsay \xfcber\r\n")
    assert not sapp.prepare(tmp_path, True) and not pthScript.exists(), "without SAPP nothing happens"
    (tmp_path / "SAPP.dll").write_bytes(b"")
    for _intTwice in range(2):
        assert sapp.prepare(tmp_path, True) and pthScript.is_file()
        assert pthInit.read_bytes() == b"afk_kick 300\r\nlua_load votekick\r\nsay \xfcber\r\nlua 1\r\nlua_load outpost\r\n"
    assert not sapp.prepare(tmp_path, False) and not pthScript.exists()
    assert pthInit.read_bytes() == b"afk_kick 300\r\nlua_load votekick\r\nsay \xfcber\r\nlua 1\r\n"
    pthInit.write_bytes(b"lua 0\r\n")
    assert not sapp.prepare(tmp_path, True) and pthInit.read_bytes() == b"lua 0\r\n"


def test_scripts_of_sapp(tmp_path: Path) -> None:
    """They stand among the mods. What the host wrote into the file of SAPP stays."""
    objMods = Mods(catalog.of("halo-ce"), tmp_path, tmp_path / "own", dict)
    assert "SAPP" in objMods.missing and objMods.here() == []
    (tmp_path / "sapp" / "lua").mkdir(parents=True)
    (tmp_path / "SAPP.dll").touch()
    pthInit = tmp_path / "sapp" / "init.txt"
    pthInit.write_bytes(b"max_idle 20\r\nlua 1\r\nlua_load  Old\r\n")
    for strName in ("old", "never", "outpost"):
        (tmp_path / "sapp" / "lua" / f"{strName}.lua").touch()
    pthNew = tmp_path / "my vote.lua"
    pthNew.write_text("-- mine")
    objMods.add(pthNew)
    assert [(objMod.strName, objMod.blnOn) for objMod in objMods.here()] == [
        ("my vote", True),
        ("never", False),
        ("old", True),
    ]
    assert pthInit.read_bytes().endswith(b'Old\r\nlua_load "my vote"\r\n')
    objMods.turn(objMods.here()[2], False)
    objMods.delete(objMods.here()[0])
    assert pthInit.read_bytes() == b"max_idle 20\r\nlua 1\r\n"
    pthInit.write_bytes(b"lua 0\r\n")
    assert not sapp.loaded(tmp_path)
    objMods.turn(objMods.here()[0], True)
    assert pthInit.read_bytes() == b"lua 1\r\nlua_load never\r\n" and sapp.loaded(tmp_path) == {"never"}
    assert sapp.prepare(tmp_path, True) and sapp.loaded(tmp_path) == {"never", "outpost"}
    assert [objMod.strName for objMod in objMods.here()] == ["never", "old"]


def test_what_the_script_wrote(tmp_path: Path) -> None:
    """Only whole lines, each once, and nothing from before the app was open."""
    pthNotes = tmp_path / "sapp" / "outpost.txt"
    pthNotes.parent.mkdir()
    pthNotes.write_bytes(b"Ann\told\n")
    objNotes = sapp.Notes(tmp_path)
    assert objNotes.fresh() == []
    with pthNotes.open("ab") as filNotes:
        filNotes.write(b"Ann\t!rank\nno tab\nBob\thi\tthere\nCat\thal")
    assert objNotes.fresh() == [("Ann", "!rank"), ("Bob", "hi\tthere")]
    with pthNotes.open("ab") as filNotes:
        filNotes.write(b"f\n")
    assert objNotes.fresh() == [("Cat", "half")] and objNotes.fresh() == []
    objNotes.begin()
    assert not pthNotes.exists() and objNotes.fresh() == []


def test_a_server_of_halo_1_hears(one: Any, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    """!rank gets its answer, and the channel on Discord what was said. Without SAPP it hears nothing."""
    objServer = one("halo-ce", {"SAPP.dll": "", "sapp/init.txt": ""}).objServer
    assert objServer.hears
    lstSaid: list[str] = []
    monkeypatch.setattr(objServer, "say", lstSaid.append)
    objServer.objOwn.strChannel = "1"
    (objServer.root / "sapp" / "outpost.txt").write_text("Ann\t!rank\n", "utf-8")
    objServer.hear()
    until(lambda: lstSaid == ["Ann: no rank yet"])
    assert list(objServer.lstNews) == [("Ann", "!rank")]
    objServer.objOwn.blnHearSapp = False
    assert not objServer.hears


def test_the_words_of_a_program_beside_it() -> None:
    """What is filled in stays one word, whatever stands in it."""
    dicFacts = {"process": "7", "port": "2302", "folder": "/a b", "players": "4"}
    assert helper.spell('-p {process} "{folder}" --bots={players} {other}', dicFacts) == [
        "-p",
        "7",
        "/a b",
        "--bots=4",
        "{other}",
    ]
    assert helper.spell('one "two', dicFacts) == ["one", '"two']


def test_it_comes_and_goes_with_the_server(mine: Any, tmp_path: Path) -> None:  # noqa: F811
    """Another number starts it anew. It ends with the server, and is known again when the app was closed between."""
    pthOut, pthProgram = tmp_path / "out.txt", tmp_path / "bring.py"
    pthProgram.write_text(
        f"#!{sys.executable}\nimport sys, time\nopen({str(pthOut)!r}, 'a').write(' '.join(sys.argv[1:]) + '|')\ntime.sleep(60)\n"
    )
    pthProgram.chmod(0o755)
    mine.objOwn.strHelper, mine.objOwn.strHelperWords, mine.objOwn.intHelperPlayers = str(pthProgram), "{port} {players}", 3
    _run(mine)
    assert _wait(mine, lambda: pthOut.exists() and pthOut.read_text() == f"{mine.port} 3|")
    mine.objOwn.intHelperPlayers = 5
    assert _wait(mine, lambda: pthOut.read_text() == f"{mine.port} 3|{mine.port} 5|") and mine._objHelper.running
    objAgain = helper.Helper(mine.own / "helper.json")
    assert objAgain.running and mine.strState == ON
    mine.want(False)
    assert _wait(mine, lambda: not mine._objHelper.running and not objAgain.running)
    assert not (mine.own / "helper.json").exists()
    assert helper.Helper(tmp_path / "x.json").look(str(tmp_path / "none"), "", {}) != ""
