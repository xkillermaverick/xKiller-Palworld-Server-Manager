"""The page that changes how the app looks, with its steps back and the files for whole looks."""

import gc
import zipfile

import pytest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QWidget

from conftest import spin
from xkpal.core import arrangement, lookfile, skin
from xkpal.ui import theme


@pytest.fixture
def look(window, bench):
    """The page, open in the window."""
    window.show()
    window.open("appearance")
    yield window.page
    window.objDesk.reset(*lookfile.PARTS)


def form(frmPage, typForm):
    """One group of the page."""
    return frmPage.findChild(typForm)


def test_nothing_is_thrown_away_while_the_look_changes(window):
    """Qt crashed when Python cleaned up a closed window in the middle of it."""
    lstCleans = []

    class Listens(QWidget):
        """Hears of the new look."""

        def changeEvent(self, _objEvent):
            """Writes down if Python may clean up right now."""
            lstCleans.append(gc.isenabled())

    wgtListens = Listens(window)
    theme.apply(QApplication.instance(), "light")
    theme.apply(QApplication.instance(), "dark", blnLarge=True)
    assert wgtListens and lstCleans and not any(lstCleans) and gc.isenabled()


def test_a_slider_changes_the_look_and_one_step_goes_back(look, bench):
    from xkpal.ui.look.controls import Slide
    from xkpal.ui.look.outline import Corners

    objOptions = bench.objEngine.settings.objInterface
    look.wgtTabs.pick(1)
    pnlCorners = form(look, Corners)
    wgtCards, wgtButtons = pnlCorners.findChildren(Slide)[:2]
    intBefore = theme.objSkin.intCards
    assert not look.btnBack.isEnabled()
    for intValue in (20, 25, 30):
        wgtCards.wgtWay.setValue(intValue)
    spin(lambda: theme.objSkin.intCards == 30)
    assert objOptions.dicLook == {"shape.cards": 30}
    # The whole way of the slider is one step.
    look.btnBack.click()
    assert theme.objSkin.intCards == intBefore == wgtCards.wgtWay.value()
    assert not look.btnBack.isEnabled() and look.btnForward.isEnabled()
    look.btnForward.click()
    assert theme.objSkin.intCards == 30
    wgtButtons.wgtWay.setValue(wgtButtons.wgtWay.maximum())
    assert wgtButtons.lblNumber.text() == "Round"
    assert objOptions.dicLook["shape.buttons"] == skin.CAPSULE


def test_a_style_wins_over_corners_changed_by_hand(look, bench):
    from xkpal.ui.look.outline import Style

    objOptions = bench.objEngine.settings.objInterface
    look.wgtTabs.pick(1)
    look.objDesk.choose("shape.cards", 31)
    look.objDesk.choose("shape.font", "serif")
    form(look, Style)._style("windows")
    assert objOptions.dicLook == {"shape.style": "windows", "shape.font": "serif"}
    assert theme.objSkin.intCards == skin.STYLES["windows"]["intCards"]


def test_own_colors_stay_readable_and_go_away_again(look, bench):
    objDesk = look.objDesk
    assert objDesk.mix("panel", "#203040")
    assert theme.objCurrent.panel == "#203040"
    # A white window in the dark look would hide its words.
    assert not objDesk.mix("window", "#FFFFFF")
    assert objDesk.mixed == {"panel": "#203040"}
    objDesk.unmix()
    assert not objDesk.mixed and theme.objCurrent.panel != "#203040"


def test_pages_are_moved_hidden_and_renamed(look, bench, monkeypatch):
    from xkpal.ui.look.places import PageOrder
    from xkpal.ui.widgets import Ask, Switch

    objOptions = bench.objEngine.settings.objInterface
    look.wgtTabs.pick(3)
    pnlPages = form(look, PageOrder)
    assert not pnlPages._dicMoves["dashboard", -1].isEnabled()
    pnlPages._dicMoves["map", -1].click()
    spin(lambda: arrangement.pages(objOptions)[1] == "map")
    # The arrow stays in hand, until there is nowhere left to go.
    assert pnlPages._dicMoves["map", -1].hasFocus() or not look.isActiveWindow()
    chkMods = next(chkOne for chkOne in pnlPages.findChildren(Switch) if chkOne.accessibleName() == "Mods")
    chkMods.setChecked(False)
    spin(lambda: "mods" not in arrangement.pages(objOptions))
    monkeypatch.setattr(Ask, "words", lambda *_varAll, **_varMore: "Friends")
    pnlPages._rename("players")
    spin(lambda: arrangement.name(objOptions, "players") == "Friends")
    look.objDesk.reset(lookfile.ARRANGEMENT)
    assert arrangement.pages(objOptions) == list(arrangement.PAGES)
    look.btnBack.click()
    assert arrangement.name(objOptions, "players") == "Friends"


