"""The page for the user's own websites: adding, changing, turning off and removing them."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from PySide6.QtWidgets import QPushButton

from conftest import spin, until
from xkpal.core.hosting import backends
from xkpal.core.hosting.tunnel import NameTaken
from xkpal.core.settings import WebsiteSettings
from xkpal.ui import websitecheck, websiteform
from xkpal.ui import websites as page
from xkpal.ui.programs import Pick
from xkpal.ui.widgets import Ask


@pytest.fixture
def sites(bench, window, monkeypatch: pytest.MonkeyPatch):
    """The tab, with a part that never starts a real program."""
    monkeypatch.setattr("xkpal.core.parts.websites.Websites._bring", lambda _objSelf: None)
    monkeypatch.setattr("xkpal.core.parts.websites.Websites._lead", lambda _objSelf: None)
    bench.enable("websites")
    until(lambda: bench.objEngine.objFeatures.get("websites"))
    window.open("remote")
    window.page.wgtTabs.pick(1)
    wgtSites = window.page.pnlOthers
    wgtSites.refresh()
    return wgtSites


def _buttons(wgtPlace, strText: str) -> list[QPushButton]:
    """The buttons with a word on them."""
    return [btnOne for btnOne in wgtPlace.findChildren(QPushButton) if btnOne.text() == strText]


def _folder(pthParent: Path, strName: str = "clan") -> Path:
    """A folder with PHP pages."""
    pthFolder = pthParent / strName
    pthFolder.mkdir()
    (pthFolder / "index.php").write_text("<?php echo 1;", "utf-8")
    return pthFolder


def test_a_website_is_added(sites, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Choosing the folder fills in the rest."""
    monkeypatch.setattr(sites.objWork, "needed", lambda _objSite: [])

    def answer(frmAsk: websiteform.WebsiteForm) -> int:
        """What somebody would do."""
        frmAsk.accept()
        assert frmAsk.lblProblem.text() == "Type in a name."
        frmAsk._folder(str(_folder(tmp_path)))
        assert (frmAsk.objDraft.strName, frmAsk.objDraft.strPhp) == ("clan", "php-8.4")
        assert not frmAsk.blnDatabase
        frmAsk.chkData.setChecked(True)
        assert frmAsk.objDraft.strDatabase == "clan"
        frmAsk.accept()
        return frmAsk.result()

    monkeypatch.setattr(websiteform.WebsiteForm, "exec", answer)
    _buttons(sites, "Add website")[0].click()
    spin(lambda: sites.objOptions.lstSites and sites._objTask is None)
    objSite = sites.objOptions.lstSites[0]
    assert (objSite.strName, objSite.strPhp, objSite.strDatabase, objSite.blnOn) == ("clan", "php-8.4", "clan", True)
    assert _buttons(sites, "More")


