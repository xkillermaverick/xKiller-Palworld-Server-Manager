"""The frame around a control: only for people who use the keyboard."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox, QPushButton, QVBoxLayout, QWidget

from xkpal.ui import focus
from xkpal.ui.focus import TabKey, framed


class Page(TabKey, QWidget):
    """A window with two buttons and a tick."""


def test_the_frame_comes_with_the_tab_key_and_goes_with_a_click(window) -> None:
    """Nothing is framed at the start, although something always has the keyboard."""
    focus._Hand.blnKeys = False
    wgtPage = Page()
    layAll = QVBoxLayout(wgtPage)
    lstAll = [QPushButton("One"), QPushButton("Two"), QCheckBox("Three")]
    for wgtOne in lstAll:
        layAll.addWidget(wgtOne)
    wgtPage.show()
    wgtPage.activateWindow()
    QTest.qWaitForWindowActive(wgtPage)
    lstAll[0].setFocus()
    assert not framed(lstAll[0]) and not lstAll[0].property("keys")
    QTest.keyClick(wgtPage.windowHandle(), Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is lstAll[1]
    assert framed(lstAll[1]) and lstAll[1].property("keys") and not framed(lstAll[0])
    posClick = lstAll[2].mapTo(wgtPage, lstAll[2].rect().center())
    QTest.mouseClick(wgtPage.windowHandle(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, posClick)
    assert not framed(lstAll[2]) and not lstAll[2].property("keys")
    QTest.keyClick(wgtPage.windowHandle(), Qt.Key.Key_Backtab)
    assert framed(QApplication.focusWidget())
    wgtPage.close()


def test_the_window_opens_without_a_frame(window) -> None:
    """The list at the side has the keyboard then. It is only marked as the page that is open."""
    focus._Hand.blnKeys = False
    window.wgtSide.tblNav.setFocus()
    assert not framed(window.wgtSide.tblNav)
    window.focusNextPrevChild(True)
    assert focus._Hand.blnKeys
