"""The page of the app that looks after its own control panel."""

from __future__ import annotations

import ipaddress
from pathlib import Path

import pytest

from conftest import Bench, free_port, until
from xkpal.core.site.people import is_right

pytest.importorskip("PySide6")


@pytest.fixture
def page(bench: Bench, window):
    """The tab for the own site, with the site open for this computer only."""
    from PySide6.QtWidgets import QApplication

    objOptions = bench.objEngine.settings.objSite
    objOptions.intPort, objOptions.strReach, objOptions.blnSecure = free_port(), "here", False
    bench.enable("site")
    until(lambda: (objSite := bench.objEngine.objFeatures.get("site")) and objSite.objServer and objSite.objServer.open)
    window.open("remote:own")
    QApplication.processEvents()
    pnlOwn = window.page.pnlOwn
    pnlOwn.refresh()
    return pnlOwn


def spin(fncReady) -> None:
    """Waits while the window goes on working."""
    from PySide6.QtWidgets import QApplication

    def look() -> bool:
        """Lets the window work, then looks."""
        QApplication.processEvents()
        return bool(fncReady())

    until(look)


def words(wgtInside) -> str:
    """Every text that can be read in a part of the page."""
    from PySide6.QtWidgets import QAbstractButton, QLabel

    return "\n".join(wgtOne.text() for wgtOne in (*wgtInside.findChildren(QLabel), *wgtInside.findChildren(QAbstractButton)))


def test_while_it_is_off_there_is_only_its_switch(bench: Bench, window) -> None:
    """Nothing else could do anything."""
    window.open("remote")
    pnlOwn = window.page.pnlOwn
    assert not pnlOwn.wgtTabs.isVisible()
    assert not pnlOwn.wgtButtons.isVisible()


def test_the_first_account(page, monkeypatch: pytest.MonkeyPatch) -> None:
    """The owner types a password here. A weak one or two different ones are refused in the window."""
    from PySide6.QtWidgets import QLineEdit

    from xkpal.ui.widgets import Ask

    lstSaid = []

    def fill(objDialog: Ask) -> bool:
        """Types as a person would."""
        txtName, txtWord, txtAgain = objDialog.findChildren(QLineEdit)
        for strWord, strAgain in (("short", "short"), ("seven quiet lamps", "seven quiet lamp")):
            txtName.setText("Maverick")
            txtWord.setText(strWord)
            txtAgain.setText(strAgain)
            objDialog.btnGo.click()
            lstSaid.append(objDialog.lblProblem.text())
            assert not objDialog.result()
        txtAgain.setText("seven quiet lamps")
        objDialog.btnGo.click()
        return bool(objDialog.result())

    monkeypatch.setattr(Ask, "exec", fill)
    assert "Create account" in words(page.pnlAccounts)
    page.pnlAccounts._first()
    spin(lambda: "Invite" in words(page.pnlAccounts))
    assert all(lstSaid)
    objOwner = page.objHost.objPeople.everyone()[0]
    assert (objOwner.strName, objOwner.strRole) == ("Maverick", "owner")
    assert is_right(objOwner.strProof, "seven quiet lamps")


def test_an_invitation_shows_its_link_once(page, monkeypatch: pytest.MonkeyPatch) -> None:
    """The link leads to the site and works there."""
    from PySide6.QtWidgets import QLineEdit

    from xkpal.ui.widgets import Ask

    lstLinks = []

    def fill(objDialog: Ask) -> bool:
        """Enters a name, and reads the link in the second window."""
        txtField = objDialog.findChildren(QLineEdit)[0]
        if txtField.isReadOnly():
            lstLinks.append(txtField.text())
            return False
        txtField.setText("Annie")
        return True

    monkeypatch.setattr(Ask, "exec", fill)
    page.pnlAccounts._invite()
    spin(lambda: lstLinks and "Annie" in words(page.pnlAccounts))
    strAddress, strInvite = lstLinks[0].split("/control#invite=")
    assert strAddress == page.objHost.address()
    assert page.objHost.objPeople.invited(strInvite).strName == "Annie"
    assert "Invited." in words(page.pnlAccounts)


