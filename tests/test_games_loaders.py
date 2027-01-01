"""The loaders of mods, and what Thunderstore and uMod answer. Nothing is really fetched."""

from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path
from typing import Any

import pytest

from conftest import spin, until, words
from xkpal.core.download import DownloadError
from xkpal.core.games import catalog, loaders
from xkpal.core.games.mods import Mods
from xkpal.core.games.stores import thunder, umod
from xkpal.core.layout import LINUX, WINDOWS
from xkpal.core.settings import GameServerSettings
from xkpal.core.tasks import Task

PACK = "denikson-BepInExPack_Valheim"
DOOR = "winhttp.dll" if WINDOWS else "doorstop_libs/libdoorstop_x64.so"


class Web:
    """All of these websites at once."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Takes the place of the internet."""
        self.dicPackages: dict[str, dict[str, Any]] = {}
        self.dicFiles: dict[str, bytes] = {}
        self.dicPlugins: dict[str, dict[str, Any]] = {}
        self.strOxide, self.lstAsked = "2.0.1", list[str]()
        self.package(
            PACK,
            "5.4.1",
            {
                "README.md": "About",
                "BepInExPack_Valheim/winhttp.dll": "door",
                "BepInExPack_Valheim/doorstop_libs/libdoorstop_x64.so": "door",
                "BepInExPack_Valheim/BepInEx/core/BepInEx.Preloader.dll": "loader",
                "BepInExPack_Valheim/BepInEx/config/BepInEx.cfg": "as it comes",
            },
        )
        for objPart in (thunder, umod, loaders):
            monkeypatch.setattr(objPart, "fetch_json", self.ask)
            monkeypatch.setattr(objPart, "download", self.load)

    def package(self, strId: str, strVersion: str, dicFiles: dict[str, str], *lstNeeds: str) -> None:
        """A new version of a package on Thunderstore."""
        strFrom = f"https://thunderstore.io/package/download/{strId}/{strVersion}/"
        self.dicPackages[strId] = {
            "name": strId.partition("-")[2],
            "version_number": strVersion,
            "download_url": strFrom,
            "dependencies": list(lstNeeds),
        }
        self.dicFiles[strFrom] = _zip(dicFiles | {"manifest.json": f'{{"version_number": "{strVersion}"}}'})

    def plugin(self, strSlug: str, strName: str, strText: str) -> None:
        """A new version of a plugin on uMod."""
        bytIs = strText.encode()
        self.dicFiles[f"https://umod.org/plugins/{strName}.cs"] = bytIs
        strSum = hashlib.sha1(bytIs, usedforsecurity=False).hexdigest()
        self.dicPlugins[strSlug] = {"name": strName, "slug": strSlug, "latest_release_version_checksum": strSum}

    def ask(self, strUrl: str) -> Any:
        """Every question the app asks."""
        self.lstAsked.append(strUrl)
        if "/listing/" in strUrl:
            dicOne = {"namespace": "Olive", "name": "Big_Ships", "description": "Ships", "download_count": 9}
            return {"count": 41, "results": [dicOne, dicOne | {"name": "BepInExPack_Other"}]}
        if "/package/" in strUrl:
            return {"latest": self.dicPackages.get("-".join(strUrl.rstrip("/").split("/")[-2:]))}
        if "search.json" in strUrl:
            return {"total": 1, "data": [{"slug": "rust-kits", "name": "Kits", "title": "Rust Kits", "downloads": 5}]}
        if strUrl.endswith("latest.json"):
            return {"version": self.strOxide}
        return self.dicPlugins.get(strUrl.rpartition("/")[2].removesuffix(".json"))

    def load(self, strUrl: str, pthTarget: Path, _objTask: Task, **_dicMore: Any) -> None:
        """A download."""
        pthTarget.write_bytes(self.dicFiles[strUrl])


def _zip(dicFiles: dict[str, str]) -> bytes:
    """An archive with these files."""
    filBytes = io.BytesIO()
    with zipfile.ZipFile(filBytes, "w") as filZip:
        for strName, strText in dicFiles.items():
            filZip.writestr(strName, strText)
    return filBytes.getvalue()


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> Web:
    """The stand-in."""
    return Web(monkeypatch)


def _server(strGame: str, pthHere: Path) -> Mods:
    """A server of this game."""
    (pthHere / "server").mkdir()
    return Mods(catalog.of(strGame), pthHere / "server", pthHere / "own", dict)


def _with_bepinex(pthHere: Path) -> Mods:
    """One of Valheim with its loader."""
    objMods = _server("valheim", pthHere)
    assert objMods.offered == ("BepInEx",) and objMods.missing == "The server has no mod loader yet."
    assert objMods.get_loader("BepInEx", Task("Get")) == ["BepInEx"]
    return objMods


