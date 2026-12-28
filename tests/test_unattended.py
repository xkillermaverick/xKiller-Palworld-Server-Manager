"""The page with the switch for the service, and what closing the window means then."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
from PySide6.QtWidgets import QApplication

from conftest import spin
from xkpal.core.engine import Engine
from xkpal.core.service import plan
from xkpal.core.service.deputy import RESTING, Deputy, Post
from xkpal.core.service.plan import ServiceError, Status


class PaperComputer:
    """Stands in for the part that asks the computer."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Starts without a service."""
        self.objStatus = Status()
        self.strRefusal = ""
        self.lstDone: list[str] = []
        monkeypatch.setattr(plan, "status", lambda *_: self.objStatus)
        monkeypatch.setattr(plan, "turn_on", lambda _: self._do("on"))
        monkeypatch.setattr(plan, "turn_off", lambda _: self._do("off"))

    def _do(self, strWhat: str) -> None:
        """Turns it on or off, or refuses."""
        if self.strRefusal:
            raise ServiceError(self.strRefusal)
        self.lstDone.append(strWhat)
        self.objStatus = Status(strWhat == "on", strWhat == "on")


@pytest.fixture
def computer(monkeypatch: pytest.MonkeyPatch) -> PaperComputer:
    """A computer on which nothing is really set up."""
    return PaperComputer(monkeypatch)


def _part(frmWindow: Any) -> Any:
    """The part of the page, after the computer has answered."""
    frmWindow.open("choices")
    pnlPart = frmWindow.page.pnlAlone
    spin(lambda: pnlPart.chkMain.isEnabled())
    return pnlPart


def test_the_switch(window: Any, computer: PaperComputer) -> None:
    """It sets the service up and removes it, and always shows how it really is."""
    pnlPart = _part(window)
    assert not pnlPart.chkMain.isChecked() and pnlPart.wgtOld.isHidden()
    pnlPart.chkMain.click()
    assert not pnlPart.chkMain.isEnabled()
    spin(lambda: pnlPart.chkMain.isEnabled())
    assert computer.lstDone == ["on"] and pnlPart.chkMain.isChecked()
    assert "takes over when you close" in pnlPart.wgtMain.lblHelp.text()

    computer.strRefusal = "Nothing was changed."
    pnlPart.chkMain.click()
    spin(lambda: pnlPart.chkMain.isEnabled())
    assert pnlPart.chkMain.isChecked(), "The switch says that it is off, and it is not"

    computer.strRefusal = ""
    pnlPart.chkMain.click()
    spin(lambda: pnlPart.chkMain.isEnabled())
    assert computer.lstDone == ["on", "off"] and not pnlPart.chkMain.isChecked()


@pytest.mark.parametrize(
    ("objStatus", "strTitle"),
    [
        (Status(True, True, True), "Something has moved since then"),
        (Status(True, False, False), "The service stopped"),
        (Status(True, True, False), ""),
    ],
)
def test_when_it_needs_help(window: Any, computer: PaperComputer, objStatus: Status, strTitle: str) -> None:
    """A folder that moved and a service that stopped both get a button that sets it up again."""
    computer.objStatus = objStatus
    pnlPart = _part(window)
    assert pnlPart.wgtOld.isHidden() is not bool(strTitle)
    if strTitle:
        assert pnlPart.wgtOld.lblName.text() == strTitle
        pnlPart.wgtOld.wgtControl.click()
        spin(lambda: pnlPart.wgtOld.isHidden())
        assert computer.lstDone == ["on"]


def test_where_it_does_not_work(window: Any, computer: PaperComputer) -> None:
    """The reason is there, and the switch cannot be used."""
    computer.objStatus = Status(strProblem="This Linux does not use systemd.")
    window.open("choices")
    pnlPart = window.page.pnlAlone
    spin(lambda: "systemd" in pnlPart.wgtMain.lblHelp.text() and "own user" not in pnlPart.wgtMain.lblHelp.text())
    assert not pnlPart.chkMain.isEnabled()


def test_closing_leaves_it_to_the_service(
    window: Any, bench: Any, answers: list[Callable[[Any], bool]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """With a service the window really closes and asks nothing. Without one it asks, because backups would stop."""
    objEngine: Engine = bench.objEngine
    objEngine.settings.dicFeatures["backups"] = True
    objEngine.settings.objInterface.blnCloseToTray = False
    bench.up()
    spin(lambda: window.objLatest.running)
    lstQuit: list[int] = []
    monkeypatch.setattr(QApplication, "quit", lambda: lstQuit.append(1))
    answers.append(lambda _: False)
    window.close()
    assert not answers and not lstQuit

    (objEngine.objPaths.pthRoot / "service").mkdir(exist_ok=True)
    Post(objEngine.objPaths.pthRoot).say(RESTING)
    objEngine.use_deputy(Deputy(objEngine.objPaths.pthRoot))
    objEngine.settings.objInterface.blnCloseToTray = True
    window.close()
    assert lstQuit == [1] and window.isVisible()
