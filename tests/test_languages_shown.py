"""The languages where people see them: in the window while it is open, and what the control panel hands out."""

from __future__ import annotations

import gc
import json
from typing import Any

import pytest

from conftest import Bench, free_port, until
from xkpal.core import language

pytest.importorskip("PySide6")

# One that writes longer words, one with other letters and one without spaces.
SOME = ("de", "ru", "ja")


@pytest.fixture(autouse=True)
def english_afterwards():
    """No test leaves another language behind for the next one."""
    yield
    language.use(language.ENGLISH)


def settle() -> None:
    """Lets the window finish, and throws away what it no longer needs."""
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtWidgets import QApplication

    for _ in range(3):
        QApplication.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()


def words(wgtInside: Any) -> list[str]:
    """Every text that can be read in a part of the window."""
    from PySide6.QtWidgets import QAbstractButton, QLabel

    return [wgtOne.text() for wgtOne in (*wgtInside.findChildren(QLabel), *wgtInside.findChildren(QAbstractButton))]


def speak(frmWindow: Any, strCode: str) -> None:
    """Chooses a language the way the settings page does."""
    frmWindow.objEngine.settings.objInterface.strLanguage = strCode
    frmWindow.use_language()
    settle()


def test_the_window_changes_while_it_is_open(window: Any) -> None:
    """Everything is in the new language at once, and going back gives exactly what was there before."""
    window.open("choices")
    settle()
    lstBefore = words(window.page)
    assert "Opening and closing" in lstBefore
    for strCode in SOME:
        speak(window, strCode)
        lstNow = words(window.page)
        assert language.current() == strCode
        assert language.shown("Opening and closing") in lstNow
        assert "Opening and closing" not in lstNow
        assert window.wgtSide.txtFind.placeholderText() == language.shown("Search")
    speak(window, "en")
    assert words(window.page) == lstBefore


def test_changing_the_language_leaves_nothing_behind(window: Any) -> None:
    """The old pages are gone afterwards, and the keys for the search belong to one field only."""
    from PySide6.QtGui import QShortcut
    from PySide6.QtWidgets import QApplication

    window.open("choices")
    speak(window, "de")
    intBefore = len(QApplication.allWidgets())
    for strCode in (*SOME, *SOME, "de"):
        speak(window, strCode)
    assert len(QApplication.allWidgets()) <= intBefore + 5
    lstFind = [objKeys for objKeys in window.findChildren(QShortcut) if objKeys.key().toString() == "Ctrl+F"]
    assert len(lstFind) == 1


def test_a_page_with_changes_is_kept(window: Any) -> None:
    """What somebody typed and did not save yet is worth more than a page in the new language."""
    window.open("world")
    settle()
    frmBefore = window.page
    frmBefore.blnUnsaved = True
    speak(window, "de")
    assert window.page is frmBefore
    frmBefore.blnUnsaved = False


def test_the_site_hands_out_languages(bench: Bench) -> None:
    """The page asks for the words of one language. Words somebody put right count there too."""
    from test_site_server import Browser

    objOptions = bench.objEngine.settings.objSite
    objOptions.intPort, objOptions.strReach, objOptions.blnSecure = free_port(), "here", False
    pthOwn = bench.objEngine.objPaths.languages
    pthOwn.mkdir(parents=True, exist_ok=True)
    (pthOwn / "de.json").write_text(json.dumps({"Players": "Zocker"}), encoding="utf-8")
    bench.enable("site")
    until(lambda: (objSite := bench.objEngine.objFeatures.get("site")) and objSite.objServer and objSite.objServer.open)
    objBrowser = Browser(bench.objEngine.objFeatures.get("site").objServer)
    intStatus, dicWords = objBrowser.ask("GET", "/languages/de.json")
    assert intStatus == 200
    assert dicWords["Players"] == "Zocker"
    assert dicWords["Start server"] == language.texts("de")["Start server"]
    for strOther in ("xx.json", "..%2Fsettings.json", "%2e%2e%2fsettings", "de.json%00", "C:%5Csettings.json"):
        assert objBrowser.ask("GET", f"/languages/{strOther}")[0] in (400, 403, 404), strOther


def test_qt_speaks_it_too(window: Any) -> None:
    """The menu of a text field and Qt's own dialogs change with the rest."""
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QLineEdit

    def menu() -> str:
        """What the right mouse button shows in a text field."""
        txtField = QLineEdit()
        mnuShown = txtField.createStandardContextMenu()
        return " ".join(actOne.text() for actOne in mnuShown.actions())

    assert "Paste" in menu()
    for strCode in (*SOME, "th", "vi", "es-419"):
        speak(window, strCode)
        strMenu = menu()
        assert language.shown("Paste") in strMenu
        assert "Paste" not in strMenu
        assert "Select" not in strMenu
    speak(window, "de")
    assert QCoreApplication.translate("QColorDialog", "Hu&e:") != "Hu&e:"
    speak(window, "en")
    assert "Paste" in menu()
    assert QCoreApplication.translate("QColorDialog", "Hu&e:") == "Hu&e:"