def test_an_old_php_is_asked_about(sites, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Only a second yes takes it, and only the first time."""
    monkeypatch.setitem(backends.PHP_UNTIL, "8.4", date(2020, 1, 1))
    objSite = WebsiteSettings("one", "Clan", str(_folder(tmp_path)), strPhp="", intPort=8655)
    lstAsked: list[str] = []
    lstAnswers = [False, True]

    def sure(_wgtParent, strTitle: str, *_tupMore, **_dicMore) -> bool:
        """No, and then yes."""
        lstAsked.append(strTitle)
        return lstAnswers.pop(0)

    monkeypatch.setattr(Ask, "sure", sure)
    frmAsk = websiteform.WebsiteForm(sites.frmWindow, sites.objWork, objSite, blnNew=False)
    frmAsk.cboPhp.setCurrentIndex(frmAsk.cboPhp.findData("php-8.4"))
    assert "too old" in frmAsk.cboPhp.currentText()
    frmAsk.accept()
    assert not frmAsk.result()
    frmAsk.accept()
    assert frmAsk.result()
    assert lstAsked == ["Use an old PHP?"] * 2
    frmSame = websiteform.WebsiteForm(sites.frmWindow, sites.objWork, frmAsk.objDraft, blnNew=False)
    frmSame.accept()
    assert frmSame.result()


def test_the_list_says_how_each_one_is_doing(sites, tmp_path: Path) -> None:
    """It is only drawn again when something is different."""
    objGood = WebsiteSettings("a", "Good", str(tmp_path), intPort=8651)
    objBad = WebsiteSettings("b", "Bad", str(tmp_path), intPort=8652)
    objOff = WebsiteSettings("c", "Off", str(tmp_path), blnOn=False, intPort=8653)
    sites.objOptions.lstSites = [objGood, objBad, objOff]
    sites.objWork.objHouse.dicStates = {"a": "", "b": "Port 8652 is used by another program."}
    sites.refresh()
    assert sites._about(sites.objWork, objGood) == ("Running · localhost:8651", "soft")
    assert sites._about(sites.objWork, objBad) == ("Port 8652 is used by another program.", "warn")
    assert sites._about(sites.objWork, objOff) == ("Off", "soft")
    assert len(_buttons(sites, "Open")) == 1
    btnBefore = _buttons(sites, "Open")[0]
    sites.refresh()
    assert _buttons(sites, "Open")[0] is btnBefore
    sites._turn(objGood, blnOn=False)
    sites.refresh()
    assert not objGood.blnOn


def test_a_name_that_leads_elsewhere_is_asked_about(sites, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing is taken from another website without a yes."""
    lstCalls: list[bool] = []

    def save(_objSite, _objTask, *, blnReplace: bool = False) -> None:
        """The name is taken the first time."""
        lstCalls.append(blnReplace)
        if not blnReplace:
            raise NameTaken("www.example.com leads somewhere else.")

    monkeypatch.setattr(sites.objWork, "save", save)
    monkeypatch.setattr(sites.objWork, "needed", lambda _objSite: [])
    monkeypatch.setattr(Ask, "sure", lambda *_tupMore, **_dicMore: True)
    sites._save(sites.objWork, WebsiteSettings("a", "A", str(tmp_path), strAddress="www.example.com"))
    spin(lambda: len(lstCalls) == 2 and sites._objTask is None)
    assert lstCalls == [False, True]


def test_removing_keeps_the_database_unless_told(sites, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The switch in the question decides."""
    objSite = WebsiteSettings("a", "A", str(tmp_path), strPhp="php-8.4", strDatabase="a")
    lstRemoved: list[bool] = []
    monkeypatch.setattr(sites.objWork, "remove", lambda _objSite, *, blnDatabase: lstRemoved.append(blnDatabase))
    monkeypatch.setattr(Ask, "exec", lambda _frmAsk: 1)
    sites._remove(sites.objWork, objSite)
    spin(lambda: lstRemoved and sites._objTask is None)
    assert lstRemoved == [False]


def test_the_way_in_and_the_web_server(sites, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without a website that has a name, nothing has to be installed for it."""
    sites.objOptions.lstSites = [WebsiteSettings("a", "A", str(tmp_path))]
    sites.refresh()
    sites.dicWays["tunnel"].chkMark.click()
    spin(lambda: sites._objTask is None and sites.objOptions.strWay == "tunnel")
    assert sites.dicWays["tunnel"].chkMark.isChecked()
    assert not sites.wgtNameLine.isHidden(), "it says that a name is missing"
    lstSet: list[tuple[str, str]] = []
    monkeypatch.setattr(sites.objWork, "set_server", lambda strId, strLine, _objTask: lstSet.append((strId, strLine)))
    monkeypatch.setattr(page, "ask_server", lambda *_tupMore: Pick("nginx", ""))
    sites.wgtServerLine.wgtControl.click()
    spin(lambda: lstSet and sites._objTask is None)
    assert lstSet == [("nginx", "")]


def test_the_checks_and_files_open(sites, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each window shows what is there, and a file can be made from it."""
    pthFolder = _folder(tmp_path)
    (pthFolder / "info.php").write_text("<?php phpinfo();", "utf-8")
    objSite = WebsiteSettings("a", "A", str(pthFolder), strPhp="php-8.4", strDatabase="a")
    frmCheck = websitecheck.SecurityCheck(sites.frmWindow, sites.objWork, objSite)
    spin(lambda: _buttons(frmCheck.pnlFound, "Show"))
    frmCheck.close()

    frmFiles = websitecheck.StandardFiles(sites.frmWindow, objSite)
    assert len(_buttons(frmFiles, "Make")) == 5
    monkeypatch.setattr(Ask, "exec", lambda _frmAsk: 1)
    _buttons(frmFiles, "Make")[0].click()
    assert "Content-Signal" in (pthFolder / "robots.txt").read_text("utf-8")
    assert len(_buttons(frmFiles, "Edit")) == 1
    lstSaid = ["nobody", "security@example.com"]
    monkeypatch.setattr(Ask, "words", lambda *_tupMore, **_dicMore: lstSaid.pop(0))
    frmFiles._make(websitecheck.rootfiles.ALL[3])
    assert "security@example.com" in (pthFolder / ".well-known" / "security.txt").read_text("utf-8")
    frmFiles.close()

    frmData = websitecheck.DatabaseAccess(sites.frmWindow, sites.objWork, objSite)
    assert len(_buttons(frmData, "Copy")) == 4
    frmData.close()


def test_searching_opens_the_right_tab(sites) -> None:
    """Each of the three ways has its own words."""
    wgtPage = sites.frmWindow.page
    for strName, intTab in (("own", 0), ("Other websites", 1), ("Offline mode", 2)):
        wgtPage.show_detail(strName)
        assert wgtPage.wgtTabs.current == intTab
