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
