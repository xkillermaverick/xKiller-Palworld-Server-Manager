"""Notices whether you are using a finger or a mouse, so the controls can be the right size.

Touch screens say so themselves. A phone that controls this computer from afar often does not: its taps arrive as mouse
clicks. Those are recognized by how they move. A mouse travels to what it clicks, while a finger just lands on it.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtGui import QInputDevice, QMouseEvent, QPointerEvent, QWindow

TOUCH, MOUSE = "touch", "mouse"


class Habit:
    """Works out what is in use from what is pressed and moved. Knows nothing about windows."""

    # A tap that lands this far from the last one, with hardly any movement between them.
    LEAP = 140
    FEW_MOVES = 2
    LANDINGS = 3
    # This much steady movement with nothing pressed can only be a mouse.
    TRAVEL = 90
    TRAVEL_MOVES = 6
    # Computers follow a touch with a mouse movement of their own. It is not a mouse.
    QUIET = 0.8

    def __init__(self) -> None:
        self.using = MOUSE
        self._touched = -math.inf
        self._at: tuple[float, float] | None = None
        self._landed: tuple[float, float] | None = None
        self._forget_travel()
        self._landings = 0
        self._moves = 0

    def _forget_travel(self) -> None:
        self._travel, self._steps = 0.0, 0

    def touched(self, now: float) -> None:
        self._touched = now
        self._forget_travel()
        self.using = TOUCH

    def moved(self, x: float, y: float, pressed: bool, now: float) -> None:
        if now - self._touched < self.QUIET:
            return
        last, self._at = self._at, (x, y)
        self._moves += 1
        if last is None or pressed:
            return
        step = math.dist(last, (x, y))
        if step > self.LEAP:
            self._forget_travel()
            return
        self._travel += step
        self._steps += 1
        if self._travel >= self.TRAVEL and self._steps >= self.TRAVEL_MOVES:
            self._landings = 0
            self.using = MOUSE

    def pressed(self, x: float, y: float, now: float) -> None:
        if now - self._touched < self.QUIET:
            return
        last, self._landed = self._landed, (x, y)
        if last is not None and self._moves > self.FEW_MOVES:
            self._landings = 0
        elif last is not None and math.dist(last, (x, y)) > self.LEAP:
            self._landings += 1
            if self._landings >= self.LANDINGS:
                self.using = TOUCH
        self._at = (x, y)
        self._moves = 0
        self._forget_travel()

    def scrolled(self, now: float) -> None:
        if now - self._touched >= self.QUIET:
            self.using = MOUSE


class Watcher(QObject):
    """Listens to one window and says when you change between touch and mouse."""

    def __init__(self, window: QWindow, changed: Callable[[bool], None]) -> None:
        super().__init__(window)
        self.habit = Habit()
        self._told = self.habit.using
        self._changed = changed
        # Nothing changes size while it is being pressed, or the button under your finger would move away.
        self._later = QTimer(self, singleShot=True, interval=60)
        self._later.timeout.connect(self._tell)
        window.installEventFilter(self)

    def eventFilter(self, _window: QObject, event: QEvent) -> bool:
        kind = event.type()
        now = time.monotonic()
        if kind in (QEvent.Type.TouchBegin, QEvent.Type.TouchEnd, QEvent.Type.TouchCancel):
            if isinstance(event, QPointerEvent) and event.device().type() == QInputDevice.DeviceType.TouchScreen:
                self.habit.touched(now)
                self._settle(kind != QEvent.Type.TouchBegin)
        elif isinstance(event, QMouseEvent):
            if event.device().type() == QInputDevice.DeviceType.TouchScreen:
                return False
            place, held = event.position(), event.buttons().value != 0
            if kind == QEvent.Type.MouseMove:
                self.habit.moved(place.x(), place.y(), held, now)
            elif kind == QEvent.Type.MouseButtonPress:
                self.habit.pressed(place.x(), place.y(), now)
            self._settle(not held)
        elif kind == QEvent.Type.Wheel:
            self.habit.scrolled(now)
            self._settle(True)
        return False

    def _settle(self, released: bool) -> None:
        if not released:
            self._later.stop()
        elif self.habit.using != self._told and not self._later.isActive():
            self._later.start()

    def _tell(self) -> None:
        if self.habit.using != self._told:
            self._told = self.habit.using
            self._changed(self._told == TOUCH)
