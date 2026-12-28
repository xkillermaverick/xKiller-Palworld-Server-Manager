"""The cards that show mods from a website: a picture, a name, and what people think of it."""

from __future__ import annotations

import logging
from collections import OrderedDict
from collections.abc import Callable, Sequence

from PySide6.QtCore import QObject, QPointF, QRectF, QRunnable, QSize, Qt, QThreadPool, Signal
from PySide6.QtGui import (
    QFontMetricsF,
    QImage,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
    QTextLayout,
    QTextOption,
)
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QWidget

from ..core import text
from ..core.download import DownloadError, fetch_bytes
from ..core.language import shown
from ..core.modstore.goods import Found
from ..core.modstore.judge import Fit
from . import theme
from .focus import framed
from .widgets import corner, paint_card

logApp = logging.getLogger(__name__)

GAP = 14
NARROW = 236  # A card is never narrower than this. The rest of the width is shared by all cards in a row.
WORDS = 132  # Pixels under the picture, for the words.
_MOST_BYTES = 12 * 1024 * 1024  # How much of the pictures is kept, packed as they came.
_MOST_PIXELS = 24_000_000  # A picture larger than this is not opened.


def _open(bytPicture: bytes) -> QImage:
    """Opens a picture and makes it no larger than a page needs. Returns an empty one when it cannot be read."""
    imgPicture = QImage.fromData(bytPicture)
    if imgPicture.isNull() or imgPicture.width() * imgPicture.height() > _MOST_PIXELS:
        return QImage()
    if imgPicture.width() > 800:
        imgPicture = imgPicture.scaledToWidth(800, Qt.TransformationMode.SmoothTransformation)
    return imgPicture


class _Fetch(QRunnable):
    """Gets one picture in a spare thread."""

    def __init__(self, objPictures: Pictures, strAddress: str) -> None:
        """Remembers which one."""
        super().__init__()
        self.objPictures, self.strAddress = objPictures, strAddress

    def run(self) -> None:
        """Gets it. A card without a picture is no reason to bother anybody."""
        try:
            bytPicture = fetch_bytes(self.strAddress, dblTimeout=15)
        except DownloadError as excError:
            logApp.debug("No picture from %s: %s", self.strAddress, excError)
            bytPicture = b""
        self.objPictures.sigArrived.emit(self.strAddress, bytPicture, _open(bytPicture))


class Pictures(QObject):
    """Fetches the pictures of mods, a few at once, and keeps the last ones in memory only."""

    sigArrived = Signal(str, bytes, QImage)

    def __init__(self, wgtParent: QObject) -> None:
        """Prepares threads of its own, so that pictures never hold up other work."""
        super().__init__(wgtParent)
        self._objPool = QThreadPool(self)
        self._objPool.setMaxThreadCount(4)
        self._objPool.setExpiryTimeout(5000)
        self._dicKept: OrderedDict[str, bytes] = OrderedDict()
        self._dicWaiting: dict[str, list[Callable[[QImage], None]]] = {}
        self.sigArrived.connect(self._arrived)

    def want(self, strAddress: str, fncShow: Callable[[QImage], None]) -> None:
        """Hands over a picture now, or once it is here."""
        if not strAddress.lower().startswith("https://"):
            return
        if strAddress in self._dicKept:
            self._dicKept.move_to_end(strAddress)
            fncShow(_open(self._dicKept[strAddress]))
        elif strAddress in self._dicWaiting:
            self._dicWaiting[strAddress].append(fncShow)
        else:
            self._dicWaiting[strAddress] = [fncShow]
            self._objPool.start(_Fetch(self, strAddress))

    def forget(self) -> None:
        """Leaves out what is still waiting, because the page shows something else now."""
        self._objPool.clear()
        self._dicWaiting.clear()

    def close(self) -> None:
        """Waits for the pictures on their way, so that none arrives at a window that is gone."""
        self.forget()
        self._objPool.waitForDone(2000)

    def _arrived(self, strAddress: str, bytPicture: bytes, imgPicture: QImage) -> None:
        """Keeps a picture, and gives it to every card that asked."""
        if bytPicture:
            self._dicKept[strAddress] = bytPicture
            while sum(map(len, self._dicKept.values())) > _MOST_BYTES:
                self._dicKept.popitem(last=False)
        for fncShow in self._dicWaiting.pop(strAddress, ()):
            try:
                fncShow(imgPicture)
            except RuntimeError:
                logApp.debug("A picture arrived after its card was gone")