def test_changing_and_removing_somebody(page, monkeypatch: pytest.MonkeyPatch) -> None:
    """Another list, kept out, removed."""
    from xkpal.ui.widgets import Ask

    objPeople = page.objHost.objPeople
    objAnnie, _strNone = objPeople.add("Annie", "viewer", "seven quiet lamps")
    page.refresh()
    page.pnlAccounts._give(objAnnie, "moderator")
    spin(lambda: objPeople.everyone()[0].strRole == "moderator")
    page.pnlAccounts._stop(objAnnie)
    spin(lambda: "Suspended." in words(page.pnlAccounts))
    monkeypatch.setattr(Ask, "sure", lambda *_tupAll, **_dicAll: False)
    page.pnlAccounts._remove(objAnnie)
    assert objPeople.everyone()
    monkeypatch.setattr(Ask, "sure", lambda *_tupAll, **_dicAll: True)
    page.pnlAccounts._remove(objAnnie)
    spin(lambda: not objPeople.everyone())


def test_a_blocked_address_can_be_let_in(page) -> None:
    """The list says why, and the button lifts it."""
    page.objHost.objShield.block(ipaddress.ip_network("203.0.113.9/32"), "5 wrong tries to sign in", 900)
    page.refresh()
    assert "203.0.113.9" in words(page.pnlBlocked)
    page.pnlBlocked._lift("203.0.113.9/32")
    assert "Nobody." in words(page.pnlBlocked)
    assert not page.objHost.objShield.blocks()


def test_dangerous_choices_are_named(page) -> None:
    """Open for everywhere, or open without encryption, says so. The safe choice says nothing."""
    assert page.lblEverywhere.isHidden()
    assert page.lblOpen.isHidden()
    page.objOptions.strReach = "everywhere"
    page._show_warnings()
    assert str(page.objOptions.intPort) in page.lblEverywhere.text()
    assert not page.lblEverywhere.isHidden()
    assert not page.lblOpen.isHidden()


def test_only_a_safe_folder_is_taken(bench: Bench, page, tmp_path: Path) -> None:
    """The server's own folder or a whole drive is refused, and the old choice stays."""
    page._folder(str(tmp_path / "shared"))
    strKept = page.objOptions.strFolder
    page._folder(str(Path(tmp_path.anchor)))
    assert page.objOptions.strFolder == strKept
    assert page.txtFolder.text() == strKept


def test_wrong_entries_do_not_count(page) -> None:
    """Addresses that are none and countries that are none are left out."""
    from PySide6.QtWidgets import QLineEdit

    page._addresses("lstOnly")(["192.168.1.0/24", "my house"])
    assert page.objOptions.lstOnly == ["192.168.1.0/24"]
    page._addresses("lstOnly")([])
    txtField = QLineEdit("us; Canada, mx, us")
    page._countries(txtField)
    assert page.objOptions.lstCountries == ["US", "MX"]
    page._page("mods", blnOn=False)
    assert page.objOptions.lstHidden == ["mods"]
    page._page("mods", blnOn=True)
    assert not page.objOptions.lstHidden


def test_the_search_leads_to_it(window) -> None:
    """Words people would type lead to the page."""
    from xkpal.ui.search import HOMES

    assert HOMES["site"] == "remote"
    window.open("remote:own")
    assert window.page.wgtTabs.current == 0


