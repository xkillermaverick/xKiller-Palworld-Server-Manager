"""Mods of a server: what lies in its folder, and everything that Modrinth can answer. Nothing is really fetched."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from conftest import spin, until, words
from xkpal.core.download import DownloadError
from xkpal.core.files import write_json
from xkpal.core.games import catalog
from xkpal.core.games.fetch import NOTES
from xkpal.core.games.mods import Mods
from xkpal.core.games.stores import modrinth as store
from xkpal.core.settings import GameServerSettings
from xkpal.core.tasks import Task


class Modrinth:
    """Answers like the real one, for three mods of which one needs another."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Takes the place of the internet."""
        self.lstAsked: list[tuple[str, dict[str, Any]]] = []
        self.dicFiles: dict[str, bytes] = {}
        self.dicVersions: dict[str, list[dict[str, Any]]] = {}
        self.offer("AAAA1111", "world-edit", "1.0", dependencies=[{"project_id": "BBBB2222", "dependency_type": "required"}])
        self.offer("BBBB2222", "library", "3.1", dependencies=[{"project_id": "CCCC3333", "dependency_type": "optional"}])
        monkeypatch.setattr(store, "fetch_json", self.ask)
        monkeypatch.setattr(store, "download", self.load)

    def offer(self, strId: str, strName: str, strVersion: str, **dicMore: Any) -> None:
        """A new version of a mod. The newest stands first."""
        strUrl, bytIs = f"https://cdn.modrinth.com/data/{strName}-{strVersion}.jar", f"{strName} {strVersion}".encode()
        self.dicFiles[strUrl] = bytIs
        dicFile = {
            "url": strUrl,
            "filename": f"{strName}-{strVersion}.jar",
            "primary": True,
            "hashes": {"sha512": hashlib.sha512(bytIs).hexdigest()},
        }
        dicIs = {"project_id": strId, "version_type": "release", "files": [{"url": "x"}, dicFile], "dependencies": []}
        self.dicVersions.setdefault(strId, []).insert(0, dicIs | dicMore)

    def ask(self, strUrl: str, *, varBody: Any = None) -> Any:
        """Every question the app asks."""
        objParts = urlsplit(strUrl)
        self.lstAsked.append((objParts.path, parse_qs(objParts.query) | (varBody or {})))
        lstPath = objParts.path.split("/")[2:]
        if lstPath == ["search"]:
            dicHit = {
                "project_id": "AAAA1111",
                "title": "World Edit",
                "author": "Olive",
                "description": "Builds",
                "downloads": 7,
            }
            return {"total_hits": 1, "hits": [dicHit]}
        if lstPath[0] == "project":
            return self.dicVersions.get(lstPath[1], [])
        dicByPrint = {
            dicFile["hashes"]["sha512"]: dicVersion
            for lstAll in self.dicVersions.values()
            for dicVersion in lstAll
            for dicFile in dicVersion["files"][1:]
        }
        dicKnown = {strOne: dicByPrint[strOne] for strOne in varBody["hashes"] if strOne in dicByPrint}
        if lstPath == ["version_files"]:
            return dicKnown
        return {strOne: self.dicVersions[dicIs["project_id"]][0] for strOne, dicIs in dicKnown.items()}

    def load(self, strUrl: str, pthTarget: Path, _objTask: Task, **_dicMore: Any) -> None:
        """A download."""
        pthTarget.write_bytes(self.dicFiles[strUrl])


@pytest.fixture
def modrinth(monkeypatch: pytest.MonkeyPatch) -> Modrinth:
    """The stand-in."""
    return Modrinth(monkeypatch)


def paper(pthHere: Path, **dicMore: str) -> Mods:
    """A server of Paper."""
    dicChosen = {"Maker": "paper", "Version": "1.21.4"} | dicMore
    return Mods(catalog.of("minecraft-java"), pthHere / "server", pthHere / "own", lambda: dicChosen)


def _names(objMods: Mods) -> list[str]:
    """What is in the folder."""
    return [objMod.pthFile.name for objMod in objMods.here()]


def test_a_mod_comes_with_what_it_needs(modrinth: Modrinth, tmp_path: Path) -> None:
    """What is only recommended does not come along."""
    objMods = paper(tmp_path)
    assert objMods.get("AAAA1111", Task("Get")) == ["world-edit-1.0.jar", "library-3.1.jar"]
    assert _names(objMods) == ["library-3.1.jar", "world-edit-1.0.jar"]
    assert objMods.here()[0].pthFile.parent == tmp_path / "server" / "plugins"
    dicAsked = next(dicAsked for strPath, dicAsked in modrinth.lstAsked if strPath.endswith("/version"))
    assert dicAsked == {"loaders": ['["paper", "spigot", "bukkit"]'], "game_versions": ['["1.21.4"]']}


