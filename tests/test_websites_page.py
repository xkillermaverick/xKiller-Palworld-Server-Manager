"""The page for the user's own websites: adding, changing, turning off and removing them."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QPushButton

from conftest import spin, until
from xkpal.core.hosting import backends
from xkpal.core.hosting.tunnel import NameTaken
from xkpal.core.settings import WebsiteSettings
from xkpal.core.websites import wordpress
from xkpal.ui import websitecheck, websitecopies, websiteform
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


def test_an_empty_folder_can_get_wordpress(sites, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The switch chooses everything it needs. Until somebody has set it up, only this computer can open it."""
    monkeypatch.setattr(sites.objWork, "needed", lambda _objSite: [])
    lstMade: list[str] = []
    monkeypatch.setattr(
        wordpress, "set_up", lambda objSite, _strPassword, _strLanguage, _objTask: lstMade.append(objSite.strId)
    )
    (tmp_path / "press").mkdir()
    frmAsk = websiteform.WebsiteForm(sites.frmWindow, sites.objWork, WebsiteSettings("a", ""), blnNew=True)
    frmAsk._folder(str(_folder(tmp_path)))
    assert frmAsk.wgtPressLine.isHidden()
    frmAsk._folder(str(tmp_path / "press"))
    assert not frmAsk.wgtPressLine.isHidden()
    frmAsk.chkPress.setChecked(True)
    objDraft = frmAsk.objDraft
    assert (objDraft.blnSetup, objDraft.strDatabase, objDraft.blnFirstPage) == (True, "clan", True)
    assert objDraft.strPhp in {objOne.strId for objOne in backends.ALL_PHPS}
    frmAsk.chkData.setChecked(False)
    assert sites.objWork.why_not(objDraft) == "WordPress needs PHP and a database."
    frmAsk.chkPress.setChecked(False)
    assert (objDraft.blnSetup, objDraft.strPhp) == (False, "")
    frmAsk.chkPress.setChecked(True)
    frmAsk.txtAddress.setText("www.example.com")
    assert (objDraft.blnEditsCode, objDraft.blnOldApps, objDraft.strKeepNew) == (False, False, "all")
    for txtOne, strBad, strGood, strPart in (
        (frmAsk.txtUser, "jö", "boss", "user name"),
        (frmAsk.txtEmail, "boss", "boss@example.com", "email"),
        (frmAsk.txtPassword, "short", "Long-Password-7731", "12 characters"),
    ):
        assert not txtOne.parentWidget().isHidden()
        txtOne.setText(strBad)
        frmAsk.accept()
        assert strPart in frmAsk.lblProblem.text() and not frmAsk.result()
        txtOne.setText(strGood)
    frmAsk.accept()
    assert frmAsk.result()
    assert (frmAsk.objOwner.strTitle, frmAsk.objOwner.strUser) == ("clan", "boss")

    sites._save(sites.objWork, objDraft)
    spin(lambda: sites.objOptions.lstSites and sites._objTask is None)
    assert lstMade == ["a"]
    sites.objOptions.strWay = "direct"
    assert sites.objWork.names() == {}
    sites.objWork.objHouse.dicStates = {"a": ""}
    sites.refresh()
    assert "only this computer" in sites._about(sites.objWork, objDraft)[0]
    monkeypatch.setattr(type(sites.objWork.objHouse.objDatabase), "running", property(lambda _objSelf: True))
    monkeypatch.setattr(wordpress, "has_owner", lambda _objDatabase, _objSite: False)
    sites.objWork._open_finished()
    assert objDraft.blnSetup
    monkeypatch.setattr(wordpress, "has_owner", lambda _objDatabase, _objSite: True)
    sites.objWork._open_finished()
    assert sites.objWork.names() == {"www.example.com": objDraft.intPort}
    sites.refresh()
    assert "only this computer" not in sites._about(sites.objWork, objDraft)[0]


def test_backups_of_a_website(sites, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """One is made, the website changes, and it comes back. What was there is backed up before that."""
    pthFolder = _folder(tmp_path)
    objSite = WebsiteSettings("a", "A", str(pthFolder), strPhp="php-8.4")
    sites.objOptions.lstSites = [objSite]
    lstSaid: list[str] = []
    monkeypatch.setattr(sites.frmWindow, "say", lambda strText, _strRole: lstSaid.append(strText))
    monkeypatch.setattr(Ask, "sure", lambda *_tupMore, **_dicMore: True)

    def sheet() -> websitecopies.WebsiteCopies:
        """The list as it is now."""
        return websitecopies.WebsiteCopies(sites.frmWindow, sites.objWork, objSite, sites._start_job)

    frmList = sheet()
    assert not _buttons(frmList, "Restore")
    _buttons(frmList, "Back up now")[0].click()
    spin(lambda: lstSaid and sites._objTask is None)
    (pthFolder / "index.php").write_text("<?php echo 2;", "utf-8")
    frmList = sheet()
    assert len(_buttons(frmList, "Restore")) == 1
    _buttons(frmList, "Restore")[0].click()
    spin(lambda: sites._objTask is None and (pthFolder / "index.php").read_text("utf-8") == "<?php echo 1;")
    assert lstSaid[0] == "Backup finished"
    frmList = sheet()
    assert len(_buttons(frmList, "Restore")) == 2
    _buttons(frmList, "Delete")[0].click()
    assert len(_buttons(frmList.pnlList, "Restore")) == 1
    frmList.close()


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
    assert len(_buttons(frmFiles, "Make")) == 9
    monkeypatch.setattr(Ask, "exec", lambda _frmAsk: 1)
    _buttons(frmFiles, "Make")[0].click()
    assert "Content-Signal" in (pthFolder / "robots.txt").read_text("utf-8")
    assert len(_buttons(frmFiles, "Edit")) == 1
    lstSaid = ["nobody", "security@example.com"]
    monkeypatch.setattr(Ask, "words", lambda *_tupMore, **_dicMore: lstSaid.pop(0))
    frmFiles._make(websitecheck.rootfiles.ALL[3])
    assert "security@example.com" in (pthFolder / ".well-known" / "security.txt").read_text("utf-8")

    # A wide picture keeps its middle. One that is none is told.
    objIcon = next(objOne for objOne in websitecheck.rootfiles.ALL if objOne.strAsks == "picture")
    objWide = QImage(300, 100, QImage.Format.Format_RGB32)
    objWide.fill(Qt.GlobalColor.red)
    objWide.save(str(tmp_path / "wide.png"))
    (tmp_path / "bad.png").write_text("no picture", "utf-8")
    lstPicked = [str(tmp_path / "bad.png"), str(tmp_path / "wide.png")]
    monkeypatch.setattr(websitecheck.QFileDialog, "getOpenFileName", lambda *_tupMore: (lstPicked.pop(0), ""))
    frmFiles._make(objIcon)
    assert not frmFiles.lblProblem.isHidden() and not (pthFolder / "favicon.ico").exists()
    frmFiles._make(objIcon)
    assert QImage(str(pthFolder / "favicon.ico")).size().toTuple() == (48, 48)
    assert QImage(str(pthFolder / "icon-512.png")).size().toTuple() == (512, 512)
    frmFiles._make(next(objOne for objOne in websitecheck.rootfiles.ALL if objOne.strAsks == "line"))
    assert "icon-512.png" in (pthFolder / "site.webmanifest").read_text("utf-8")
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
