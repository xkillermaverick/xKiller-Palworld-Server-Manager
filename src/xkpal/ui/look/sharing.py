"""A whole look in one file: opening one after a look at what is in it, and saving the one of now."""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QCheckBox, QDialog, QFileDialog, QWidget

from ...core import lookfile, themefile
from ...core.airlock import gate
from ...core.language import shown
from .. import theme
from ..widgets import Ask, label
from .ground import paint_file
from .pictures import paint_look, paint_scene

if TYPE_CHECKING:
    from .desk import Desk


class Preview(QWidget):
    """What a look will be like: its background, with its colors in front of it."""

    def __init__(self, objTheme: themefile.ThemeFile) -> None:
        """Remembers the look."""
        super().__init__()
        self._objTheme = objTheme
        self.setFixedHeight(170)

    def sizeHint(self) -> QSize:
        """As wide as there is room."""
        return QSize(420, 170)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the background, and a tiny window on it."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        recAll = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        shpAll = QPainterPath()
        shpAll.addRoundedRect(recAll, 12, 12)
        pntCanvas.setClipPath(shpAll)
        if self._objTheme.pthMedia is not None:
            paint_file(pntCanvas, recAll, self._objTheme.pthMedia)
        else:
            paint_scene(pntCanvas, recAll, self._objTheme.dicSkin.get("background.scene", "hills"))
        # The tiny window is drawn for one size, so it is made larger as a whole.
        pntCanvas.translate(recAll.center().x() - 93, 29)
        pntCanvas.scale(1.5, 1.5)
        recWindow = QRectF(0, 0, 124, 74)
        shpWindow = QPainterPath()
        shpWindow.addRoundedRect(recWindow, 7, 7)
        pntCanvas.setClipPath(shpWindow)
        paint_look(self._objTheme)(pntCanvas, recWindow, "")
        pntCanvas.setPen(QPen(theme.color("line"), 1))
        pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
        pntCanvas.drawRoundedRect(recWindow.adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)


class Opening(Ask):
    """Shows what is in a file, and which parts of it to use."""

    def __init__(self, wgtParent: QWidget, objIncoming: lookfile.Incoming, blnKnown: bool) -> None:
        """Lists the parts that are in it."""
        objTheme = objIncoming.objTheme
        lstWords = [shown(f"Made by {objTheme.strBy}.")] if objTheme.strBy else []
        if blnKnown:
            lstWords.append(shown("It replaces your look with the same name."))
        super().__init__(wgtParent, objTheme.strName, " ".join(lstWords), "Use")
        self.layFields.addWidget(Preview(objTheme))
        self.layFields.addSpacing(8)
        self.dicParts = {}
        for strPart in objIncoming.parts:
            chkPart = QCheckBox(shown(lookfile.PARTS[strPart][0]))
            chkPart.setChecked(True)
            chkPart.toggled.connect(self._count)
            self.dicParts[strPart] = chkPart
            self.layFields.addWidget(chkPart)
        if objIncoming.lstDone:
            self.layFields.addSpacing(4)
            self.layFields.addWidget(label(" · ".join(shown(strDone) for strDone in objIncoming.lstDone), "soft"))

    @property
    def wanted(self) -> set[str]:
        """The parts to use."""
        return {strPart for strPart, chkPart in self.dicParts.items() if chkPart.isChecked()}

    def _count(self) -> None:
        """Without any part there is nothing to use."""
        self.btnGo.setEnabled(bool(self.wanted))


def open_look(objDesk: Desk) -> None:
    """Asks for a file, checks it, and wears the parts of it the user wants."""
    strPath, _strKind = QFileDialog.getOpenFileName(
        objDesk.frmWindow, shown("Open look"), "", f"{shown('Looks')} (*{lookfile.ENDING} *{themefile.ENDING})"
    )
    if strPath:
        take_in(objDesk, Path(strPath))


def take_in(objDesk: Desk, pthSource: Path) -> None:
    """Checks a file in a closed folder and asks what to use of it. Nothing of it stays when the answer is no."""
    objEngine, pthThemes = objDesk.objEngine, objDesk.objEngine.objPaths.themes
    objScanner = objEngine.objFeatures.get("scanner")
    # Open until the question is answered, because the picture in the question comes from it.
    objRoom = contextlib.ExitStack()
    pthFolder = objRoom.enter_context(gate.closed(objEngine.objPaths.backgrounds))

    def check() -> lookfile.Incoming:
        """The check, away from the window. A file that is refused does not stay."""
        try:
            return lookfile.open_look(
                pthSource,
                pthFolder,
                blnRedraw=objEngine.settings.objScanner.blnRedraw,
                fncInspect=objScanner.check_own if objScanner is not None else None,
            )
        except BaseException:
            objRoom.close()
            raise

    def ask(objIncoming: lookfile.Incoming) -> None:
        """Shows what is in it."""
        try:
            blnKnown = themefile.find(themefile.file_name(objIncoming.objTheme.strName), pthThemes) is not None
            objAsk = Opening(objDesk.frmWindow, objIncoming, blnKnown)
            if objAsk.exec() != QDialog.DialogCode.Accepted:
                return
            setParts = objAsk.wanted
            if objDesk.objBridge.attempt(lambda: lookfile.keep(objIncoming, setParts, pthThemes)):
                strId = themefile.file_name(objIncoming.objTheme.strName)
                objDesk.use(themefile.find(strId, pthThemes), setParts)
        finally:
            objRoom.close()

    objDesk.objBridge.run(check, ask)


def save_look(objDesk: Desk) -> None:
    """Writes the look of now into a file for a backup or for somebody else."""
    objTheme = objDesk.file
    strName = Ask.words(
        objDesk.frmWindow,
        "Save look",
        "Colors, shapes, background, pages and cards in one file.",
        "Save",
        objTheme.strName if objTheme is not None else shown("My look"),
    )
    if not strName:
        return
    strPath, _strKind = QFileDialog.getSaveFileName(
        objDesk.frmWindow,
        shown("Save look"),
        themefile.file_name(strName) + lookfile.ENDING,
        f"{shown('Looks')} (*{lookfile.ENDING})",
    )
    if not strPath:
        return
    pthTarget = Path(strPath)
    if pthTarget.suffix != lookfile.ENDING:
        pthTarget = pthTarget.with_name(pthTarget.name + lookfile.ENDING)
    objPaths = objDesk.objEngine.objPaths
    objDesk.objBridge.run(
        lambda: lookfile.save(objDesk.options, objPaths.themes, pthTarget, strName, "", objPaths.backgrounds),
        strSaid=f"{pthTarget.name} saved.",
    )
