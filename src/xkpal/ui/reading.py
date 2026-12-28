"""Long texts to read inside the app: the user agreement and the page about privacy."""

from __future__ import annotations

from PySide6.QtGui import QFont, QTextBlockFormat, QTextCursor, QTextFormat, QTextFrameFormat, QTextTable
from PySide6.QtWidgets import QTextBrowser, QWidget

from ..core import agreement
from ..core.language import shown
from . import theme
from .links import go
from .widgets import Ask

NAMES = {agreement.TERMS: "User agreement", agreement.PRIVACY: "Privacy"}
# The page of the agreement has its own heading, so the one in the text would only repeat it.
_HEADING = "# "


class Reading(QTextBrowser):
    """One of the two texts, with its headings, lists and tables."""

    def __init__(self, strFile: str) -> None:
        """Reads the text from the app's own files. Nothing in it comes from the internet."""
        super().__init__()
        self.setAccessibleName(shown(NAMES[strFile]))
        self.setOpenLinks(False)
        self.anchorClicked.connect(lambda objAddress: go(objAddress.toString()))
        strText = agreement.read(strFile)
        if strText.startswith(_HEADING):
            strText = strText.partition("\n")[2].lstrip()
        self.setMarkdown(strText)
        self._set_out()
        self.moveCursor(QTextCursor.MoveOperation.Start)

    def _set_out(self) -> None:
        """Gives the lines, headings and tables room, in the sizes the rest of the app has."""
        objText = self.document()
        objText.setDocumentMargin(10)
        intSize = self.font().pixelSize() if self.font().pixelSize() > 0 else 14
        objCursor = QTextCursor(objText)
        objBlock = objText.begin()
        while objBlock.isValid():
            objCursor.setPosition(objBlock.position())
            objShape = objBlock.blockFormat()
            intLevel = objShape.headingLevel()
            objShape.setBottomMargin(3 if objBlock.textList() else 9)
            objShape.setLineHeight(135, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            if intLevel:
                objShape.setTopMargin(16)
                objShape.setBottomMargin(4)
                objCursor.select(QTextCursor.SelectionType.BlockUnderCursor)
                objLetters = objCursor.charFormat()
                objLetters.clearProperty(QTextFormat.Property.FontSizeAdjustment)
                objLetters.setProperty(QTextFormat.Property.FontPixelSize, intSize + 2)
                objLetters.setFontWeight(QFont.Weight.DemiBold)
                objCursor.mergeCharFormat(objLetters)
                objCursor.setPosition(objBlock.position())
            objCursor.setBlockFormat(objShape)
            objBlock = objBlock.next()
        for objPart in objText.rootFrame().childFrames():
            if isinstance(objPart, QTextTable):
                objFrame = objPart.format()
                objFrame.setBorderStyle(QTextFrameFormat.BorderStyle.BorderStyle_Solid)
                objFrame.setBorderBrush(theme.color("line"))
                objFrame.setBorderCollapse(True)
                objFrame.setBorder(1)
                objFrame.setCellPadding(7)
                objFrame.setTopMargin(6)
                objFrame.setBottomMargin(10)
                objPart.setFormat(objFrame)


class Paper(Ask):
    """One of the texts in a window of its own, to look something up."""

    def __init__(self, wgtParent: QWidget, strFile: str) -> None:
        """Shows the text and a button to close it."""
        super().__init__(wgtParent, NAMES[strFile], "", "Close")
        self.btnBack.hide()
        wgtText = Reading(strFile)
        wgtText.setMinimumSize(640, 460)
        self.layFields.addWidget(wgtText)
