"""The frame around the control that has the keyboard. Only people who use the keyboard see it, as on a Mac or in a browser.

Whoever clicks knows where they clicked. The frame comes with the Tab key and goes with the next click. Fields for text keep
theirs always, because it says where the next letter goes.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QAbstractButton, QApplication, QComboBox, QSlider, QWidget

# What gets its frame from the style sheet, which can only see a property.
_STYLED = (QAbstractButton, QComboBox, QSlider)
_PROPERTY = "keys"


class _Hand:
    """What the user moves around with right now."""

    blnKeys = False
    blnFollows = False


def framed(wgtOne: QWidget) -> bool:
    """Says if a control shows a frame now."""
    return _Hand.blnKeys and wgtOne.hasFocus()


def follow() -> None:
    """Starts to look at how the keyboard gets from one control to the next. Once is enough for all windows."""
    if not _Hand.blnFollows:
        _Hand.blnFollows = True
        QApplication.instance().focusChanged.connect(_moved)


def _moved(_wgtOld: QWidget | None, wgtNew: QWidget | None) -> None:
    """Another control has the keyboard. With a mouse button down it was a click."""
    if QGuiApplication.mouseButtons() != Qt.MouseButton.NoButton:
        _Hand.blnKeys = False
    if isinstance(wgtNew, _STYLED):
        _mark(wgtNew)


def _mark(wgtOne: QWidget) -> None:
    """Tells the style sheet if this control may show its frame."""
    if bool(wgtOne.property(_PROPERTY)) != _Hand.blnKeys:
        wgtOne.setProperty(_PROPERTY, _Hand.blnKeys)
        wgtOne.style().unpolish(wgtOne)
        wgtOne.style().polish(wgtOne)
    wgtOne.update()


class TabKey:
    """For everything that is a window of its own: notices that somebody uses the Tab key."""

    def focusNextPrevChild(self, blnNext: bool) -> bool:
        """Qt asks this for every step with the Tab key."""
        blnBefore, _Hand.blnKeys = _Hand.blnKeys, True
        wgtNow = QApplication.focusWidget()
        blnMoved = super().focusNextPrevChild(blnNext)  # type: ignore[misc]
        if not blnBefore and wgtNow is not None and wgtNow is QApplication.focusWidget() and isinstance(wgtNow, _STYLED):
            _mark(wgtNow)
        return blnMoved
