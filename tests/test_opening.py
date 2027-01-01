"""The start screen."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication

from xkpal.core.paths import AppPaths
from xkpal.ui import app, theme
from xkpal.ui.opening import Opening


@pytest.fixture(autouse=True)
def _program() -> QApplication:
    """Qt wants one before the first window."""
    return QApplication.instance() or QApplication([])


def test_the_halves_come_closer_and_a_click_ends_the_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each step gets where it should, with and without movement."""
    wgtOpening = Opening("A name", "light")
    wgtOpening.start()
    assert wgtOpening.dblDone == 0.3 and not wgtOpening.blnDark and wgtOpening.isVisible()
    wgtOpening.blnSkipped = True
    wgtOpening.step(0.6, 60)
    assert wgtOpening.dblDone == 0.6
    wgtOpening.blnSkipped = False
    monkeypatch.setattr(theme, "calm", lambda: True)
    wgtOpening.step(0.9, 60)
    wgtOpening.end()
    assert wgtOpening.dblDone == 1 and not wgtOpening.isVisible()


@pytest.mark.parametrize(
    ("dicSaved", "blnMinimized", "blnThere"),
    [
        ({}, False, True),
        ({"start_screen": False}, False, False),
        ({"start_minimized": True}, False, False),
        ({}, True, False),
    ],
)
def test_it_can_be_turned_off(tmp_path: Path, dicSaved: dict[str, bool], blnMinimized: bool, blnThere: bool) -> None:
    """It also stays away when the app opens as an icon next to the clock."""
    objPaths = AppPaths(tmp_path)
    objPaths.settings.write_text(json.dumps({"interface": dicSaved}), "utf-8")
    wgtOpening = app._opening(objPaths, argparse.Namespace(minimized=blnMinimized, self_test=""))
    assert (wgtOpening is not None) == blnThere
    if wgtOpening is not None:
        wgtOpening.end()


def test_a_mac_is_not_asked_for_the_icon_of_the_app(_program: QApplication, monkeypatch: pytest.MonkeyPatch) -> None:
    """Whatever Qt itself does when a window comes to the front is taken away on a Mac, and only there."""
    lstTold: list[object] = []
    _program.focusWindowChanged.connect(lstTold.append)
    monkeypatch.setattr(app.sys, "platform", "linux")
    app.leave_icon_alone(_program)
    _program.focusWindowChanged.emit(None)
    assert lstTold == [None]
    monkeypatch.setattr(app.sys, "platform", "darwin")
    app.leave_icon_alone(_program)
    _program.focusWindowChanged.emit(None)
    assert lstTold == [None]
