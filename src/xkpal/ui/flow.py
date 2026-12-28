"""A row that goes on in a second line when the window is too narrow for it."""

from __future__ import annotations

from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtWidgets import QLayout, QLayoutItem, QWidget


class Flow(QLayout):
    """Puts things beside each other, and the ones that do not fit any more under them."""

    def __init__(self, wgtHolder: QWidget | None, intGap: int, *, blnMiddle: bool = False) -> None:
        """Starts empty, with the same gap to the side and below. ``blnMiddle`` puts every line in the middle."""
        super().__init__(wgtHolder)
        self._blnMiddle = blnMiddle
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

    def _lines(self, intWide: int) -> list[list[QLayoutItem]]:
        """What stands together on each line."""
        lstLines: list[list[QLayoutItem]] = []
        intUsed = 0
        for objItem in self._lstItems:
            intNext = objItem.sizeHint().width() + self.spacing()
            if not lstLines or intUsed + intNext - self.spacing() > intWide:
                lstLines.append([])
                intUsed = 0
            lstLines[-1].append(objItem)
            intUsed += intNext
        return lstLines

    def _place(self, recRoom: QRect, *, blnMove: bool) -> int:
        """Goes through the lines, and says how high they are together."""
        recEdge = self.contentsMargins()
        recInside = recRoom.marginsRemoved(recEdge)
        intTop = recInside.y()
        for lstLine in self._lines(recInside.width()):
            intWide = sum(objItem.sizeHint().width() for objItem in lstLine) + self.spacing() * (len(lstLine) - 1)
            intX = recInside.x() + (max(0, recInside.width() - intWide) // 2 if self._blnMiddle else 0)
            for objItem in lstLine:
                if blnMove:
                    objItem.setGeometry(QRect(QPoint(intX, intTop), objItem.sizeHint()))
                intX += objItem.sizeHint().width() + self.spacing()
            intTop += max(objItem.sizeHint().height() for objItem in lstLine) + self.spacing()
        return max(0, intTop - self.spacing() - recInside.y()) + recEdge.top() + recEdge.bottom()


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