def paint_picture(pntCanvas: QPainter, recBox: QRectF, imgPicture: QImage) -> None:
    """Fills a box with a picture. A square one is shown whole, on a ground in its own color."""
    if imgPicture.isNull():
        pntCanvas.fillRect(recBox, theme.color("raised"))
        dblSize = min(34.0, recBox.height() / 2)
        pixMark = theme.icon("puzzle", "faint", round(dblSize), pntCanvas.device().devicePixelRatioF())
        pntCanvas.drawPixmap(recBox.center() - QPointF(dblSize / 2, dblSize / 2), pixMark)
        return
    pntCanvas.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    dblShape = imgPicture.width() / max(1, imgPicture.height())
    dblBox = recBox.width() / recBox.height()
    if dblShape < 1.25 <= dblBox:
        clrGround = imgPicture.scaled(1, 1, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        pntCanvas.fillRect(recBox, clrGround.pixelColor(0, 0).darker(150))
        dblHigh = recBox.height() * 0.82
        dblWide = dblHigh * dblShape
        recWhole = QRectF(recBox.center().x() - dblWide / 2, recBox.center().y() - dblHigh / 2, dblWide, dblHigh)
        pntCanvas.drawImage(recWhole, imgPicture)
        return
    if dblShape > dblBox:
        dblWide = imgPicture.height() * dblBox
        recPart = QRectF((imgPicture.width() - dblWide) / 2, 0, dblWide, imgPicture.height())
    else:
        dblHigh = imgPicture.width() / dblBox
        recPart = QRectF(0, (imgPicture.height() - dblHigh) / 2, imgPicture.width(), dblHigh)
    pntCanvas.drawImage(recBox, imgPicture, recPart)


def paint_lines(pntCanvas: QPainter, recBox: QRectF, strText: str, intMost: int) -> None:
    """Writes a text on a few lines, with dots where it had to be cut."""
    layText = QTextLayout(" ".join(strText.split()), pntCanvas.font())
    layText.setTextOption(QTextOption(Qt.AlignmentFlag.AlignLeft))
    objMetrics = QFontMetricsF(pntCanvas.font())
    layText.beginLayout()
    lstLines = []
    while len(lstLines) <= intMost and (objLine := layText.createLine()).isValid():
        objLine.setLineWidth(recBox.width())
        lstLines.append((objLine.textStart(), objLine.textLength()))
    layText.endLayout()
    for intLine, (intStart, intLong) in enumerate(lstLines[:intMost]):
        strLine = layText.text()[intStart : intStart + intLong]
        if intLine == intMost - 1 and len(lstLines) > intMost:
            strLine = objMetrics.elidedText(layText.text()[intStart:], Qt.TextElideMode.ElideRight, recBox.width())
        pntCanvas.drawText(
            QPointF(recBox.x(), recBox.y() + objMetrics.ascent() + intLine * (objMetrics.height() + 1)), strLine
        )


FITS = {Fit.SERVER: ("Server", "good"), Fit.PLAYER: ("Players' own PC", "warn"), Fit.OTHER: ("Not a mod", "warn")}


class ModCard(QAbstractButton):
    """One mod. The whole card can be pressed."""

    def __init__(self, objFound: Found, blnHave: bool, fncOpen: Callable[[Found], None]) -> None:
        """Shows the words at once. The picture comes when it is here."""
        super().__init__()
        self.objFound, self.blnHave = objFound, blnHave
        self._imgPicture = QImage()
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        strAuthor = f" by {objFound.strAuthor}" if objFound.strAuthor else ""
        self.setAccessibleName(shown(f"{objFound.strName}{strAuthor}"))
        lstMore = [
            "Installed" if blnHave else FITS.get(objFound.enmFit, ("", ""))[0],
            text.count(objFound.intLikes, "like"),
            text.count(objFound.intDownloads, "download"),
        ]
        self.setAccessibleDescription(shown(f"{objFound.strSummary} {', '.join(filter(None, lstMore))}"))
        self.clicked.connect(lambda: fncOpen(objFound))

    def show_picture(self, imgPicture: QImage) -> None:
        """The picture is here."""
        self._imgPicture = imgPicture
        self.update()

    def mark(self, blnHave: bool) -> None:
        """Says if the mod is on the server."""
        if blnHave != self.blnHave:
            self.blnHave = blnHave
            self.update()

    def sizeHint(self) -> QSize:
        """Its grid decides about the size."""
        return QSize(NARROW, NARROW * 9 // 16 + WORDS)

    def _paint_counts(self, pntCanvas: QPainter, recLine: QRectF) -> None:
        """Paints how many people like it and got it, and who it is for."""
        fntSmall = theme.body_font(12.5, theme.QFont.Weight.Medium)
        pntCanvas.setFont(fntSmall)
        objMetrics = QFontMetricsF(fntSmall)
        dblAt = recLine.x()
        for strIcon, intCount in (("heart", self.objFound.intLikes), ("download", self.objFound.intDownloads)):
            pixMark = theme.icon(strIcon, "soft", 13, self.devicePixelRatioF())
            pntCanvas.drawPixmap(QPointF(dblAt, recLine.y() + 2), pixMark)
            strCount = text.short(intCount)
            pntCanvas.setPen(theme.color("soft"))
            pntCanvas.drawText(QPointF(dblAt + 17, recLine.y() + objMetrics.ascent()), strCount)
            dblAt += 17 + objMetrics.horizontalAdvance(strCount) + 12
        strWord, strShade = ("Installed", "ink") if self.blnHave else FITS.get(self.objFound.enmFit, ("", "soft"))
        dblRoom = recLine.right() - dblAt
        pntCanvas.setPen(theme.color(strShade))
        strWord = objMetrics.elidedText(shown(strWord), Qt.TextElideMode.ElideRight, dblRoom)
        pntCanvas.drawText(
            QPointF(recLine.right() - objMetrics.horizontalAdvance(strWord), recLine.y() + objMetrics.ascent()),
            strWord,
        )

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the card with everything on it."""
        pntCanvas = paint_card(self, None, "raised" if self.underMouse() or self.isDown() else "panel")
        recCard = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        dblPicture = recCard.width() * 9 / 16
        shpCard = QPainterPath()
        shpCard.addRoundedRect(recCard, corner() - 1, corner() - 1)
        pntCanvas.save()
        pntCanvas.setClipPath(shpCard)
        paint_picture(pntCanvas, QRectF(recCard.x(), recCard.y(), recCard.width(), dblPicture), self._imgPicture)
        pntCanvas.restore()
        recWords = recCard.adjusted(13, dblPicture + 10, -13, -10)
        fntName = theme.body_font(15, theme.QFont.Weight.DemiBold)
        pntCanvas.setFont(fntName)
        pntCanvas.setPen(theme.color("text"))
        paint_lines(pntCanvas, recWords, self.objFound.strName, 1)
        pntCanvas.setFont(theme.body_font(12.5))
        pntCanvas.setPen(theme.color("soft"))
        strBy = " · ".join(filter(None, (self.objFound.strAuthor, self.objFound.strCategory)))
        paint_lines(pntCanvas, recWords.adjusted(0, 21, 0, 0), strBy, 1)
        pntCanvas.setFont(theme.body_font(13))
        pntCanvas.setPen(theme.color("text", 215))
        paint_lines(pntCanvas, recWords.adjusted(0, 43, 0, 0), self.objFound.strSummary, 2)
        self._paint_counts(pntCanvas, QRectF(recWords.x(), recWords.bottom() - 17, recWords.width(), 17))
        if framed(self):
            pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
            pntCanvas.setPen(QPen(theme.color("ink"), 2))
            pntCanvas.drawRoundedRect(recCard, corner() - 1, corner() - 1)


class CardGrid(QWidget):
    """Cards in as many columns as fit, all equally wide."""

    def __init__(self) -> None:
        """Starts empty."""
        super().__init__()
        objRule = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        objRule.setHeightForWidth(True)
        self.setSizePolicy(objRule)
        self.lstCards: list[ModCard] = []

    def show_cards(self, lstCards: Sequence[ModCard], *, blnMore: bool = False) -> None:
        """Shows other cards, or adds some behind the ones that are there."""
        if not blnMore:
            for wgtCard in self.lstCards:
                wgtCard.setParent(None)
                wgtCard.deleteLater()
            self.lstCards = []
        for wgtCard in lstCards:
            wgtCard.setParent(self)
            wgtCard.show()
        self.lstCards += lstCards
        self._place()
        self.updateGeometry()

    def _measure(self, intWidth: int) -> tuple[int, float, int]:
        """How many columns there are at a width, how wide each is, and how high a card is."""
        intColumns = max(1, (intWidth + GAP) // (NARROW + GAP))
        dblWide = (intWidth - GAP * (intColumns - 1)) / intColumns
        return intColumns, dblWide, round(dblWide * 9 / 16) + WORDS

    def _place(self) -> None:
        """Puts every card in its place."""
        intColumns, dblWide, intHigh = self._measure(self.width())
        for intIndex, wgtCard in enumerate(self.lstCards):
            intRow, intColumn = divmod(intIndex, intColumns)
            intLeft = round(intColumn * (dblWide + GAP))
            wgtCard.setGeometry(intLeft, intRow * (intHigh + GAP), round(dblWide), intHigh)

    def hasHeightForWidth(self) -> bool:
        """More columns make it lower."""
        return True

    def heightForWidth(self, intWidth: int) -> int:
        """The height of all rows at a width."""
        if not self.lstCards:
            return 0
        intColumns, _dblWide, intHigh = self._measure(intWidth)
        intRows = -(-len(self.lstCards) // intColumns)
        return intRows * intHigh + (intRows - 1) * GAP

    def sizeHint(self) -> QSize:
        """As high as it is at its width now."""
        intWidth = max(self.width(), NARROW)
        return QSize(intWidth, self.heightForWidth(intWidth))

    def minimumSizeHint(self) -> QSize:
        """One column is the least."""
        return QSize(NARROW, 0)

    def resizeEvent(self, _evtQt: QResizeEvent) -> None:
        """Puts the cards in their new places."""
        self._place()


class Picture(QWidget):
    """One large picture with round corners."""

    def __init__(self, intWide: int) -> None:
        """Starts without a picture, and as wide as asked."""
        super().__init__()
        self.setFixedSize(intWide, intWide * 9 // 16)
        self._imgPicture = QImage()

    def show_picture(self, imgPicture: QImage) -> None:
        """The picture is here."""
        self._imgPicture = imgPicture
        self.update()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints it."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        shpBox = QPainterPath()
        shpBox.addRoundedRect(QRectF(self.rect()), corner(), corner())
        pntCanvas.setClipPath(shpBox)
        paint_picture(pntCanvas, QRectF(self.rect()), self._imgPicture)
