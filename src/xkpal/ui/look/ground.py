"""The tab for the background: a landscape or a picture or video of the user's own, and how much of it there is."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QFileDialog, QVBoxLayout, QWidget

from ...core import skin
from ...core.language import shown
from ...core.skin import FILMS
from .. import theme
from ..widgets import Line, button, clear
from .controls import LookForm
from .desk import Desk
from .pictures import Gallery, paint_scene

_KINDS = "*.png *.jpg *.jpeg *.webp *.gif *.avif *.mp4 *.webm"


def paint_file(pntCanvas: QPainter, recBox: QRectF, pthFile: Path | None) -> None:
    """The middle of a picture as large as fits, or a sign for a video and for nothing at all."""
    blnFilm = pthFile is not None and pthFile.suffix.lower() in FILMS
    pixFile = QPixmap(str(pthFile)) if pthFile is not None and not blnFilm else QPixmap()
    if pixFile.isNull():
        pntCanvas.fillRect(recBox, theme.color("raised"))
        recTile = QRectF(recBox.center().x() - 15, recBox.center().y() - 15, 30, 30)
        theme.draw_tile(pntCanvas, recTile, "video" if blnFilm else "image", "purple" if blnFilm else "blue")
        return
    sizPart = recBox.size().scaled(QSizeF(pixFile.size()), Qt.AspectRatioMode.KeepAspectRatio)
    recPart = QRectF(QPointF(0, 0), sizPart)
    recPart.moveCenter(QRectF(pixFile.rect()).center())
    pntCanvas.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    pntCanvas.drawPixmap(recBox, pixFile, recPart)


class Ground(LookForm):
    """What is behind everything."""

    def __init__(self, objDesk: Desk) -> None:
        """Builds the rows."""
        super().__init__(objDesk)
        wgtHolder = QWidget()
        self.layScenes = QVBoxLayout(wgtHolder)
        self.layScenes.setContentsMargins(0, 0, 0, 0)
        self.add(Line("Landscape", "", wgtHolder, blnStacked=True))
        self.btnChoose = button("Choose picture or video", self._ask)
        self.add_row(self.btnChoose, 1)
        objDesk.frmWindow.objPlayer.sigWorking.connect(self._working)
        self._working(objDesk.frmWindow.objPlayer.blnWorking)
        self._tupSeen: tuple[object, ...] = ()
        self.follows(self._show_scenes)
        self.segments("background.place")
        self.toggle("background.motion", "Clouds, snow and stars.")
        self.toggle("background.depth", "It follows the mouse a little.")
        self.slide("background.dim", " %")
        self.slide("background.blur")

    def _show_scenes(self) -> None:
        """Every landscape, the one of the theme when it has one, and the user's own picture."""
        objFile, strOwn = self.objDesk.file, self.objDesk.options.strPicture
        blnTheme = objFile is not None and (objFile.pthMedia is not None or "background.scene" in objFile.dicSkin)
        tupSeen = (blnTheme and objFile is not None and objFile.strId, strOwn)
        if tupSeen != self._tupSeen or not self.layScenes.count():
            self._tupSeen = tupSeen
            clear(self.layScenes)
            lstScenes = [(strKey, strName, paint_scene) for strKey, strName in skin.SCENES.items()]
            if blnTheme and objFile is not None:
                pthMedia, strScene = objFile.pthMedia, objFile.dicSkin.get("background.scene", "hills")

                def paint(pntCanvas: QPainter, recBox: QRectF, _strKey: str) -> None:
                    """What the theme brings: its own picture, or one of the landscapes."""
                    if pthMedia is not None:
                        paint_file(pntCanvas, recBox, pthMedia)
                    else:
                        paint_scene(pntCanvas, recBox, strScene)

                lstScenes.insert(0, (skin.FROM_THEME, objFile.strName, paint))
            pthOwn = Path(strOwn) if strOwn else None
            if pthOwn is not None:
                strWords = "Your video" if pthOwn.suffix.lower() in FILMS else "Your picture"
                lstScenes.append((skin.OWN, strWords, lambda pntOne, recBox, _strKey: paint_file(pntOne, recBox, pthOwn)))
            self.wgtScenes = Gallery("Landscape", lstScenes, "", self._scene)
            self.layScenes.addWidget(self.wgtScenes)
        self.wgtScenes.choose(self.objDesk.options.strLandscape)

    def _scene(self, strScene: str) -> None:
        """Uses another landscape, or the picture that was chosen before."""
        self.objDesk.change("scene", strLandscape=strScene)
        strOwn = self.objDesk.options.strPicture
        if strScene == skin.OWN and Path(strOwn).suffix.lower() in FILMS and self.objDesk.frmWindow.objStage.trouble:
            self.objDesk.frmWindow.objPlayer.offer(self.objDesk.frmWindow.objStage.again)

    def _ask(self) -> None:
        """Lets the user choose a file of their own."""
        strPath, _strKind = QFileDialog.getOpenFileName(
            self.objDesk.frmWindow, shown("Choose picture or video"), "", f"{shown('Pictures and videos')} ({_KINDS})"
        )
        if not strPath:
            return
        pthFile = Path(strPath)
        if pthFile.suffix.lower() in FILMS:
            self.objDesk.frmWindow.objPlayer.offer(lambda: self.objDesk.take_picture(pthFile))
        else:
            self.objDesk.take_picture(pthFile)

    def _working(self, blnNow: bool) -> None:
        """While the player is on its way, the button says so."""
        self.btnChoose.setEnabled(not blnNow)
        self.btnChoose.setText(shown("Getting the video player" if blnNow else "Choose picture or video"))


class Through(LookForm):
    """How much of the background shines through. It only matters when that is behind the whole window."""

    def __init__(self, objDesk: Desk) -> None:
        """Builds the sliders."""
        super().__init__(objDesk, "See-through")
        for strKey in ("see_through.cards", "see_through.side", "see_through.boxes", "see_through.buttons"):
            self.slide(strKey, " %")
        objDesk.sigChanged.connect(self._matter)
        self._matter()

    def _matter(self) -> None:
        """Without anything behind it, nothing can shine through."""
        self.setVisible(self.objDesk.value("background.place") == "window")
