"""The page with mods: what is installed, looking for more, and the tools of other people."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from conftest import Bench, spin, until, words
from shelf import Shelf, loaders, zipped
from xkpal.core.download import DownloadError
from xkpal.core.engine import modjobs
from xkpal.core.modstore.goods import Found, ModFile, Wish
from xkpal.core.modstore.keeper import Origin

pytest.importorskip("PySide6")


@pytest.fixture
def shelf(bench: Bench, window: Any, monkeypatch: pytest.MonkeyPatch) -> Shelf:
    """The page over a made-up website, which gives its file to everybody."""
    objShelf = Shelf()

    def give(_strUrl: str, pthTarget: Path, *_varAll: object, **_varMore: object) -> Path:
        """Hands over the file without a network."""
        return zipped(pthTarget, {"Speed/Scripts/main.lua": objShelf.strVersion})

    monkeypatch.setattr(modjobs, "download", give)
    bench.enable("mods", "mod_store")
    until(lambda: bench.objEngine.objFeatures.get("mod_store"))
    bench.objEngine.objFeatures.get("mod_store").tupSources = (objShelf,)
    window.open("mods")
    return objShelf


def test_the_websites_are_chosen_first(shelf: Shelf, bench: Bench, window: Any) -> None:
    """Nothing is asked before a website is on. The choices stay until they are done."""
    frmPage = window.page
    frmPage.wgtTabs.pick(1)
    wgtFind = frmPage.wgtFind
    frmPage.refresh()
    assert wgtFind.pnlSetup.isVisible()
    assert not wgtFind.wgtResults.isVisible()
    bench.objEngine.settings.objModStore.blnThunder = True
    frmPage.refresh()
    assert wgtFind.pnlSetup.isVisible()
    spin(lambda: wgtFind.wgtGrid.lstCards)
    assert wgtFind.wgtWhich is None  # One website needs no choice between websites.
    assert wgtFind.btnSites.text() == "Done"
    wgtFind.btnSites.click()
    assert not wgtFind.pnlSetup.isVisible()
    assert "1 mod" in words(wgtFind)


def test_a_mod_is_found_added_and_updated(
    shelf: Shelf, bench: Bench, window: Any, answers: list[Callable[[Any], bool]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The way a person goes: a card, its page, one button, and later the newer version and back again."""
    from xkpal.ui import findmods

    objEngine = bench.objEngine
    objEngine.settings.objModStore.blnThunder = True
    frmPage = window.page
    frmPage.show_detail("Find mods")
    wgtFind = frmPage.wgtFind
    frmPage.refresh()
    spin(lambda: wgtFind.wgtGrid.lstCards)
    wgtFind.txtSearch.setText("speed")
    spin(lambda: wgtFind.wgtGrid.lstCards and wgtFind.wgtGrid.lstCards[0].objFound.strSummary == "speed")
    (wgtCard,) = wgtFind.wgtGrid.lstCards
    wgtCard.click()
    wgtMod = wgtFind.wgtMod
    spin(lambda: wgtMod.objDetails is not None)
    assert not wgtFind.wgtResults.isVisible()

    # It needs a loader, and one button brings both.
    lstInstalled: list[str] = []

    def install(objAddon: Any, *_varAll: object) -> str:
        """Brings a loader without the internet."""
        lstInstalled.append(objAddon.strId)
        loaders(objEngine.objLayout)
        return "3"

    monkeypatch.setattr(objEngine.objAddons, "install", install)
    monkeypatch.setattr(objEngine.objAddons, "version", lambda *_varAll: "3")
    assert "It needs UE4SS, which only works with the Windows version" in words(wgtMod)
    assert [btnGet.isEnabled() for btnGet in wgtMod._lstGet] == [False]
    assert not wgtMod.btnGet.isVisible()  # The stand-in is a Linux server, where script mods do not work.
    monkeypatch.setattr(findmods.ModView, "_windows", True)
    wgtMod.refresh()
    assert "UE4SS comes along" in words(wgtMod)
    assert wgtMod.btnGet.text() == "Install"
    wgtMod.btnGet.click()
    spin(lambda: lstInstalled == ["ue4ss"])
    spin(lambda: objEngine.objMods.kept(objEngine.objLayout) and not objEngine.busy)
    wgtMod.ask()
    spin(lambda: wgtMod.objKept is not None)
    assert "Version 1.0 is on your server" in words(wgtMod)
    assert not wgtMod.btnGet.isVisible()
    wgtMod.btnBack.click()
    assert wgtFind.wgtResults.isVisible()
    assert wgtFind.wgtGrid.lstCards[0].blnHave

    shelf.strVersion = "2.0"
    objEngine.objFeatures.get("mod_store").check()
    frmPage.wgtTabs.pick(0)
    spin(lambda: len(frmPage.tblList.objModel.lstItems) == 3)
    objSpeed = next(objShown for objShown in frmPage.tblList.objModel.lstItems if objShown.strName == "Speed")
    assert objSpeed.strKind == "UE4SS mod"
    assert frmPage._version(objSpeed) == "1.0, 2.0 is out"
    choose(frmPage, "Speed")
    assert frmPage.btnUpdate.isVisible()
    assert not frmPage.btnBefore.isVisible()
    frmPage.btnUpdate.click()
    spin(lambda: objEngine.objMods.kept(objEngine.objLayout)[0].strVersion == "2.0" and not objEngine.busy)
    frmPage.again()
    spin(lambda: frmPage.btnBefore.isVisible())
    assert not frmPage.btnUpdate.isVisible()
    assert frmPage.btnBefore.text() == "Go back to 1.0"
    # The button waits until the update is over, and the page hears of that with the next look.
    window.objLatest = objEngine.objSnapshot
    frmPage.refresh()
    spin(lambda: frmPage.btnBefore.isEnabled())
    answers.append(lambda _objDialog: True)
    frmPage.btnBefore.click()
    spin(lambda: objEngine.objMods.kept(objEngine.objLayout)[0].strVersion == "1.0" and not objEngine.busy)


