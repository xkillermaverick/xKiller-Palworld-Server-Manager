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

from xkpal.ui.pointer import MOUSE, TOUCH, Habit, Watcher


def travel(habit: Habit, start: tuple[float, float], end: tuple[float, float], now: float, steps: int = 12) -> None:
    for step in range(1, steps + 1):
        share = step / steps
        habit.moved(start[0] + (end[0] - start[0]) * share, start[1] + (end[1] - start[1]) * share, False, now + step / 60)


def test_a_touch_counts_at_once_and_a_mouse_takes_over_again():
    habit = Habit()
    assert habit.using == MOUSE
    habit.touched(10.0)
    assert habit.using == TOUCH
    # The movement a computer makes up right after a touch.
    travel(habit, (0, 0), (300, 0), 10.1)
    assert habit.using == TOUCH
    travel(habit, (300, 0), (0, 0), 12.0)
    assert habit.using == MOUSE


def test_taps_that_arrive_as_clicks_are_recognized():
    habit = Habit()
    for index, place in enumerate([(50, 50), (600, 300), (90, 500), (700, 80)]):
        habit.moved(*place, False, float(index))
        habit.pressed(*place, float(index))
    assert habit.using == TOUCH


def test_a_mouse_is_never_taken_for_a_finger():
    habit = Habit()
    places = [(50, 50), (600, 300), (90, 500), (700, 80), (60, 60), (650, 420)]
    for index, (start, end) in enumerate(itertools.pairwise(places)):
        travel(habit, start, end, float(index), steps=8)
        habit.pressed(*end, index + 0.5)
        assert habit.using == MOUSE


def test_clicking_the_same_place_again_says_nothing():
    habit = Habit()
    for index in range(8):
        habit.pressed(200, 200, float(index))
    assert habit.using == MOUSE


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def test_the_window_is_told_after_the_finger_lifts(app, monkeypatch):
    widget = QWidget()
    widget.resize(400, 300)
    widget.show()
    QTest.qWaitForWindowExposed(widget)
    told: list[bool] = []
    watcher = Watcher(widget.windowHandle(), told.append)
    screen = QTest.createTouchDevice()
    QTest.touchEvent(widget.windowHandle(), screen).press(0, QPoint(100, 100)).commit()
    QTest.qWait(120)
    assert told == [], "a button must not change size under a finger"
    QTest.touchEvent(widget.windowHandle(), screen).release(0, QPoint(100, 100)).commit()
    QTest.qWait(120)
    assert told == [True]
    monkeypatch.setattr(watcher.habit, "QUIET", 0.0)
    for step in range(20):
        at = QPointF(20 + step * 10, 50)
        nothing = Qt.MouseButton.NoButton
        moved = QMouseEvent(QEvent.Type.MouseMove, at, at, nothing, nothing, Qt.KeyboardModifier.NoModifier)
        QApplication.sendEvent(widget.windowHandle(), moved)
    QTest.qWait(120)
    assert told == [True, False]
    widget.close()