def test_an_address_on_the_internet(page, bench: Bench, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each kind asks for what it needs, a name that is in use is never taken unasked, and None goes back."""
    from xkpal.core.hosting.tunnel import NameTaken
    from xkpal.ui.programs import Pick
    from xkpal.ui.webaddress import WebAddress
    from xkpal.ui.widgets import Ask

    lstAsked, lstSet, lstServers, lstAnswers = [], [], [], [True, False]
    lstTyped = ["not a name", "Play.Example.com"]

    def set_address(strWay: str, strName: str, _objTask, *, strServer="", strLine=None, blnReplace: bool = False) -> None:
        """Stands in for the programs."""
        lstServers.append((strServer, strLine))
        lstSet.append((strWay, strName, blnReplace))
        if strWay == "tunnel" and not blnReplace:
            raise NameTaken("play.example.com leads somewhere else.")
        page.objOptions.strDoor, page.objOptions.strDoorName = strWay, strName

    monkeypatch.setattr(page.objSite, "set_address", set_address)
    monkeypatch.setattr(Ask, "words", lambda *_varAll, **_dicMore: lstTyped.pop(0) if lstTyped else None)
    monkeypatch.setattr(
        Ask,
        "sure",
        lambda _wgtParent, strTitle, *varMore, **_dicMore: (
            lstAsked.append((strTitle, varMore[-1])),
            lstAnswers.pop(0) if lstAnswers else True,
        )[1],
    )
    pnlAddress = page.pnlAddress
    assert isinstance(pnlAddress, WebAddress)
    assert pnlAddress.dicWays[""].chkMark.isChecked()
    assert pnlAddress.wgtButtons.isHidden()

    pnlAddress.dicWays["quick"].chkMark.click()
    spin(lambda: pnlAddress._objTask is None and lstSet)
    assert lstAsked == [("Use a free address?", "Install")]
    assert lstSet == [("quick", "", False)]
    assert "Opening the address" in words(pnlAddress)
    monkeypatch.setattr(type(page.objSite.objDoor), "address", property(lambda _objDoor: "https://a-b.trycloudflare.com"))
    page.refresh()
    assert "Opening the address" not in words(pnlAddress) or pnlAddress.lblState.isHidden()
    assert page._address() == "https://a-b.trycloudflare.com"

    # A no to the program leaves everything as it was, and nothing was installed.
    lstTyped.insert(0, "play.example.com")
    pnlAddress.dicWays["tunnel"].chkMark.click()
    assert lstAsked[-1] == ("Install Cloudflare Tunnel?", "Install")
    assert len(lstSet) == 1
    assert pnlAddress.dicWays["quick"].chkMark.isChecked()

    pnlAddress.dicWays["tunnel"].chkMark.click()
    spin(lambda: len(lstSet) == 3 and pnlAddress._objTask is None)
    assert lstSet[1:] == [("tunnel", "play.example.com", False), ("tunnel", "play.example.com", True)]
    assert lstAsked[-1][0] == "Lead the name here?"
    assert not pnlAddress.btnName.isHidden()

    # Backing out of the question for the name leaves everything as it was.
    pnlAddress.dicWays["direct"].chkMark.click()
    assert len(lstSet) == 3
    assert pnlAddress.dicWays["tunnel"].chkMark.isChecked()

    # A domain that leads straight here asks which web server to use, and that can be changed later.
    lstPicked = [None, Pick("apache", ""), Pick("nginx", "1.30")]
    monkeypatch.setattr("xkpal.ui.webaddress.ask_server", lambda *_varAll: lstPicked.pop(0))
    for intTimes in (3, 4):
        lstTyped[:] = ["play.example.com"]
        pnlAddress.dicWays["direct"].chkMark.click()
        spin(lambda intTimes=intTimes: len(lstSet) == intTimes and pnlAddress._objTask is None)
    assert (lstSet[-1], lstServers[-1]) == (("direct", "play.example.com", False), ("apache", ""))
    assert not pnlAddress.btnServer.isHidden()
    pnlAddress.btnServer.click()
    spin(lambda: len(lstSet) == 5 and pnlAddress._objTask is None)
    assert (lstSet.pop(), lstServers[-1]) == (("direct", "play.example.com", False), ("nginx", "1.30"))
    # The user's own web server needs no program, and the text for it shows at once.
    lstShown: list[object] = []
    monkeypatch.setattr("xkpal.ui.webaddress.OwnServer.exec", lambda frmText: lstShown.append(frmText.dicNames))
    lstTyped[:] = ["play.example.com"]
    pnlAddress.dicWays["own"].chkMark.click()
    spin(lambda: lstShown and pnlAddress._objTask is None)
    assert (lstSet.pop(), lstServers[-1]) == (("own", "play.example.com", False), ("", None))
    assert lstShown == [{"play.example.com": page.objOptions.intOwnPort}]
    assert not pnlAddress.btnOwn.isHidden() and pnlAddress.btnServer.isHidden()
    pnlAddress.dicWays[""].chkMark.click()
    spin(lambda: len(lstSet) == 5 and pnlAddress._objTask is None)
    assert page.objOptions.strDoor == ""


def test_which_web_server(page, window, monkeypatch: pytest.MonkeyPatch) -> None:
    """The one in use is marked, the button says if something gets installed, and backing out gives nothing."""
    from PySide6.QtWidgets import QDialog

    from xkpal.core.hosting import letsencrypt
    from xkpal.core.hosting.kit import Kit
    from xkpal.ui import programs
    from xkpal.ui.widgets import Ask, Option

    dicHave, lstSeen, lstAnswers = {"caddy": "2.10.0"}, [], [True, True, False]
    objKit = Kit(window.objEngine.objPaths.pthRoot / "kit")
    monkeypatch.setattr(objKit, "version", lambda objProgram: dicHave.get(objProgram.strId, ""))
    monkeypatch.setattr(programs, "offered", lambda _objProgram: [])

    def answer(frmAsk: Ask) -> QDialog.DialogCode:
        """Looks at the question, and picks the last web server that can be picked."""
        lstRows = frmAsk.findChildren(Option)
        lstSeen.append([wgtRow.chkMark.isChecked() for wgtRow in lstRows])
        lstSeen.append(frmAsk.btnGo.text())
        [wgtRow for wgtRow in lstRows if wgtRow.isEnabled()][-1].chkMark.click()
        lstSeen.append(frmAsk.btnGo.text())
        return QDialog.DialogCode.Accepted if lstAnswers.pop(0) else QDialog.DialogCode.Rejected

    monkeypatch.setattr(Ask, "exec", answer)
    assert programs.ask_server(window, objKit, "caddy") == ("apache", "")
    assert lstSeen == [[True, False, False], "Use it", "Install"]
    # The other two need a certificate that this app gets for them, which an old Mac cannot do.
    monkeypatch.setattr(letsencrypt, "possible", lambda: False)
    assert programs.ask_server(window, objKit, "caddy") == ("caddy", "")
    assert programs.ask_server(window, objKit, "nonsense") is None


def test_which_version(window, monkeypatch: pytest.MonkeyPatch) -> None:
    """Every version the maker still offers can be picked, and one without fixes asks again first."""
    from PySide6.QtWidgets import QDialog

    from xkpal.core.hosting.kit import Kit
    from xkpal.core.hosting.makers import Release
    from xkpal.ui import programs
    from xkpal.ui.widgets import Ask

    lstReleases = [
        Release("1.31.4", "", ""),
        Release("1.30.6", "", "", strLine="1.30"),
        Release("1.28.9", "", "", strLine="1.28", blnEnded=True),
    ]
    lstWanted, lstTitles, lstSeen = ["", "1.30", "1.28", "1.28"], [], []
    lstSure = [False, True]
    monkeypatch.setattr(programs, "offered", lambda _objProgram: lstReleases)

    def answer(frmAsk: Ask) -> QDialog.DialogCode:
        """Waits for the versions, and picks the next one."""
        cboVersion = frmAsk.findChild(programs.Choice)
        spin(lambda: cboVersion.count() == 3)
        cboVersion.setCurrentIndex(cboVersion.findData(lstWanted.pop(0)))
        lstSeen.append(frmAsk.findChild(programs._Versions).lblHelp.text())
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(Ask, "exec", answer)
    monkeypatch.setattr(
        Ask, "sure", lambda _wgtParent, strTitle, *_varAll, **_dicMore: (lstTitles.append(strTitle), lstSure.pop(0))[1]
    )
    objKit = Kit(window.objEngine.objPaths.pthRoot / "kit")
    lstGot = [programs.ask_server(window, objKit, "nginx") for _ in range(4)]
    assert lstGot == [("nginx", ""), ("nginx", "1.30"), None, ("nginx", "1.28")]
    assert lstTitles == ["Use an old version?"] * 2
    assert lstSeen[1] == "Stays on 1.30 and takes its fixes."
