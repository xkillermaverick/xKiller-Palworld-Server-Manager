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
        """Starts with the mouse, because every computer can be used with one."""
        self.strUsing = MOUSE
        self._dblTouched = -math.inf
        self._tupAt: tuple[float, float] | None = None
        self._tupLanded: tuple[float, float] | None = None
        self._forget_travel()
        self._intLandings = 0
        self._intMoves = 0

    def _forget_travel(self) -> None:
        """Forgets how far the mouse has moved."""
        self._dblTravel, self._intSteps = 0.0, 0

    def touched(self, dblNow: float) -> None:
        """A real touch: certain, so it counts at once."""
        self._dblTouched = dblNow
        self._forget_travel()
        self.strUsing = TOUCH

    def moved(self, dblX: float, dblY: float, blnPressed: bool, dblNow: float) -> None:
        """The pointer moved without a jump, which only a mouse does."""
        if dblNow - self._dblTouched < self.QUIET:
            return
        tupLast, self._tupAt = self._tupAt, (dblX, dblY)
        self._intMoves += 1
        if tupLast is None or blnPressed:
            return
        dblStep = math.dist(tupLast, (dblX, dblY))
        if dblStep > self.LEAP:
            self._forget_travel()
            return
        self._dblTravel += dblStep
        self._intSteps += 1
        if self._dblTravel >= self.TRAVEL and self._intSteps >= self.TRAVEL_MOVES:
            self._intLandings = 0
            self.strUsing = MOUSE

    def pressed(self, dblX: float, dblY: float, dblNow: float) -> None:
        """A press far from the last one, without a move between them, is likely a finger."""
        if dblNow - self._dblTouched < self.QUIET:
            return
        tupLast, self._tupLanded = self._tupLanded, (dblX, dblY)
        if tupLast is not None and self._intMoves > self.FEW_MOVES:
            self._intLandings = 0
        elif tupLast is not None and math.dist(tupLast, (dblX, dblY)) > self.LEAP:
            self._intLandings += 1
            if self._intLandings >= self.LANDINGS:
                self.strUsing = TOUCH
        self._tupAt = (dblX, dblY)
        self._intMoves = 0
        self._forget_travel()

    def scrolled(self, dblNow: float) -> None:
        """Only a mouse has a wheel."""
        if dblNow - self._dblTouched >= self.QUIET:
            self.strUsing = MOUSE


class Watcher(QObject):
    """Listens to one window and says when you change between touch and mouse."""

    def __init__(self, objWindow: QWindow, fncChanged: Callable[[bool], None]) -> None:
        """Watches one window and tells when the user changes to touch or back."""
        super().__init__(objWindow)
        self.objHabit = Habit()
        self._strTold = self.objHabit.strUsing
        self._fncChanged = fncChanged
        # Nothing changes size while it is being pressed, or the button under your finger would move away.
        self._tmrLater = QTimer(self, singleShot=True, interval=60)
        self._tmrLater.timeout.connect(self._tell)
        objWindow.installEventFilter(self)

    def eventFilter(self, _objWindow: QObject, evtQt: QEvent) -> bool:
        """Looks at every touch and mouse event and lets all of them through."""
        enmKind = evtQt.type()
        dblNow = time.monotonic()
        if enmKind in (QEvent.Type.TouchBegin, QEvent.Type.TouchEnd, QEvent.Type.TouchCancel):
            if isinstance(evtQt, QPointerEvent) and evtQt.device().type() == QInputDevice.DeviceType.TouchScreen:
                self.objHabit.touched(dblNow)
                self._settle(enmKind != QEvent.Type.TouchBegin)
        elif isinstance(evtQt, QMouseEvent):
            if evtQt.device().type() == QInputDevice.DeviceType.TouchScreen:
                return False
            posPlace, blnHeld = evtQt.position(), evtQt.buttons().value != 0
            if enmKind == QEvent.Type.MouseMove:
                self.objHabit.moved(posPlace.x(), posPlace.y(), blnHeld, dblNow)
            elif enmKind == QEvent.Type.MouseButtonPress:
                self.objHabit.pressed(posPlace.x(), posPlace.y(), dblNow)
            self._settle(not blnHeld)
        elif enmKind == QEvent.Type.Wheel:
            self.objHabit.scrolled(dblNow)
            self._settle(True)
        return False

    def _settle(self, blnReleased: bool) -> None:
        """Waits until the finger is off the screen, so that nothing moves under it."""
        if not blnReleased:
            self._tmrLater.stop()
        elif self.objHabit.strUsing != self._strTold and not self._tmrLater.isActive():
            self._tmrLater.start()

    def _tell(self) -> None:
        """Passes on the change once."""
        if self.objHabit.strUsing != self._strTold:
            self._strTold = self.objHabit.strUsing
            self._fncChanged(self._strTold == TOUCH)
