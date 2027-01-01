"""Finding mods and installing loaders on the control panel."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import Bench, until
from test_site_server import Open
from xkpal.core import addons
from xkpal.core.download import DownloadError
from xkpal.core.modstore.goods import Details, Found, ModFile, Wish
from xkpal.core.parts.modstore import ModStore

SCRIPT = "Better Bases/Scripts/main.lua"


@pytest.fixture
def opened(bench: Bench, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Open:
    """An open control panel with one website for mods, which a test answers for."""
    objFound = Found("thunderstore", "a-Better", "Better Bases", "More room", "Ana", "1.2", intDownloads=900)
    lstFiles = [
        ModFile("1", "Better", "1.2", strAddress="https://example.com/a.zip", tupInside=(SCRIPT,)),
        ModFile("2", "Notes", tupInside=("readme.txt",), strAddress="https://example.com/b.zip"),
        ModFile("3", "Other", "1.1", strPage="https://example.com/page"),
    ]
    monkeypatch.setattr(ModStore, "find", lambda _objSelf, _strSource, objWish: (1, [objFound] if objWish.strWords else []))
    monkeypatch.setattr(ModStore, "details", lambda _objSelf, objOne: Details(objOne, "About it", lstFiles))
    bench.enable("mod_store")
    until(lambda: bench.objEngine.objFeatures.get("mod_store"))
    bench.objEngine.settings.objModStore.blnThunder = True
    return Open(bench, tmp_path)


def test_a_mod_is_found_looked_at_and_taken(opened: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only files that fit in a server, and only from what was found here."""
    objBrowser = opened.browser("owner")
    dicFirst = objBrowser.ask("GET", "/api/mods/find")[1]
    assert {"id": "thunderstore", "name": "Thunderstore"} in dicFirst["sources"] and dicFirst["mods"] == []
    strOne = "source=thunderstore&id=a-Better"
    assert objBrowser.ask("GET", f"/api/mods/page?{strOne}")[0] == 400
    [dicMod] = objBrowser.ask("GET", "/api/mods/find?source=thunderstore&words=bases")[1]["mods"]
    assert (dicMod["name"], dicMod["downloads"], dicMod["here"]) == ("Better Bases", 900, False)
    dicPage = objBrowser.ask("GET", f"/api/mods/page?{strOne}")[1]
    assert [bool(dicFile["no"]) for dicFile in dicPage["files"]] == [False, True, False]
    assert [dicFile["direct"] for dicFile in dicPage["files"]] == [True, True, False]
    assert [dicAddon["id"] for dicAddon in dicPage["missing"]] == ["ue4ss"]
    lstTaken = []
    objTask = opened.objEngine.back_up()
    monkeypatch.setattr(ModStore, "fetch", lambda _objSelf, _objFound, objFile: lstTaken.append(objFile.strId) or objTask)
    for strFile, intSaid in (("2", 400), ("3", 400), ("1", 200)):
        dicWish = {"source": "thunderstore", "id": "a-Better", "file": strFile}
        assert objBrowser.ask("POST", "/api/mods/get", dicWish)[0] == intSaid
    assert lstTaken == ["1"]
    assert opened.browser("moderator").ask("GET", "/api/mods/find")[0] == 403


def test_loaders_are_installed_and_problems_are_said(opened: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only the three there are, and only where they run."""
    objBrowser, objEngine = opened.browser("owner"), opened.objEngine
    lstRows = objBrowser.ask("GET", "/api/mods/addons")[1]
    assert [dicOne["id"] for dicOne in lstRows] == ["ue4ss", "palschema", "paldefender"]
    lstAsked: list[addons.Addon] = []
    objTask = objEngine.back_up()
    monkeypatch.setattr(objEngine, "install_addon", lambda *tupAddons: lstAsked.extend(tupAddons) or objTask)
    lstFit = [dicOne["id"] for dicOne in lstRows if dicOne["fits"]]
    assert objBrowser.ask("POST", "/api/mods/addons", {"ids": lstFit})[0] == 200
    assert [objAddon.strId for objAddon in lstAsked] == lstFit
    for varIds in ([], ["save-tools"], "ue4ss", None):
        assert objBrowser.ask("POST", "/api/mods/addons", {"ids": varIds})[0] == 400

    def gone(_objSelf: ModStore, _strSource: str, _objWish: Wish) -> None:
        """A website that is away."""
        raise DownloadError("The website is away.")

    monkeypatch.setattr(ModStore, "find", gone)
    assert objBrowser.ask("GET", "/api/mods/find?source=thunderstore&words=x")[1]["problem"] == "The website is away."
    objEngine.settings.dicFeatures["mod_store"] = False
    objEngine.save_settings()
    until(lambda: objEngine.objFeatures.get("mod_store") is None)
    assert objBrowser.ask("GET", "/api/mods/find")[1]["sources"] == []


def test_the_website_leads_players_to_the_mods(opened: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only those that are on, and only to a real address. The files themselves stay with their authors."""

    def shown(strName: str, strPage: str = "", *, blnOn: bool = True) -> SimpleNamespace:
        """One mod of the server."""
        objKept = SimpleNamespace(strPage=strPage) if strPage else None
        return SimpleNamespace(strName=strName, strVersion="1", on=blnOn, can_switch=True, objKept=objKept)

    lstAll = [shown("A", "https://example.com/a"), shown("B"), shown("C", "javascript:x"), shown("D", blnOn=False)]
    monkeypatch.setattr(opened.objEngine, "shown_mods", lambda: lstAll)
    lstSaid = opened.host.objValues._mods({})
    assert [(dicOne["name"], dicOne["page"]) for dicOne in lstSaid] == [("A", "https://example.com/a"), ("B", ""), ("C", "")]
