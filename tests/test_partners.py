"""The hint at paid links: only when the website has them, never a paid address in the app, and easy to turn off."""

from __future__ import annotations

from conftest import Bench, words
from site_standin import Site
from xkpal import services
from xkpal.core.hosting.namehosts import GIVERS
from xkpal.ui import names


def test_the_hint_shows_only_when_there_is_something(bench: Bench, site: Site, window, answers, monkeypatch) -> None:
    lstSeen: list[str] = []
    monkeypatch.setattr(names, "go", lstSeen.append)

    def look() -> str:
        """Opens the list and reads it."""
        lstWords = []
        answers.append(lambda frmList: lstWords.append(words(frmList)) or True)
        names.show(window)
        return lstWords[0]

    assert bench.objEngine.objWebsite.ask_now()
    assert "Paid links" not in look()
    site.dicSettings["partners"] = True
    assert bench.objEngine.objWebsite.ask_now()
    # The words stand beside the button itself, not on another page.
    assert names.PAID in look()
    bench.objEngine.settings.objInterface.blnPartners = False
    assert "Paid links" not in look()
    bench.objEngine.settings.objInterface.blnPartners = True
    bench.objEngine.settings.objRemote.blnOffline = True
    assert "Paid links" not in look()


def test_the_app_has_no_paid_address() -> None:
    assert services.PARTNERS.startswith(services.WEBSITE)
    for objSeller in GIVERS:
        # A mark of a partner is always something behind the address.
        assert "?" not in objSeller.strPage and "#" not in objSeller.strPage