def test_the_loader_comes_and_can_be_turned_off(web: Web, tmp_path: Path) -> None:
    """Its files lie beside the game, and the system is told about it only while it is on."""
    objMods, pthRoot = _with_bepinex(tmp_path), tmp_path / "server"
    assert not objMods.missing and not objMods.offered
    assert sorted(pthOne.name for pthOne in pthRoot.iterdir()) == ["BepInEx", "doorstop_libs", "winhttp.dll"]
    assert (objMods.loader.strName, objMods.loader.strVersion, objMods.loader.blnOn) == ("BepInEx", "5.4.1", True)
    dicMore = loaders.surroundings(pthRoot, {"LD_LIBRARY_PATH": "/game/linux64"})
    if not LINUX:
        assert dicMore == {}
    else:
        assert dicMore["LD_PRELOAD"] == str(pthRoot / DOOR)
        assert dicMore["DOORSTOP_TARGET_ASSEMBLY"] == str(pthRoot / "BepInEx/core/BepInEx.Preloader.dll")
        assert dicMore["LD_LIBRARY_PATH"].endswith("doorstop_libs:/game/linux64")
    objMods.turn(objMods.loader, False)
    assert not objMods.loader.blnOn and not (pthRoot / DOOR).exists()
    assert loaders.surroundings(pthRoot, {}) == {}
    objMods.turn(objMods.loader, True)
    # A newer one leaves the settings alone.
    (pthRoot / "BepInEx/config/BepInEx.cfg").write_text("mine")
    web.package(PACK, "5.4.2", {"BepInExPack_Valheim/BepInEx/config/BepInEx.cfg": "new", "BepInExPack_Valheim/new.txt": ""})
    assert objMods.update(Task("Update")) == ["BepInEx"] and objMods.loader.strVersion == "5.4.2"
    assert (pthRoot / "BepInEx/config/BepInEx.cfg").read_text() == "mine"
    assert objMods.update(Task("Update")) == []


def test_every_part_of_a_mod_finds_its_place(web: Web, tmp_path: Path) -> None:
    """A folder for each, the settings beside the others, and what it needs comes first."""
    objMods, pthAll = _with_bepinex(tmp_path), tmp_path / "server" / "BepInEx"
    web.package("Ben-Library", "1.0.0", {"Library.dll": "code", "README.md": "About"})
    dicShips = {
        "BepInEx/plugins/Ships/Ships.dll": "code",
        "BepInEx/plugins/Ships/sail.png": "picture",
        "patchers/Early.dll": "code",
        "config/ships.cfg": "as it comes",
    }
    web.package("Olive-Big_Ships", "2.0.0", dicShips, f"{PACK}-5.4.1", "Ben-Library-1.0.0")
    assert objMods.get("Olive-Big_Ships", Task("Get")) == ["Ben-Library", "Olive-Big_Ships"]
    assert (pthAll / "plugins/Ben-Library/Library.dll").is_file()
    assert not (pthAll / "plugins/Ben-Library/README.md").exists()
    assert (pthAll / "plugins/Olive-Big_Ships/Ships/sail.png").is_file()
    assert (pthAll / "patchers/Olive-Big_Ships/Early.dll").is_file()
    (pthAll / "config/ships.cfg").write_text("mine")
    (pthAll / "plugins/Alone.dll").write_text("made by me")
    assert [(objMod.strName, objMod.strVersion) for objMod in objMods.here()] == [
        ("Alone", ""),
        ("Ben-Library", "1.0.0"),
        ("Olive-Big_Ships", "2.0.0"),
    ]
    # Off means every program of it, in both places. An update leaves it off, and the settings as they are.
    objMods.turn(objMods.here()[2], False)
    assert not list(pthAll.rglob("Early.dll")) and not list(pthAll.rglob("Ships.dll"))
    web.package("Olive-Big_Ships", "2.1.0", dicShips)
    assert objMods.update(Task("Update")) == ["Olive-Big_Ships"]
    assert (objMods.here()[2].strVersion, objMods.here()[2].blnOn) == ("2.1.0", False)
    assert (pthAll / "config/ships.cfg").read_text() == "mine"
    assert (tmp_path / "own/mods/Olive-Big_Ships/manifest.json").is_file()
    objMods.delete(objMods.here()[2])
    assert [objMod.strName for objMod in objMods.here()] == ["Alone", "Ben-Library"]
    assert not (pthAll / "patchers/Olive-Big_Ships").exists()


