"""The tab for colors: light or dark, the themes, the accent, and colors of the user's own."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QAbstractButton, QColorDialog, QVBoxLayout, QWidget

from ...core import lookfile, themefile
from ...core.language import shown
from ...core.layout import SYSTEM
from .. import theme
from ..flow import Flow
from ..focus import framed
from ..links import show_place
from ..widgets import Ask, Line, button, clear, label
from .controls import LookForm
from .desk import Desk
from .pictures import OWN, Gallery, Swatches, paint_look, paint_theme

# An editor saves a file in several steps, so it is read a moment after the last one.
_SETTLED = 300
# The colors people can mix, with their names. Everything else is made from these.
WELLS = {
    "window": "Window",
    "side": "List of pages",
    "panel": "Cards",
    "raised": "Buttons",
    "field": "Boxes",
    "line": "Lines",
    "text": "Text",
    "good": "Good",
    "warn": "Warning",
    "bad": "Problem",
}


class Tones(LookForm):
    """Light or dark, the theme with its colors, and the accent."""

    def __init__(self, objDesk: Desk) -> None:
        """Builds the rows."""
        super().__init__(objDesk)
        self.objEngine = objDesk.objEngine
        self.pthThemes = self.objEngine.objPaths.themes
        lstThemes = [
            ("light", "Light", paint_theme),
            ("dark", "Dark", paint_theme),
            ("system", f"Same as {SYSTEM}", paint_theme),
        ]
        wgtThemes = Gallery("Theme", lstThemes, "dark", lambda strValue: objDesk.change("theme", strTheme=strValue))
        self.add(Line("Theme", "", wgtThemes, blnStacked=True))
        self.follows(lambda: wgtThemes.choose(objDesk.options.strTheme))
        self._add_files()
        self.wgtColors = Swatches(objDesk.options.strAccent, self._accent)
        self.add(Line("Accent color", "", self.wgtColors, blnStacked=True))
        self._tupSeen: tuple[str, ...] = ()
        self.dicDlc: dict[str, themefile.ThemeFile] = {}
        self.follows(self._show_choice)

    # Theme files

    def _add_files(self) -> None:
        """The row with the theme files, and the buttons to make one and to remove it."""
        wgtHolder = QWidget()
        self.layFiles = QVBoxLayout(wgtHolder)
        self.layFiles.setContentsMargins(0, 0, 0, 0)
        self.layFiles.setSpacing(4)
        self.lblFile = label("", "soft")
        self.lblWrong = label("", "warn")
        self.add(Line("Colors", "", wgtHolder, blnStacked=True))
        self.add(self.lblFile, blnJoined=True)
        self.add(self.lblWrong, blnJoined=True)
        self.btnRemove = button("Remove theme", self._remove)
        self.add_row(button("New theme file", self._make), self.btnRemove, 1)
        # A file that is changed in an editor shows its new colors as soon as it is saved.
        self.objWatcher = QFileSystemWatcher(self)
        self.objWatcher.directoryChanged.connect(lambda _strPath: self.tmrFiles.start())
        self.objWatcher.fileChanged.connect(lambda _strPath: self.tmrFiles.start())
        self.tmrFiles = QTimer(self, singleShot=True, interval=_SETTLED)
        self.tmrFiles.timeout.connect(self._changed)

    def _show_choice(self) -> None:
        """Marks the theme and the accent in use. The row of themes is only made again when there are others."""
        lstThemes, dicWrong = themefile.available(self.pthThemes)
        objChosen = self.objDesk.file
        self.dicDlc = {objTheme.strId: objTheme for objTheme in self.objEngine.website_themes}
        # One of the website that was used before lies in the folder too. It is shown once.
        lstThemes = [objTheme for objTheme in lstThemes if objTheme.blnOurs or objTheme.strId not in self.dicDlc]
        tupSeen = tuple(f"{objTheme.strId}\n{objTheme.strName}" for objTheme in (*lstThemes, *self.dicDlc.values()))
        if tupSeen != self._tupSeen or not self.layFiles.count():
            self._tupSeen = tupSeen
            clear(self.layFiles)
            lstOptions = [("", "Standard", paint_look(None))]
            lstOptions += [(objTheme.strId, objTheme.strName, paint_look(objTheme)) for objTheme in lstThemes]
            lstOptions += [
                (strId, f"{shown(objTheme.strName)} · {shown('DLC')}", paint_look(objTheme))
                for strId, objTheme in self.dicDlc.items()
            ]
            # Making the row again would delete the button that was just pressed, so that waits for the next turn.
            self.wgtFiles = Gallery("Colors", lstOptions, "", self._choose)
            self.layFiles.addWidget(self.wgtFiles)
        self.wgtFiles.choose(objChosen.strId if objChosen is not None else "")
        lstWords = []
        if objChosen is not None and objChosen.strBy and not objChosen.blnOurs:
            lstWords.append(shown(f"Made by {objChosen.strBy}."))
        if objChosen is not None and objChosen.only:
            lstWords.append(
                shown("This theme is always dark." if objChosen.only == "dark" else "This theme is always light.")
            )
        self.lblFile.setText(" ".join(lstWords))
        self.lblFile.setVisible(bool(lstWords))
        self.lblWrong.setText("\n".join(f"{strName}: {shown(strProblem)}" for strName, strProblem in dicWrong.items()))
        self.lblWrong.setVisible(bool(dicWrong))
        self.btnRemove.setVisible(objChosen is not None and not objChosen.blnOurs)
        self.wgtColors.offer_theme(objChosen.look(theme.objCurrent.dark).accent if objChosen else "")
        self.wgtColors.choose(self.objDesk.options.strAccent)
        self._watch()

    def _watch(self) -> None:
        """Keeps an eye on the folder and on each file in it. A file that was swapped for a new one is followed again."""
        if self.pthThemes.is_dir():
            setSeen = {*self.objWatcher.files(), *self.objWatcher.directories()}
            setThere = {str(self.pthThemes), *map(str, self.pthThemes.glob("*" + themefile.ENDING))}
            if setThere - setSeen:
                self.objWatcher.addPaths(sorted(setThere - setSeen))

    def _changed(self) -> None:
        """A theme file came, went or was changed."""
        self._tupSeen = ()
        self.objDesk.wear()

    def _choose(self, strId: str) -> None:
        """Uses the colors of another theme, with everything else in it."""
        if objDlc := self.dicDlc.get(strId):
            self.objBridge.attempt(lambda: themefile.keep(objDlc, self.pthThemes))
        self.objDesk.use(themefile.find(strId, self.pthThemes) if strId else None)

    def _make(self) -> None:
        """Writes the colors of now into a new file, uses it and opens it for changes."""
        strName = Ask.words(
            self.objDesk.frmWindow,
            "New theme file",
            "Edit it in any text editor. The app follows as you save.",
            "Create",
            shown("My colors"),
        )
        if not strName:
            return
        objLight, objDark = lookfile.palettes(self.objDesk.options, self.objDesk.file)

        def use(pthFile: Path) -> None:
            """Uses the new file and shows it in its folder."""
            self._choose(pthFile.stem)
            show_place(self.pthThemes)
            self.objDesk.frmWindow.say(f"Open {pthFile.name} in a text editor to change the colors.")

        self.objBridge.run(lambda: themefile.make(strName, objLight, objDark, self.pthThemes), use)

    def _remove(self) -> None:
        """Deletes the theme in use, after a question."""
        objTheme = self.objDesk.file
        if objTheme is None or objTheme.blnOurs:
            return
        if Ask.sure(
            self.objDesk.frmWindow,
            f"Remove {objTheme.strName}?",
            "The app goes back to its own colors.",
            "Remove",
            blnDanger=True,
        ) and self.objBridge.attempt(lambda: themefile.remove(objTheme.strId, self.pthThemes)):
            QTimer.singleShot(0, self, lambda: self._choose(""))

    # The accent

    def _accent(self, strValue: str) -> None:
        """Uses another accent color, or lets the user mix one."""
        if strValue == OWN:
            strStart = self.objDesk.options.strAccent
            clrPicked = QColorDialog.getColor(
                QColor(strStart if strStart.startswith("#") else theme.objCurrent.accent),
                self.objDesk.frmWindow,
                shown("Accent color"),
            )
            if not clrPicked.isValid():
                self.wgtColors.choose(strStart)
                return
            strValue = clrPicked.name()
        self.objDesk.change("accent", strAccent=strValue)


class Well(QAbstractButton):
    """One color of the look with its name. A click changes it."""

    def __init__(self, objDesk: Desk, strKey: str, strName: str) -> None:
        """Remembers which color it is."""
        super().__init__()
        self._objDesk, self._strKey = objDesk, strKey
        self.setText(shown(strName))
        self.setAccessibleName(shown(strName))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.clicked.connect(lambda: self._change())

    def sizeHint(self) -> QSize:
        """Room for the color and its name beside it."""
        return QSize(46 + self.fontMetrics().horizontalAdvance(self.text()) + 14, 40)

    def _change(self) -> None:
        """Asks for another color."""
        clrPicked = QColorDialog.getColor(theme.color(self._strKey), self._objDesk.frmWindow, self.text())
        if clrPicked.isValid() and not self._objDesk.mix(self._strKey, clrPicked.name()):
            self._objDesk.frmWindow.say("Words could not be read with that color.", "warn")

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the color as a round spot, with a ring around one of the user's own."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        dblMiddle = self.height() / 2
        if self.underMouse() or framed(self):
            pntCanvas.setPen(QPen(theme.color("ink"), 2) if framed(self) else Qt.PenStyle.NoPen)
            pntCanvas.setBrush(theme.color("raised", 120))
            pntCanvas.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), dblMiddle - 1, dblMiddle - 1)
        pntCanvas.setPen(QPen(theme.color("faint"), 1))
        pntCanvas.setBrush(theme.color(self._strKey))
        pntCanvas.drawEllipse(QPointF(21, dblMiddle), 11, 11)
        blnOwn = self._strKey in self._objDesk.mixed
        if blnOwn:
            pntCanvas.setBrush(Qt.BrushStyle.NoBrush)
            pntCanvas.setPen(QPen(theme.color("ink"), 2))
            pntCanvas.drawEllipse(QPointF(21, dblMiddle), 14.5, 14.5)
        pntCanvas.setFont(self.font())
        pntCanvas.setPen(theme.color("text"))
        pntCanvas.drawText(self.rect().adjusted(44, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.text())


class OwnColors(LookForm):
    """Every color of the look, to be changed one by one."""

    def __init__(self, objDesk: Desk) -> None:
        """Shows the colors beside each other."""
        super().__init__(objDesk, "Own colors")
        wgtHolder = QWidget()
        layWells = Flow(wgtHolder, 6)
        layWells.setContentsMargins(0, 0, 0, 0)
        self.lstWells = [Well(objDesk, strKey, strName) for strKey, strName in WELLS.items()]
        for btnWell in self.lstWells:
            layWells.addWidget(btnWell)
        self.wgtLook = Line("For dark", "", wgtHolder, blnStacked=True)
        self.add(self.wgtLook)
        self.btnBack = button("Remove own colors", objDesk.unmix)
        self.add_row(self.btnBack, 1)
        self.follows(self._show)

    def _show(self) -> None:
        """Light and dark have colors of their own, so it says which ones these are."""
        self.wgtLook.lblName.setText(shown("For dark" if theme.objCurrent.dark else "For light"))
        self.btnBack.setVisible(bool(self.objDesk.mixed))
        for btnWell in self.lstWells:
            btnWell.update()
