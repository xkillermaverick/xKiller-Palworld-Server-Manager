"""The user agreement: asked once, before anything else, and never in the way of a server."""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

import pytest

from conftest import Bench, spin, until, words
from xkpal.core import agreement, installed, uninstall
from xkpal.core.files import read_json, write_json
from xkpal.core.paths import AppPaths
from xkpal.core.settings import SettingsStore

TOP = Path(__file__).resolve().parents[1]


@pytest.fixture
def fresh(bench: Bench):
    """The app's window on a computer where nobody accepted anything yet."""
    from PySide6.QtWidgets import QApplication

    from xkpal.ui import theme
    from xkpal.ui.window import Window

    objApp = QApplication.instance() or QApplication([])
    theme.apply(objApp, "dark", "blue")
    frmWindow = Window(bench.objEngine)
    frmWindow.resize(1240, 860)
    frmWindow.show()
    yield frmWindow
    frmWindow.finish()
    objApp.processEvents()


def test_the_words_have_a_number_and_say_what_counts() -> None:
    """Without the number nobody could be asked about a newer one, and the most important words must not get lost."""
    assert agreement.version() == 2
    strTerms, strPrivacy = agreement.read(agreement.TERMS), agreement.read(agreement.PRIVACY)
    for strWords in ("WITHOUT ANY WARRANTY", "NOT LIABLE", "By choosing Agree", "PolyForm Noncommercial License 1.0.0"):
        assert strWords in strTerms
    for strWords in ("random ID of this install", "IP address", "12 months", "30 days"):
        assert strWords in strPrivacy
    lstNumbers = [int(strNumber) for strNumber in re.findall(r"^## (\d+)\.", strTerms, re.MULTILINE)]
    assert lstNumbers == list(range(1, len(lstNumbers) + 1))
    strPlain = agreement.plain(strTerms)
    assert "**" not in strPlain and "\n#" not in strPlain and strPlain.startswith("User agreement\n")


def test_it_is_remembered_and_a_newer_one_is_asked_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """One answer is enough for each version, and for all servers on the computer."""
    objPaths = AppPaths(tmp_path / "data").ensure()
    assert not agreement.accepted(objPaths)
    agreement.accept(objPaths)
    dicNote = read_json(objPaths.agreement)
    assert agreement.accepted(objPaths) and dicNote["where"] == "app" and len(dicNote["sha256"]) == 64
    assert objPaths.agreement.parent == tmp_path / "data"
    intNewer = agreement.version() + 1
    monkeypatch.setattr(agreement, "version", lambda: intNewer)
    assert not agreement.accepted(objPaths)


@pytest.mark.parametrize("varNote", [None, [], {}, {"version": True}, {"version": "1"}, {"version": 0}])
def test_a_damaged_note_only_asks_again(tmp_path: Path, varNote: Any) -> None:
    """Nonsense in the file is not an answer."""
    objPaths = AppPaths(tmp_path / "data").ensure()
    write_json(objPaths.agreement, varNote)
    assert not agreement.accepted(objPaths)


@pytest.mark.parametrize(
    ("strMarker", "blnCounts"),
    [
        ("2 xKiller", True),
        ("2 XKILLER", True),
        ("7 xKiller", True),
        ("1 xKiller", False),
        ("2 Annie", False),
        ("2 *", True),
        ("1 *", False),
        ("2", False),
    ],
)
def test_the_installer_already_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, strMarker: str, blnCounts: bool
) -> None:
    """Whoever accepted it there is not asked again. Another user of the computer is."""
    (tmp_path / "agreed.txt").write_text(strMarker, encoding="utf-8")
    monkeypatch.setattr(installed, "finished_folder", lambda: tmp_path)
    monkeypatch.setenv("USERNAME", "xKiller")
    objPaths = AppPaths(tmp_path / "data").ensure()
    assert agreement.accepted(objPaths) is blnCounts
    assert objPaths.agreement.is_file() is blnCounts


def test_the_installer_shows_the_same_words() -> None:
    """The installer has to use the agreement, and write the note that the app looks for."""
    strSetup = (TOP / "packaging/setup.iss").read_text(encoding="utf-8")
    assert "LicenseFile={#Agreement}" in strSetup and "not WizardSilent" in strSetup
    assert "{app}\\agreed.txt'), '{#AgreementVersion} ' + Who" in strSetup and "Who := GetUserNameString()" in strSetup