def test_only_their_own_address_is_used(web: Web, tmp_path: Path) -> None:
    """Whatever the answer says. A name with other signs is not even asked for."""
    objMods = _with_bepinex(tmp_path)
    web.package("Ben-Library", "1.0.0", {"Library.dll": "code"})
    web.dicPackages["Ben-Library"]["download_url"] = "https://example.com/evil.zip"
    for strWrong in ("Ben-Library", "../../evil", "nobody"):
        with pytest.raises(DownloadError):
            objMods.get(strWrong, Task("Get"))
    assert objMods.here() == [] and not (tmp_path / "server" / ".outpost-mod").exists()


def test_the_search_asks_for_the_servers_part(web: Web, tmp_path: Path) -> None:
    """Loaders are left out of the list."""
    objMods = _with_bepinex(tmp_path)
    intAll, lstFound = objMods.find("ships", 1)
    assert (intAll, [objFound.strId for objFound in lstFound]) == (41, ["Olive-Big_Ships"])
    assert "page=2" in web.lstAsked[-1] and "included_categories=29" in web.lstAsked[-1]


def test_plugins_for_rust(web: Web, tmp_path: Path) -> None:
    """A file with another checksum does not come, and only what came from there is updated."""
    objMods = _server("rust", tmp_path)
    (tmp_path / "server/oxide").mkdir()
    web.plugin("rust-kits", "Kits", "one")
    assert objMods.find("kits")[1][0].strName == "Rust Kits"
    assert objMods.get("rust-kits", Task("Get")) == ["Kits.cs"]
    (tmp_path / "server/oxide/plugins/Mine.cs").write_text("mine")
    assert objMods.update(Task("Update")) == []
    objMods.turn(objMods.here()[0], False)
    web.plugin("rust-kits", "Kits", "two")
    assert objMods.update(Task("Update")) == ["Kits.cs.disabled"]
    assert objMods.here()[0].pthFile.read_text() == "two"
    web.dicPlugins["rust-kits"]["latest_release_version_checksum"] = "0" * 40
    with pytest.raises(DownloadError, match="checksum"):
        objMods.get("rust-kits", Task("Get"))
    assert sorted(pthOne.name for pthOne in (tmp_path / "server/oxide/plugins").iterdir()) == ["Kits.cs.disabled", "Mine.cs"]


def test_oxide_comes_back_after_an_update_of_the_game(web: Web, tmp_path: Path) -> None:
    """It lies in files of the game, which the update puts back."""
    strFile = "Oxide.Rust.zip" if WINDOWS else "Oxide.Rust-linux.zip"
    for strVersion in ("2.0.1", "2.0.2"):
        strFrom = f"https://github.com/OxideMod/Oxide.Rust/releases/download/{strVersion}/{strFile}"
        web.dicFiles[strFrom] = _zip({loaders._CHANGED: f"oxide {strVersion}"})
    objMods, pthGame = _server("rust", tmp_path), tmp_path / "server" / loaders._CHANGED
    assert objMods.offered == ("Carbon", "Oxide")
    objMods.get_loader("Oxide", Task("Get"))
    assert pthGame.read_text() == "oxide 2.0.1" and objMods.loader is None and not objMods.missing
    loaders.again(objMods.pthRoot, objMods.pthOwn, Task("Update"))
    pthGame.write_text("the game alone")
    loaders.again(objMods.pthRoot, objMods.pthOwn, Task("Update"))
    assert pthGame.read_text() == "oxide 2.0.1"
    web.strOxide = "2.0.2"
    assert objMods.update(Task("Update")) == ["Oxide"] and pthGame.read_text() == "oxide 2.0.2"


def test_the_page_gets_the_loader_first(window: Any, web: Web, tmp_path: Path) -> None:
    """A button for it, and after it the switch and the search."""
    from PySide6.QtWidgets import QPushButton

    from xkpal.ui.gamewindow import GameWindow, tabs

    objGames = window.objEngine.settings.objGames
    objGames.lstServers = [GameServerSettings("abc", "valheim", "Vikings", str(tmp_path / "vikings"))]
    (tmp_path / "vikings").mkdir()
    window.objEngine.settings.dicFeatures["games"] = True
    window.objEngine.save_settings()
    spin(lambda: window.objEngine.objFeatures.get("games"))
    objServer = window.objEngine.objFeatures.get("games").dicServers["abc"]
    frmGame = GameWindow(window, objServer, tabs(objServer).index("Mods"))
    next(btnOne for btnOne in frmGame.pnlMods.findChildren(QPushButton) if btnOne.text() == "Get BepInEx").click()
    until(lambda: objServer.objTask is None)
    spin(lambda: "No mods yet." in words(frmGame.pnlMods))
    assert "5.4.1" in words(frmGame.pnlMods) and "Find mods" in words(frmGame.pnlMods)
    frmGame.close()
