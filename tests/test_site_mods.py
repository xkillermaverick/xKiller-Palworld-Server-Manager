"""Finding mods and installing loaders on the control panel."""

from __future__ import annotations

import io
import zipfile
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from conftest import Bench, until
from test_site_server import Open
from xkpal.core import addons
from xkpal.core.download import DownloadError
from xkpal.core.modstore.goods import Details, Found, ModFile, Wish
from xkpal.core.parts.modstore import ModStore
from xkpal.core.site.answers import modfind

SCRIPT = "Better Bases/Scripts/main.lua"
ONE = "source=thunderstore&id=a-Better"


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
    """Only files that fit in a server. The loaders a mod needs go in with it."""
    objBrowser = opened.browser("owner")
    dicFirst = objBrowser.ask("GET", "/api/mods/find")[1]
    assert {"id": "thunderstore", "name": "Thunderstore"} in dicFirst["sources"] and dicFirst["mods"] == []
    [dicMod] = objBrowser.ask("GET", "/api/mods/find?source=thunderstore&words=bases")[1]["mods"]
    assert (dicMod["name"], dicMod["downloads"], dicMod["here"]) == ("Better Bases", 900, False)
    dicPage = objBrowser.ask("GET", f"/api/mods/page?{ONE}")[1]
    assert [bool(dicFile["no"]) for dicFile in dicPage["files"]] == [False, True, False]
    assert [dicFile["direct"] for dicFile in dicPage["files"]] == [True, True, False]
    assert [dicAddon["id"] for dicAddon in dicPage["missing"]] == ["ue4ss"]
    assert (dicPage["best"], dicPage["here"], dicPage["byhand"]) == ("1", None, [])
    lstTaken = []
    objTask = opened.objEngine.back_up()
    monkeypatch.setattr(
        ModStore,
        "fetch",
        lambda _objSelf, _objFound, objFile, lstNeeds: (
            lstTaken.append((objFile.strId, [objAddon.strId for objAddon in lstNeeds])) or objTask
        ),
    )
    dicWish = {"source": "thunderstore", "id": "a-Better", "file": "1"}
    # The stand-in is a Linux server, where the loader for script mods does not work.
    assert "Windows version" in objBrowser.ask("POST", "/api/mods/get", dicWish)[1]["problem"]
    monkeypatch.setattr(modfind, "_windows", lambda _objHost: True)
    for strFile, intSaid in (("2", 400), ("3", 400), ("9", 400), ("1", 200)):
        assert objBrowser.ask("POST", "/api/mods/get", dicWish | {"file": strFile})[0] == intSaid
    assert lstTaken == [("1", ["ue4ss"])]
    assert opened.browser("moderator").ask("GET", "/api/mods/find")[0] == 403


def test_a_file_from_the_browser_becomes_the_mod(opened: Open, bench: Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nexus Mods gives files only to people there. The rest happens by itself: in the server, on the list, out again."""
    objBrowser, objEngine = opened.browser("owner"), opened.objEngine
    lstFiles = [ModFile("7", "Map", "2.0", strPage="https://example.com/7", tupInside=("Map_P.pak",))]
    monkeypatch.setattr(ModStore, "details", lambda _objSelf, objOne: Details(objOne, "About it", lstFiles))
    objBrowser.ask("GET", "/api/mods/find?source=thunderstore&words=bases")
    dicPage = objBrowser.ask("GET", f"/api/mods/page?{ONE}")[1]
    lstSteps = [dicStep["words"] for dicStep in dicPage["byhand"]]
    assert lstSteps[0] == "Stop the server." and lstSteps[-1] == "Start the server."
    assert dicPage["byhand"][2]["path"] == "Pal/Content/Paks/~mods"
    filZip = io.BytesIO()
    with zipfile.ZipFile(filZip, "w") as filMod:
        filMod.writestr("Map_P.pak", b"pak")
    strSend = f"/api/mods/upload?name=Map.zip&{ONE}"
    assert objBrowser.ask("PUT", strSend, filZip.getvalue())[0] == 200
    until(lambda: not objBrowser.ask("GET", f"/api/mods/progress?{ONE}")[1]["busy"])
    assert objBrowser.ask("GET", f"/api/mods/progress?{ONE}")[1]["problem"] == ""
    dicHere = objBrowser.ask("GET", f"/api/mods/page?{ONE}")[1]["here"]
    assert (dicHere["version"], dicHere["on"], dicHere["loads"]) == ("2.0", True, False)
    [dicRow] = [dicOne for dicOne in objBrowser.ask("GET", "/api/mods")[1]["mods"] if dicOne["at"]]
    assert dicRow["at"] == ["thunderstore", "a-Better"]
    assert list(opened.host.pthArriving.glob("*")) == []

    bench.up()
    assert objBrowser.ask("POST", "/api/mods/remove", {"id": dicHere["id"]})[0] == 200
    until(lambda: not objBrowser.ask("GET", f"/api/mods/progress?{ONE}")[1]["busy"])
    bench.ready()
    assert objBrowser.ask("GET", f"/api/mods/page?{ONE}")[1]["here"] is None
    assert objBrowser.ask("PUT", strSend, b"no zip")[0] == 200
    until(lambda: not objBrowser.ask("GET", f"/api/mods/progress?{ONE}")[1]["busy"])
    assert objBrowser.ask("GET", f"/api/mods/progress?{ONE}")[1]["problem"]
    until(lambda: not objEngine.busy)


def test_the_app_waits_for_a_download_on_this_computer(opened: Open, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only when the browser runs here. A picture comes through the app, and only a real one."""
    objBrowser = opened.browser("owner")
    monkeypatch.setattr(modfind, "_windows", lambda _objHost: True)
    objBrowser.ask("GET", "/api/mods/find?source=thunderstore&words=bases")
    dicWish = {"source": "thunderstore", "id": "a-Better", "file": ""}
    assert objBrowser.ask("POST", "/api/mods/wait", dicWish)[1] == {"waits": True}
    dicNow = objBrowser.ask("GET", f"/api/mods/progress?{ONE}")[1]
    assert (dicNow["busy"], dicNow["waits"]) == (True, True) and "downloads folder" in dicNow["words"]
    monkeypatch.setattr(modfind, "_nearby", lambda _objCaller: False)
    assert objBrowser.ask("POST", "/api/mods/wait", dicWish)[0] == 400

    lstAnswers = [b"<svg onload=alert(1)>", b"\x89PNG and more"]
    monkeypatch.setattr(modfind, "fetch_bytes", lambda _strAddress, **_varMore: lstAnswers.pop(0))
    objFound = opened.host.dicFoundMods["thunderstore", "a-Better"]
    for strName, strBegin in (("a", ""), ("b", "data:image/png;base64,")):
        opened.host.dicFoundMods["thunderstore", strName] = replace(objFound, strPicture=f"https://example.com/{strName}")
        strPicture = objBrowser.ask("GET", f"/api/mods/picture?source=thunderstore&id={strName}")[1]["picture"]
        assert strPicture.startswith(strBegin) and bool(strPicture) == bool(strBegin)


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
