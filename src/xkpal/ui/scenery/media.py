"""Your own picture, moving picture or video as a background.

All three give their newest frame, so the stage does not have to know which one it shows. The part of Qt that plays videos
is only loaded when a video was chosen.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from PySide6.QtCore import QObject, QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QImage, QImageReader, QMovie, QPainter, QPixmap

from ...core.skin import FILMS

logApp = logging.getLogger(__name__)

# No side of a picture is kept longer than this. A photo from a camera has more than any screen can show.
LONGEST = 2560
NO_PLAYER = "This computer can not play the video. The landscape is shown instead."


class Media(QObject):
    """Something that has a newest frame."""

    sigFrame = Signal()
    sigTrouble = Signal()

    def __init__(self, objParent: QObject | None = None) -> None:
        """Starts without a frame."""
        super().__init__(objParent)
        self.strTrouble = ""
        # The reason in the words of the computer, for the log.
        self.strReason = ""
        self.pixFrame = QPixmap()

    @property
    def moves(self) -> bool:
        """Says if there will be another frame."""
        return False

    def play(self, _blnOn: bool) -> None:
        """Goes on, or rests while nobody looks."""

    def end(self) -> None:
        """Lets go of the file."""

    def paint(self, pntCanvas: QPainter, recArea: QRectF, posMove: QPointF) -> None:
        """Fills the area with the newest frame. What does not fit is cut off at the sides."""
        if self.pixFrame.isNull():
            return
        dblScale = max(recArea.width() / self.pixFrame.width(), recArea.height() / self.pixFrame.height())
        dblWide, dblHigh = self.pixFrame.width() * dblScale, self.pixFrame.height() * dblScale
        posCorner = recArea.center() - QPointF(dblWide / 2, dblHigh / 2) + posMove
        pntCanvas.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        recWhole = QRectF(posCorner.x(), posCorner.y(), dblWide, dblHigh)
        pntCanvas.drawPixmap(recWhole, self.pixFrame, QRectF(self.pixFrame.rect()))


class Still(Media):
    """A picture that stands still."""

    def __init__(self, pthFile: Path, objParent: QObject | None = None) -> None:
        """Reads it once, no larger than a screen."""
        super().__init__(objParent)
        objReader = QImageReader(str(pthFile))
        objReader.setAutoTransform(True)
        sizWhole = objReader.size()
        if sizWhole.isValid() and max(sizWhole.width(), sizWhole.height()) > LONGEST:
            objReader.setScaledSize(sizWhole.scaled(LONGEST, LONGEST, Qt.AspectRatioMode.KeepAspectRatio))
        self.pixFrame = QPixmap.fromImage(objReader.read())
        if self.pixFrame.isNull():
            self.strTrouble = "The picture could not be read. The landscape is shown instead."


class Strip(Media):
    """A moving picture, such as a GIF."""

    def __init__(self, pthFile: Path, objParent: QObject | None = None) -> None:
        """Opens it at its first frame."""
        super().__init__(objParent)
        self._objMovie = QMovie(str(pthFile), parent=self)
        self._objMovie.frameChanged.connect(self._new)
        self._objMovie.jumpToFrame(0)
        self._new()
        if self.pixFrame.isNull():
            self.strTrouble = "The picture could not be read. The landscape is shown instead."

    @property
    def moves(self) -> bool:
        """Says if it has more than one frame."""
        return self._objMovie.frameCount() != 1

    def play(self, blnOn: bool) -> None:
        """Goes on, or stops at this frame."""
        if self._objMovie.state() is QMovie.MovieState.NotRunning:
            if blnOn:
                self._objMovie.start()
        else:
            self._objMovie.setPaused(not blnOn)

    def end(self) -> None:
        """Closes the file."""
        self._objMovie.stop()

    def _new(self) -> None:
        """Another frame is there."""
        self.pixFrame = self._objMovie.currentPixmap()
        self.sigFrame.emit()


class Film(Media):
    """A video, without its sound and over and over again."""

    # Frames a second that are really shown. A background needs no more, and each one costs work.
    MOST = 24

    def __init__(self, pthFile: Path, objParent: QObject | None = None) -> None:
        """Loads the player and starts."""
        super().__init__(objParent)
        self._objPlayer = None
        self._dblLast = 0.0
        try:
            from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
        except ImportError as excError:
            self.strTrouble, self.strReason = NO_PLAYER, str(excError)
            logApp.warning("No player for videos: %s", excError)
            return
        self._objSink = QVideoSink(self)
        self._objSink.videoFrameChanged.connect(self._new)
        self._objPlayer = QMediaPlayer(self)
        self._objPlayer.setVideoSink(self._objSink)
        self._objPlayer.setLoops(QMediaPlayer.Loops.Infinite)
        self._objPlayer.errorOccurred.connect(self._failed)
        self._objPlayer.setSource(QUrl.fromLocalFile(str(pthFile)))

    @property
    def moves(self) -> bool:
        """A video always does."""
        return self._objPlayer is not None and not self.strTrouble

    def play(self, blnOn: bool) -> None:
        """Goes on, or rests at this frame."""
        if self._objPlayer is not None:
            self._objPlayer.play() if blnOn or self.pixFrame.isNull() else self._objPlayer.pause()

    def end(self) -> None:
        """Closes the file, which Windows would keep locked otherwise."""
        if self._objPlayer is not None:
            self._objPlayer.stop()
            self._objPlayer.setSource(QUrl())

    def _failed(self, _varCode: object, strReason: str) -> None:
        """The video can not be played."""
        self.strTrouble, self.strReason = NO_PLAYER, strReason
        logApp.warning("The video does not play: %s", strReason)
        self.sigTrouble.emit()

    def _new(self, objFrame: object) -> None:
        """Takes over a frame, unless the last one was a moment ago."""
        dblNow = time.monotonic()
        if dblNow - self._dblLast < 1 / (self.MOST + 6):
            return
        imgFrame: QImage = objFrame.toImage()
        if imgFrame.isNull():
            return
        self._dblLast = dblNow
        if max(imgFrame.width(), imgFrame.height()) > LONGEST:
            imgFrame = imgFrame.scaled(LONGEST, LONGEST, Qt.AspectRatioMode.KeepAspectRatio)
        self.pixFrame = QPixmap.fromImage(imgFrame)
        self.sigFrame.emit()


def load(pthFile: Path, objParent: QObject | None = None) -> Media:
    """Opens a background file with the right player."""
    if pthFile.suffix.lower() in FILMS:
        return Film(pthFile, objParent)
    if QImageReader(str(pthFile)).supportsAnimation():
        return Strip(pthFile, objParent)
    return Still(pthFile, objParent)
