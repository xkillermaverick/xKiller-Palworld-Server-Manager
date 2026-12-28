"""Telling a finger from a mouse, also when a phone sends its taps as clicks."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import itertools

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from conftest import spin
from xkpal.ui.pointer import MOUSE, TOUCH, Habit, Watcher


def travel(
    objHabit: Habit, tupStart: tuple[float, float], tupEnd: tuple[float, float], dblNow: float, intSteps: int = 12
) -> None:
    """Moves the mouse in small steps, like a hand does."""
    for intStep in range(1, intSteps + 1):
        dblShare = intStep / intSteps
        objHabit.moved(
            tupStart[0] + (tupEnd[0] - tupStart[0]) * dblShare,
            tupStart[1] + (tupEnd[1] - tupStart[1]) * dblShare,
            False,
            dblNow + intStep / 60,
        )


def test_a_touch_counts_at_once_and_a_mouse_takes_over_again():
    objHabit = Habit()
    assert objHabit.strUsing == MOUSE
    objHabit.touched(10.0)
    assert objHabit.strUsing == TOUCH
    # The movement a computer makes up right after a touch.
    travel(objHabit, (0, 0), (300, 0), 10.1)
    assert objHabit.strUsing == TOUCH
    travel(objHabit, (300, 0), (0, 0), 12.0)
    assert objHabit.strUsing == MOUSE


def test_taps_that_arrive_as_clicks_are_recognized():
    objHabit = Habit()
    for intIndex, tupPlace in enumerate([(50, 50), (600, 300), (90, 500), (700, 80)]):
        objHabit.moved(*tupPlace, False, float(intIndex))
        objHabit.pressed(*tupPlace, float(intIndex))
    assert objHabit.strUsing == TOUCH


def test_a_mouse_is_never_taken_for_a_finger():
    objHabit = Habit()
    lstPlaces = [(50, 50), (600, 300), (90, 500), (700, 80), (60, 60), (650, 420)]
    for intIndex, (tupStart, tupEnd) in enumerate(itertools.pairwise(lstPlaces)):
        travel(objHabit, tupStart, tupEnd, float(intIndex), intSteps=8)
        objHabit.pressed(*tupEnd, intIndex + 0.5)
        assert objHabit.strUsing == MOUSE


def test_clicking_the_same_place_again_says_nothing():
    objHabit = Habit()
    for intIndex in range(8):
        objHabit.pressed(200, 200, float(intIndex))
    assert objHabit.strUsing == MOUSE


@pytest.fixture(scope="module")
def app():
    """Qt allows only one app, so all tests share it."""
    return QApplication.instance() or QApplication([])


def test_the_window_is_told_after_the_finger_lifts(app, monkeypatch):
    wgtContent = QWidget()
    wgtContent.resize(400, 300)
    wgtContent.show()
    QTest.qWaitForWindowExposed(wgtContent)
    lstTold: list[bool] = []
    objWatcher = Watcher(wgtContent.windowHandle(), lstTold.append)
    objScreen = QTest.createTouchDevice()
    QTest.touchEvent(wgtContent.windowHandle(), objScreen).press(0, QPoint(100, 100)).commit()
    QTest.qWait(120)
    assert lstTold == [], "a button must not change size under a finger"
    QTest.touchEvent(wgtContent.windowHandle(), objScreen).release(0, QPoint(100, 100)).commit()
    spin(lambda: lstTold)
    assert lstTold == [True]
    monkeypatch.setattr(objWatcher.objHabit, "QUIET", 0.0)
    for intStep in range(20):
        posAt = QPointF(20 + intStep * 10, 50)
        objNothing = Qt.MouseButton.NoButton
        evtMoved = QMouseEvent(QEvent.Type.MouseMove, posAt, posAt, objNothing, objNothing, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(wgtContent.windowHandle(), evtMoved)
    # A busy computer can take longer than any fixed time.
    spin(lambda: len(lstTold) > 1)
    assert lstTold == [True, False]
    wgtContent.close()