def choose(frmPage: Any, strName: str) -> None:
    """Picks a row of the list by its name."""
    lstNames = [objShown.strName for objShown in frmPage.tblList.objModel.lstItems]
    objIndex = frmPage.tblList.objSorted.mapFromSource(frmPage.tblList.objModel.index(lstNames.index(strName), 0))
    frmPage.tblList.tblView.selectRow(objIndex.row())


def test_a_mod_is_turned_off_and_removed(
    shelf: Shelf, bench: Bench, window: Any, answers: list[Callable[[Any], bool]], tmp_path: Path
) -> None:
    """One row for a package with two mods in it, and a loader has no such buttons."""
    objEngine = bench.objEngine
    loaders(objEngine.objLayout)
    objEngine.add_mod(zipped(tmp_path / "Both.zip", {"One/Scripts/main.lua": "x", "Two_P.pak": "x"}))
    frmPage = window.page
    frmPage.again()
    spin(lambda: len(frmPage.tblList.objModel.lstItems) == 3)
    choose(frmPage, "UE4SS")
    assert not frmPage.btnFlip.isVisible()
    assert not frmPage.btnRemove.isVisible()
    choose(frmPage, "Both")
    assert "UE4SS mod" in frmPage.tblList.current.strKind
    frmPage.btnFlip.click()
    spin(lambda: frmPage.tblList.current is not None and not frmPage.tblList.current.on)
    assert frmPage.btnFlip.text() == "Turn on"
    answers.append(lambda _objDialog: True)
    frmPage.btnRemove.click()
    spin(lambda: len(frmPage.tblList.objModel.lstItems) == 2)