def test_an_own_picture_goes_through_the_airlock(look, bench, tmp_path):
    from xkpal.ui.look.ground import Ground

    imgOwn = QImage(64, 40, QImage.Format.Format_RGB32)
    imgOwn.fill(QColor("#804020"))
    pthOwn = tmp_path / "holiday.png"
    imgOwn.save(str(pthOwn))
    look.wgtTabs.pick(2)
    look.objDesk.take_picture(pthOwn)
    objOptions = bench.objEngine.settings.objInterface
    spin(lambda: objOptions.strLandscape == skin.OWN)
    assert objOptions.strPicture.startswith(str(bench.objEngine.objPaths.backgrounds))
    assert "Your picture" in [cboOne.text() for cboOne in form(look, Ground).wgtScenes._dicItems.values()]
    pthOwn.write_bytes(b"MZ this is a program")
    look.objDesk.take_picture(pthOwn)
    spin(lambda: not list(bench.objEngine.objPaths.backgrounds.glob("airlock-*")))
    assert objOptions.strLandscape == skin.OWN


@pytest.mark.parametrize("blnRedraw", [True, False])
def test_added_pictures_are_redrawn_only_when_wanted(look, bench, tmp_path, blnRedraw):
    """The switch on the Protection page decides if a picture is painted again. It works either way."""
    from xkpal.core.airlock import redraw

    lstPainted = []
    fncReal = redraw.redraw

    def watched(pthFrom, pthTo):
        """Paints as always, and writes down that it was asked."""
        lstPainted.append(pthFrom.name)
        return fncReal(pthFrom, pthTo)

    with pytest.MonkeyPatch.context() as objPatch:
        objPatch.setattr(redraw, "redraw", watched)
        bench.objEngine.settings.objScanner.blnRedraw = blnRedraw
        imgOwn = QImage(64, 40, QImage.Format.Format_RGB32)
        imgOwn.fill(QColor("#204080"))
        pthOwn = tmp_path / "lake.png"
        imgOwn.save(str(pthOwn))
        look.objDesk.take_picture(pthOwn)
        spin(lambda: bench.objEngine.settings.objInterface.strLandscape == skin.OWN)
    assert bool(lstPainted) is blnRedraw


def test_a_whole_look_is_saved_and_opened_again(look, window, bench, tmp_path, monkeypatch):
    from xkpal.ui.look import sharing

    objDesk, objOptions = look.objDesk, bench.objEngine.settings.objInterface
    pthFile = tmp_path / "Mine.xktheme"
    objDesk.choose("shape.cards", 3)
    objDesk.change("scene", strLandscape="desert")
    objDesk.arrange("away", lstPagesAway=["mods"])
    monkeypatch.setattr(sharing.Ask, "words", lambda *_varAll, **_varMore: "Mine")
    monkeypatch.setattr(sharing.QFileDialog, "getSaveFileName", lambda *_varAll: (str(pthFile.with_suffix("")), ""))
    sharing.save_look(objDesk)
    spin(pthFile.is_file)
    assert zipfile.is_zipfile(pthFile)
    objDesk.reset(*lookfile.PARTS)
    assert objOptions.strLandscape == "hills" and theme.objSkin.intCards != 3
    lstSeen = []

    def answer(objAsk):
        """Wants everything but the pages."""
        objAsk.fit()
        lstSeen.append(sorted(objAsk.dicParts))
        objAsk.dicParts[lookfile.ARRANGEMENT].setChecked(False)
        assert not objAsk.grab().isNull()
        return sharing.QDialog.DialogCode.Accepted

    monkeypatch.setattr(sharing.Opening, "exec", answer)
    sharing.take_in(objDesk, pthFile)
    spin(lambda: objOptions.strThemeFile == "Mine")
    assert lstSeen == [["arrangement", "background", "colors", "shapes"]]
    assert theme.objSkin.intCards == 3 and theme.objSkin.strScene == "desert"
    assert not objOptions.lstPagesAway
    assert not list(bench.objEngine.objPaths.backgrounds.glob("airlock-*"))
    look.btnBack.click()
    assert objOptions.strThemeFile == "" and objOptions.strLandscape == "hills"


def test_a_file_that_is_no_look_is_refused(look, window, bench, tmp_path):
    from xkpal.ui.look import sharing

    pthBad = tmp_path / "bad.xktheme"
    pthBad.write_bytes(b"not a look")
    lstSaid = []
    window.objBridge.sigNotice.connect(lambda strWords, _strRole: lstSaid.append(strWords))
    sharing.take_in(look.objDesk, pthBad)
    spin(lambda: lstSaid)
    assert not list(bench.objEngine.objPaths.backgrounds.glob("airlock-*"))


def test_the_menu_at_the_side_leads_to_the_pages(look, window):
    window.open("dashboard")
    window.open("appearance:Arrange")
    assert window.page.wgtTabs.intChosen == 3
