"""The map: its buttons, the list beside it, and the tabs that stand beside a page's title."""

from __future__ import annotations

from typing import Any

import pytest

from conftest import Bench, spin
from xkpal.core.rest import Actor


def _opened(frmWindow: Any, strPage: str) -> Any:
    """Opens a page of the window."""
    frmWindow.open(strPage)
    frmWindow.show()
    spin(lambda: frmWindow.page.isVisible())
    return frmWindow.page


def test_the_buttons_make_the_map_larger_and_smaller(bench: Bench, window: Any) -> None:
    from xkpal.ui.look.controls import Glyph

    bench.enable("world_map")
    wgtChart = _opened(window, "map").wgtChart
    btnIn, btnOut, btnWhole = wgtChart.wgtZoom.findChildren(Glyph)
    dblWhole = wgtChart._scale
    btnOut.click()
    # The whole world is the smallest it gets.
    assert wgtChart._scale == dblWhole
    btnIn.click()
    btnIn.click()
    assert wgtChart._scale == pytest.approx(dblWhole * 1.6 * 1.6)
    btnOut.click()
    assert wgtChart._scale == pytest.approx(dblWhole * 1.6)
    wgtChart.center_on(Actor("PalBox", "", "", "", 1, 0.0, 0.0))
    btnWhole.click()
    assert wgtChart._scale == dblWhole


def test_the_map_is_there_only_while_it_is_on(bench: Bench, window: Any) -> None:
    pnlMap = _opened(window, "map")
    assert not pnlMap.pnlForm.usable and pnlMap.wgtMap.isHidden()
    bench.enable("world_map")
    _opened(window, "dashboard")
    pnlMap = _opened(window, "map")
    spin(lambda: pnlMap.pnlForm.usable and pnlMap.wgtMap.isVisible())


@pytest.mark.parametrize("strPage", ["protection", "console", "players", "mods", "updates"])
def test_tabs_stand_beside_the_title(bench: Bench, window: Any, strPage: str) -> None:
    """Every page has them at the same place."""
    from xkpal.ui.widgets import Tabs

    window.resize(1500, 900)
    pnlPage = _opened(window, strPage)
    (wgtTabs,) = pnlPage.wgtHead.findChildren(Tabs)
    spin(lambda: wgtTabs.isVisible() and wgtTabs.geometry().left() >= pnlPage.lblTitle.geometry().right())
    assert abs(wgtTabs.geometry().center().y() - pnlPage.lblTitle.geometry().center().y()) <= 3


def test_a_picture_for_the_map_is_copied_clean(bench, window, tmp_path, monkeypatch) -> None:
    """The app keeps its own copy, so the first one can be moved or deleted. What is no picture changes nothing."""
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QFileDialog

    from xkpal.ui.pages.map import Map

    objOptions = bench.objEngine.settings.objInterface
    pthPicture, pthWrong = tmp_path / "map.png", tmp_path / "wrong.png"
    objImage = QImage(64, 64, QImage.Format.Format_RGB32)
    objImage.fill(0x336699)
    objImage.save(str(pthPicture))
    pthWrong.write_bytes(b"MZ this is a program")
    wgtMap = Map(window)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_varAny: (str(pthPicture), ""))
    wgtMap._choose()
    spin(lambda: objOptions.strMapPicture != "")
    assert objOptions.strMapPicture.startswith(str(bench.objEngine.objPaths.map_picture))
    pthPicture.unlink()
    assert not wgtMap.wgtChart.pixPicture.isNull()
    strBefore, lstSaid = objOptions.strMapPicture, []
    window.objBridge.sigNotice.connect(lambda strText, _strKind: lstSaid.append(strText))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_varAny: (str(pthWrong), ""))
    wgtMap._choose()
    spin(lambda: bool(lstSaid))
    assert objOptions.strMapPicture == strBefore


def test_ways_last_places_and_own_pins(bench: Bench, window: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    """Who walks leaves a line, who leaves stays as a ring, and a pin is kept until its name is taken away."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest

    from xkpal.ui.pages import map as mappage

    bench.enable("world_map")
    pnlMap = _opened(window, "map")
    wgtChart = pnlMap.wgtChart

    def player(strName: str, dblX: float) -> Actor:
        """A player somewhere."""
        return Actor("Player", strName, "", "", 5, dblX, 0.0)

    wgtChart.take([player("Mia", 0.0), player("Ben", 0.0)], 1000.0)
    wgtChart.take([player("Mia", 90000.0)], 1005.0)
    assert len(wgtChart.dicTrails["Mia"]) == 2 and "Ben" not in wgtChart.dicTrails
    assert wgtChart.dicLeft["Ben"][1] == 1005.0
    wgtChart.take([player("Mia", 0.0), player("Ben", 0.0)], 1010.0)
    assert not wgtChart.dicLeft
    dicPins = bench.objEngine.settings.objInterface.dicMapPins
    monkeypatch.setattr(mappage.Ask, "words", lambda *_varAll: "Good ore")
    QTest.mouseDClick(wgtChart, Qt.MouseButton.LeftButton, pos=QPoint(100, 100))
    [(strAt, strName)] = dicPins.items()
    assert strName == "Good ore"
    wgtChart.grab()
    # The same pin again, and without a name it goes away.
    monkeypatch.setattr(mappage.Ask, "words", lambda *_varAll: "")
    posPin = wgtChart._place(*mappage.spot(strAt)).toPoint()
    QTest.mouseDClick(wgtChart, Qt.MouseButton.LeftButton, pos=posPin)
    assert not dicPins
    assert mappage.spot("nonsense") == (0, 0)