def test_what_the_installer_was_told_counts_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The settings to start with are there for somebody new, and never for somebody who has settings."""
    (tmp_path / "defaults.txt").write_text(
        " interface.theme = dark ;piece_update.python=own;backup.nonsense=1;sleep=x;;interface.start_screen=off",
        encoding="utf-8-sig",
    )
    monkeypatch.setattr(installed, "finished_folder", lambda: tmp_path)
    objStore = SettingsStore(tmp_path / "data/settings.json")
    objLook = objStore.objValue.objInterface
    assert objStore.blnFirstRun and (objLook.strTheme, objLook.blnStartScreen) == ("dark", False)
    assert objStore.objValue.objPieceUpdate.strPython == "own"
    objLook.strTheme = "light"
    (tmp_path / "data").mkdir()
    objStore.save()
    assert SettingsStore(tmp_path / "data/settings.json").objValue.objInterface.strTheme == "light"


def test_one_file_for_every_program_on_linux(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The installer with every program writes one file, with a line for each of them."""
    (tmp_path / "xkiller-clan").mkdir()
    (tmp_path / "xkiller-clan/settings.conf").write_text(
        "agree: 1\nagree palworld: 2\nxKiller Command: look=dark\nxKiller Palworld Server Manager: interface.theme=dark\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(installed, "finished_folder", lambda: tmp_path)
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    monkeypatch.setattr(installed.sys, "platform", "linux")
    assert installed.accepted() == "2 *" and installed.defaults() == {"interface": {"theme": "dark"}}


def test_the_window_opens_after_agree(bench: Bench, fresh: Any) -> None:
    """Only the agreement can be seen first, and everything else after it."""
    assert fresh.wgtSide.isHidden() and fresh.wgtTop.isHidden()
    assert "without a warranty" in words(fresh.page) and "User agreement" in words(fresh.page)
    fresh.open("settings")
    assert "without a warranty" in words(fresh.page)
    fresh.page.btnAgree.click()
    spin(lambda: fresh.wgtSide.isVisible())
    assert agreement.accepted(bench.objEngine.objPaths)
    assert fresh.wgtTop.isVisible() and "without a warranty" not in words(fresh.page)


def test_a_server_goes_on_without_an_answer(bench: Bench, fresh: Any) -> None:
    """After an update nobody may be at the computer. The server is looked after all the same."""
    bench.up()
    until(lambda: bench.objEngine.objSnapshot.running)
    assert agreement.settled(bench.objEngine) and not agreement.accepted(bench.objEngine.objPaths)


def test_without_a_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """In a terminal it is asked in words. A service has nobody to ask, so it goes on."""

    class Terminal(io.StringIO):
        """What somebody types."""

        def isatty(self) -> bool:
            """A real person sits there."""
            return True

    objPaths = AppPaths(tmp_path / "data").ensure()
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert agreement.ask_in_terminal(objPaths) and not agreement.accepted(objPaths)
    monkeypatch.setattr("sys.stdin", Terminal("no\n"))
    assert not agreement.ask_in_terminal(objPaths)
    monkeypatch.setattr("sys.stdin", Terminal("Agree\n"))
    assert agreement.ask_in_terminal(objPaths) and agreement.accepted(objPaths)
    assert agreement.PAGE in capsys.readouterr().out


def test_both_texts_can_be_read_later(window: Any) -> None:
    """They are linked on the About page."""
    from xkpal.ui.reading import Paper

    window.open("about")
    assert "User agreement" in words(window.page) and "Privacy" in words(window.page)
    for strFile, strWords in ((agreement.TERMS, "What you take care of"), (agreement.PRIVACY, "Your rights")):
        objPaper = Paper(window, strFile)
        strText = objPaper.layFields.itemAt(0).widget().toPlainText()
        assert strWords in strText
        objPaper.deleteLater()


def test_without_a_yes_the_app_offers_to_go(
    fresh: Any, answers: list[Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Whoever does not agree can uninstall, close or go back, and nothing else opens meanwhile."""
    from PySide6.QtWidgets import QApplication

    lstClosed: list[bool] = []
    monkeypatch.setattr(QApplication, "quit", lambda: lstClosed.append(True))
    monkeypatch.setattr(uninstall, "way", lambda: uninstall.Way(pthTrash=tmp_path / "App.AppImage"))

    def back(objAsk: Any) -> bool:
        """Reads the question and goes back."""
        assert "cannot be used" in words(objAsk) and "keeps your server" in words(objAsk)
        return False

    def close(objAsk: Any) -> bool:
        """Only closes the app."""
        objAsk._close()
        return False

    answers.append(back)
    fresh.page.btnRefuse.click()
    assert not lstClosed and fresh.wgtSide.isHidden() and fresh.objLeaving is None
    answers.append(close)
    fresh.page.btnRefuse.click()
    assert len(lstClosed) == 1 and fresh.objLeaving is None
    answers.append(lambda objAsk: True)
    fresh.page.btnRefuse.click()
    assert len(lstClosed) == 2 and fresh.objLeaving.pthTrash == tmp_path / "App.AppImage"
    assert not agreement.accepted(fresh.objEngine.objPaths)


def test_the_close_button_does_not_hide_an_app_nobody_agreed_to(fresh: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """It would go on beside the clock, where some of it could still be used."""
    from PySide6.QtWidgets import QApplication

    lstClosed: list[bool] = []
    monkeypatch.setattr(QApplication, "quit", lambda: lstClosed.append(True))
    fresh.objEngine.settings.objInterface.blnCloseToTray = True
    fresh.close()
    assert lstClosed
    assert not fresh.wgtTray.actStart.isVisible() and not fresh.wgtTray.actBackUp.isVisible()


def test_every_kind_of_copy_goes_its_own_way(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An installed app is uninstalled. A folder that can hold backups is only shown, never deleted."""
    pthTop = tmp_path / "opt" / "app"
    pthTop.mkdir(parents=True)
    monkeypatch.setattr(uninstall, "program_folder", lambda: pthTop)
    monkeypatch.setattr(uninstall, "finished_folder", lambda: None)
    assert uninstall.way() == uninstall.Way(pthFolder=pthTop)
    monkeypatch.setattr(uninstall, "finished_folder", lambda: pthTop)
    monkeypatch.setattr(uninstall, "is_portable", lambda: True)
    assert not uninstall.way().by_itself
    monkeypatch.setattr(uninstall, "is_portable", lambda: False)
    monkeypatch.setattr(uninstall, "appimage", lambda: tmp_path / "App.AppImage")
    monkeypatch.setattr("sys.platform", "linux")
    assert uninstall.way().pthTrash == tmp_path / "App.AppImage"

    monkeypatch.setattr(uninstall, "appimage", lambda: None)
    monkeypatch.setattr(uninstall, "store", lambda: "apt-get")
    monkeypatch.setattr(uninstall.shutil, "which", lambda strName: f"/usr/bin/{strName}")
    monkeypatch.setattr(uninstall.os, "geteuid", lambda: 1000, raising=False)
    monkeypatch.setenv("DISPLAY", ":0")
    assert uninstall.way() == uninstall.Way(pthFolder=pthTop)
    monkeypatch.setattr(uninstall, "_PLACES", (pthTop.parent,))
    assert uninstall.way().tupCommand == ("/usr/bin/pkexec", "apt-get", "remove", "-y", uninstall.PACKAGE)
    monkeypatch.setattr(uninstall.shutil, "which", lambda strName: None)
    assert uninstall.way().strType == f"sudo apt-get remove -y {uninstall.PACKAGE}"

    monkeypatch.setattr("sys.platform", "win32")
    assert uninstall.way() == uninstall.Way(pthFolder=pthTop)
    (pthTop / "unins000.exe").touch()
    assert uninstall.way().tupCommand == (str(pthTop / "unins000.exe"),)


def test_the_name_of_the_package_is_the_same_everywhere() -> None:
    """The store only takes away what it knows by this name."""
    for strFile, strLine in (("control", "Package: "), ("app.spec", "Name: "), ("pkginfo", "pkgname = ")):
        assert f"{strLine}{uninstall.PACKAGE}\n" in (TOP / "packaging" / strFile).read_text(encoding="utf-8")