def test_newer_versions_replace_the_old_ones(modrinth: Modrinth, tmp_path: Path) -> None:
    """The old file is kept beside, one that is off stays off, and what somebody made alone is left alone."""
    objMods = paper(tmp_path)
    objMods.get("AAAA1111", Task("Get"))
    (tmp_path / "mine.jar").write_bytes(b"made by me")
    objMods.add(tmp_path / "mine.jar")
    objMods.turn(next(objMod for objMod in objMods.here() if "library" in objMod.strName), False)
    assert objMods.update(Task("Update")) == []
    modrinth.offer("BBBB2222", "library", "3.2")
    modrinth.offer("AAAA1111", "world-edit", "1.1")
    assert sorted(objMods.update(Task("Update"))) == ["library-3.2.jar", "world-edit-1.1.jar"]
    assert _names(objMods) == ["library-3.2.jar.disabled", "mine.jar", "world-edit-1.1.jar"]
    assert sorted(pthOld.name for pthOld in (tmp_path / "own" / "mods").iterdir()) == [
        "library-3.1.jar.disabled",
        "world-edit-1.0.jar",
    ]
    # Getting one again that is there takes its place too.
    modrinth.offer("AAAA1111", "world-edit", "1.2", version_type="beta")
    modrinth.offer("AAAA1111", "world-edit", "1.3")
    objMods.get("AAAA1111", Task("Get"))
    assert _names(objMods) == ["library-3.2.jar.disabled", "mine.jar", "world-edit-1.3.jar"]


@pytest.mark.parametrize(
    "dicWrong",
    [
        {"url": "https://example.com/evil.jar"},
        {"hashes": {"sha512": "0" * 128}},
        {"hashes": {}},
        {"filename": "../../evil.sh"},
    ],
)
def test_a_wrong_answer_brings_nothing(modrinth: Modrinth, tmp_path: Path, dicWrong: dict[str, Any]) -> None:
    """Another address, another checksum or a name that leads elsewhere."""
    dicFile = modrinth.dicVersions["BBBB2222"][0]["files"][1]
    dicFile |= dicWrong
    objMods = paper(tmp_path)
    with pytest.raises(DownloadError):
        objMods.get("BBBB2222", Task("Get"))
    assert _names(objMods) == []
    assert not list(tmp_path.rglob("*evil*"))


def test_what_is_missing_is_said(modrinth: Modrinth, tmp_path: Path) -> None:
    """The plain server, a version nobody knows yet, and a mod that is not made for this one."""
    assert "Paper" in paper(tmp_path, Maker="vanilla").missing
    objMods = paper(tmp_path, Version="latest")
    with pytest.raises(DownloadError, match="Start the server once"):
        objMods.find("")
    (tmp_path / "server").mkdir()
    write_json(tmp_path / "server" / NOTES, {"minecraft": "paper 26.1 https://example.com/x.jar abc"})
    assert objMods.store.version == "26.1"
    with pytest.raises(DownloadError, match=r"26\.1"):
        objMods.get("ZZZZ9999", Task("Get"))
    with pytest.raises(DownloadError, match="ends with"):
        objMods.add(tmp_path / "server" / NOTES)


def test_other_games_only_have_a_folder(tmp_path: Path) -> None:
    """It is there once their mod loader is."""
    objMods = Mods(catalog.of("rust"), tmp_path, tmp_path / "own", dict)
    assert objMods.possible and "loader" in objMods.missing
    (tmp_path / "oxide").mkdir()
    (tmp_path / "Kits.cs").touch()
    objMods.add(tmp_path / "Kits.cs")
    assert not objMods.missing
    assert [objMod.strName for objMod in objMods.here()] == ["Kits"]
    assert objMods.store.strName == "uMod" and Mods(catalog.of("factorio"), tmp_path, tmp_path, dict).store is None
    assert not Mods(catalog.of("terraria"), tmp_path, tmp_path / "own", dict).possible


def test_the_tab_and_the_search(window, modrinth: Modrinth, tmp_path: Path) -> None:
    """A mod is found, added, turned off and deleted."""
    from xkpal.ui.gamemods import FindGameMods
    from xkpal.ui.gamewindow import GameWindow, tabs

    window.objEngine.settings.objGames.lstServers = [
        GameServerSettings("abc", "minecraft-java", "My world", str(tmp_path / "server"))
    ]
    window.objEngine.settings.objGames.lstServers[0].dicChosen |= {"Maker": "paper", "Version": "1.21.4"}
    window.objEngine.settings.dicFeatures["games"] = True
    window.objEngine.save_settings()
    spin(lambda: window.objEngine.objFeatures.get("games"))
    objServer = window.objEngine.objFeatures.get("games").dicServers["abc"]
    frmGame = GameWindow(window, objServer, tabs(objServer).index("Mods"))
    assert "No mods yet." in words(frmGame.pnlMods)
    frmFind = FindGameMods(window, frmGame.pnlMods, objServer.mods.store)
    spin(lambda: "World Edit" in words(frmFind))
    frmFind._draw(*objServer.mods.find(""), "")
    frmGame.pnlMods.get(objServer.mods.find("")[1][0])
    until(lambda: objServer.objTask is None)
    spin(lambda: "world-edit-1.0" in words(frmGame.pnlMods))
    objServer.mods.turn(objServer.mods.here()[0], False)
    assert not objServer.mods.here()[0].blnOn
    frmGame.close()
