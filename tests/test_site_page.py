"""The page of the app that looks after its own control site."""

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


def test_it_is_only_built_when_somebody_looks(bench: Bench, window) -> None:
    """Most people never use it. While it is off there is one switch and nothing else."""
    window.open("remote")
    assert window.page.pnlOwn is None
    window.open("remote:own")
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
    assert "Make my account" in words(page.pnlAccounts)
    page.pnlAccounts._first()
    spin(lambda: "Invite somebody" in words(page.pnlAccounts))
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
    strAddress, strInvite = lstLinks[0].split("/#invite=")
    assert strAddress == page.objHost.address()
    assert page.objHost.objPeople.invited(strInvite).strName == "Annie"
    assert "Invited, not here yet." in words(page.pnlAccounts)


def test_changing_and_removing_somebody(page, monkeypatch: pytest.MonkeyPatch) -> None:
    """Another list, kept out, removed."""
    from xkpal.ui.widgets import Ask

    objPeople = page.objHost.objPeople
    objAnnie, _strNone = objPeople.add("Annie", "viewer", "seven quiet lamps")
    page.refresh()
    page.pnlAccounts._give(objAnnie, "moderator")
    spin(lambda: objPeople.everyone()[0].strRole == "moderator")
    page.pnlAccounts._stop(objAnnie)
    spin(lambda: "Kept out for now." in words(page.pnlAccounts))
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
    assert window.page.wgtTabs.current == 1
