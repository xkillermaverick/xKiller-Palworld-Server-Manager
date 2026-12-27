"""A row that goes on in a second line when the window is too narrow for it."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QWidget


class Flow(QLayout):
    """Puts things beside each other, and the ones that do not fit any more under them."""

    def __init__(self, wgtHolder: QWidget | None, intGap: int) -> None:
        """Starts empty, with the same gap to the side and below."""
        super().__init__(wgtHolder)
        self._lstItems: list[QLayoutItem] = []
        self.setSpacing(intGap)

    def addItem(self, objItem: QLayoutItem) -> None:
        """Qt gives each new thing to this one."""
        self._lstItems.append(objItem)

    def count(self) -> int:
        """How many things are in it."""
        return len(self._lstItems)

    def itemAt(self, intAt: int) -> QLayoutItem | None:
        """One of them. Qt asks until there is no more."""
        return self._lstItems[intAt] if 0 <= intAt < len(self._lstItems) else None

    def takeAt(self, intAt: int) -> QLayoutItem | None:
        """Gives one of them back."""
        return self._lstItems.pop(intAt) if 0 <= intAt < len(self._lstItems) else None

    def expandingDirections(self) -> Qt.Orientation:
        """It takes no more room than it needs."""
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        """The height depends on how many lines it takes."""
        return True

    def heightForWidth(self, intWidth: int) -> int:
        """The height for this width."""
        return self._place(QRect(0, 0, intWidth, 0), blnMove=False)

    def setGeometry(self, recRoom: QRect) -> None:
        """Puts everything in its place."""
        super().setGeometry(recRoom)
        self._place(recRoom, blnMove=True)

    def sizeHint(self) -> QSize:
        """All of it in one line, when there is room."""
        recEdge = self.contentsMargins()
        intWide = sum(objItem.sizeHint().width() for objItem in self._lstItems)
        intWide += self.spacing() * max(0, len(self._lstItems) - 1)
        return QSize(intWide + recEdge.left() + recEdge.right(), self.minimumSize().height())

    def minimumSize(self) -> QSize:
        """The largest single thing has to fit."""
        recEdge = self.contentsMargins()
        sizMost = QSize(0, 0)
        for objItem in self._lstItems:
            sizMost = sizMost.expandedTo(objItem.sizeHint())
        return sizMost + QSize(recEdge.left() + recEdge.right(), recEdge.top() + recEdge.bottom())

    def _place(self, recRoom: QRect, *, blnMove: bool) -> int:
        """Goes through the lines, and says how high they are together."""
        recEdge = self.contentsMargins()
        intLeft, intTop, intLine = recRoom.x() + recEdge.left(), recRoom.y() + recEdge.top(), 0
        intX, intEnd = intLeft, recRoom.right() + 1 - recEdge.right()
        for objItem in self._lstItems:
            sizItem = objItem.sizeHint()
            if intX > intLeft and intX + sizItem.width() > intEnd:
                intX, intTop, intLine = intLeft, intTop + intLine + self.spacing(), 0
            if blnMove:
                objItem.setGeometry(QRect(QPoint(intX, intTop), sizItem))
            intX += sizItem.width() + self.spacing()
            intLine = max(intLine, sizItem.height())
        return intTop + intLine + recEdge.bottom() - recRoom.y()


class Columns(Flow):
    """Two columns, read from top to bottom, or one when the window is too narrow for two."""

    def _place(self, recRoom: QRect, *, blnMove: bool) -> int:
        """Fills the first column, then the second, and says how high they are."""
        recEdge = self.contentsMargins()
        recInside = recRoom.marginsRemoved(recEdge)
        intWidest = max((objItem.sizeHint().width() for objItem in self._lstItems), default=0)
        intColumns = 2 if recInside.width() >= 2 * intWidest + self.spacing() else 1
        intRows = -(-len(self._lstItems) // intColumns)
        intWide = (recInside.width() - self.spacing() * (intColumns - 1)) // intColumns
        intHigh = max((objItem.sizeHint().height() for objItem in self._lstItems), default=0)
        if blnMove:
            for intAt, objItem in enumerate(self._lstItems):
                intColumn, intRow = divmod(intAt, intRows)
                intX = recInside.x() + intColumn * (intWide + self.spacing())
                intY = recInside.y() + intRow * (intHigh + self.spacing())
                objItem.setGeometry(QRect(intX, intY, min(intWide, objItem.sizeHint().width()), intHigh))
        return intRows * (intHigh + self.spacing()) - self.spacing() + recEdge.top() + recEdge.bottom()