def test_a_website_that_does_not_answer(shelf: Shelf, bench: Bench, window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """The reason is shown where the results would be, and trying again works."""

    def fail(_objWish: Wish) -> Any:
        """No answer."""
        raise DownloadError("The website is having a break.")

    monkeypatch.setattr(shelf, "find", fail, raising=False)
    bench.objEngine.settings.objModStore.blnThunder = True
    frmPage = window.page
    frmPage.wgtTabs.pick(1)
    frmPage.refresh()
    wgtFind = frmPage.wgtFind
    spin(lambda: wgtFind.btnMore.text() == "Try again")
    assert "having a break" in words(wgtFind)
    monkeypatch.undo()
    wgtFind.btnMore.click()
    spin(lambda: wgtFind.wgtGrid.lstCards)
    assert not wgtFind.wgtNone.isVisible()


def test_the_browser_brings_the_file(shelf: Shelf, bench: Bench, window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Where an account is needed, the page opens, and the app says what it waits for until somebody stops it."""
    from xkpal.ui import findmods

    lstOpened: list[str] = []
    monkeypatch.setattr(findmods, "go", lstOpened.append)
    objPart = bench.objEngine.objFeatures.get("mod_store")
    objFile = ModFile("5", "Speed", "1.0", strPage="https://shelf.invalid/speed")
    assert findmods.get_file(window, objPart, Found("thunderstore", "me-speed", "Speed"), objFile, None)
    assert lstOpened == ["https://shelf.invalid/speed"]
    frmPage = window.page
    spin(lambda: frmPage.wgtArriving.isVisible())
    assert "sign in" in words(frmPage.wgtArriving)
    objPart.stop_waiting()
    spin(lambda: not frmPage.wgtArriving.isVisible())


def test_the_update_page_knows_the_mods(shelf: Shelf, bench: Bench, window: Any, tmp_path: Path) -> None:
    """A row for all mods from websites, which names what is new."""
    objEngine = bench.objEngine
    objEngine.settings.objModStore.blnThunder = True
    loaders(objEngine.objLayout)
    objPart = objEngine.objFeatures.get("mod_store")
    objFrom = Origin(strName="Speed", strSource=shelf.strId, strMod="me-speed", strFile="speed-1.0", strVersion="1.0")
    objTask = objPart.take_in(zipped(tmp_path / "a.zip", {"Speed/Scripts/main.lua": "x"}), objFrom)
    assert objTask.objFinished.wait(20)
    window.open("updates")
    window.page.refresh()
    assert "1 mod from a website. Not checked yet." in words(window.page.wgtMods)
    shelf.strVersion = "2.0"
    objPart.check()
    window.page.refresh()
    assert "New: Speed 2.0." in words(window.page.wgtMods)
    window.page.wgtMods.btnAct.click()
    assert window.page.wgtTabs.current == 0


def test_sets_of_mods(bench: Bench, window: Any, answers: list[Callable[[Any], bool]]) -> None:
    """What is on now gets a name. Going back to it turns on what is in it and everything else off."""
    objEngine = bench.objEngine
    bench.enable("mods")
    pthPaks = objEngine.objLayout.pthRoot / "Pal/Content/Paks/~mods"
    pthPaks.mkdir(parents=True)
    for strName in ("Fast", "Big", "Loud"):
        (pthPaks / f"{strName}.pak").write_bytes(b"x")

    def on() -> set[str]:
        """The names of the mods that are on."""
        return {
            objShown.strName.removesuffix(".pak")
            for objShown in objEngine.shown_mods()
            if objShown.can_switch and objShown.on
        }

    assert {"Fast", "Big", "Loud"} <= on()
    window.open("mods")
    frmPage = window.page
    objEngine.switch_mod(next(objOne for objOne in objEngine.shown_mods() if "Loud" in objOne.strName), False)
    objEngine.keep_set("Evening")
    for objShown in objEngine.shown_mods():
        if objShown.can_switch:
            objEngine.switch_mod(objShown, "Loud" in objShown.strName)
    assert "Loud" in on() and "Fast" not in on()
    frmPage._show_sets("Evening")
    frmPage.btnUseSet.click()
    spin(lambda: on() >= {"Fast", "Big"} and "Loud" not in on())
    (pthPaks / "Big.pak").unlink()
    assert objEngine.use_set("Evening") == "0 mods switched. Not installed any more: 1."
    frmPage.btnDropSet.click()
    assert not objEngine.settings.objModStore.dicSets and not frmPage.btnUseSet.isVisible()
