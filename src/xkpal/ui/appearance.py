"""How the app looks: light or dark, the colors of a theme file, the accent, the landscape and the size."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QFileSystemWatcher, QRectF, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import QColorDialog, QFileDialog, QVBoxLayout, QWidget

from ..core import colors, themefile
from ..core.language import shown
from ..core.layout import SYSTEM
from . import sky, theme
from .forms import Form
from .looks import OWN, Gallery, Swatches, paint_look, paint_scene, paint_theme
from .widgets import Ask, Line, button, clear, label

if TYPE_CHECKING:
    from .window import Window

# An editor saves a file in several steps, so it is read a moment after the last one.
_SETTLED = 300


class Appearance(Form):
    """The part of the settings with everything about the look of the app."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the rows."""
        super().__init__(frmWindow.objBridge, "Appearance")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.objOptions = self.objEngine.settings.objInterface
        self.pthThemes = self.objEngine.objPaths.themes

        fncThemes = [
            ("light", "Light", paint_theme),
            ("dark", "Dark", paint_theme),
            ("system", f"Same as {SYSTEM}", paint_theme),
        ]
        self.wgtThemes = Gallery(
            "Theme", fncThemes, self.objOptions.strTheme, lambda strValue: self._keep("strTheme", strValue)
        )
        self.add(Line("Theme", "", self.wgtThemes, blnStacked=True))
        self._add_files()
        self.wgtColors = Swatches(self.objOptions.strAccent, self._accent)
        self.add(Line("Accent color", "Used for what is chosen and for the main button.", self.wgtColors, blnStacked=True))
        fncScenes = [(strKey, strName, paint_scene) for strKey, (strName, _, _) in sky.LANDSCAPES.items()]
        self.wgtScenes = Gallery(
            "Landscape",
            [*fncScenes, ("own", "Your picture", self._paint_own)],
            self.objOptions.strLandscape,
            self._scene,
        )
        self.add(
            Line(
                "Landscape",
                "The view behind the server's name. The sky always shows how the server is doing.",
                self.wgtScenes,
                blnStacked=True,
            )
        )
        self.choice(
            "Touch controls",
            "Larger buttons and rows. Automatic follows what you use, also when you control this computer from a phone.",
            self.objOptions,
            "strTouch",
            [("auto", "Automatic"), ("on", "Always"), ("off", "Never")],
            lambda _: self.frmWindow.use_theme(),
        )
        self.number(
            "Size", "Makes everything smaller or larger the next time the app opens.", self.objOptions, "intScale", "%"
        )
        self.show_files()

    # Theme files

    def _add_files(self) -> None:
        """The row with the theme files, and the buttons to add and make one."""
        wgtHolder = QWidget()
        self.layFiles = QVBoxLayout(wgtHolder)
        self.layFiles.setContentsMargins(0, 0, 0, 0)
        self.layFiles.setSpacing(4)
        self.lblFile = label("", "soft")
        self.lblWrong = label("", "warn")
        self.add(Line("Colors", "Ready themes, and theme files of your own or from others.", wgtHolder, blnStacked=True))
        self.add(self.lblFile, blnJoined=True)
        self.add(self.lblWrong, blnJoined=True)
        self.btnRemove = button("Remove this theme file", self._remove)
        self.add_row(button("Add a theme file", self._add_file), button("Make your own", self._make), self.btnRemove, 1)
        # A file that is changed in an editor shows its new colors as soon as it is saved.
        self.objWatcher = QFileSystemWatcher(self)
        self.objWatcher.directoryChanged.connect(lambda _strPath: self.tmrFiles.start())
        self.objWatcher.fileChanged.connect(lambda _strPath: self.tmrFiles.start())
        self.tmrFiles = QTimer(self, singleShot=True, interval=_SETTLED)
        self.tmrFiles.timeout.connect(self._changed)

    def show_files(self) -> None:
        """Shows every theme there is now, and what is wrong with those that cannot be used."""
        lstThemes, dicWrong = themefile.available(self.pthThemes)
        dicThemes = {objTheme.strId: objTheme for objTheme in lstThemes}
        objChosen = dicThemes.get(self.objOptions.strThemeFile)
        clear(self.layFiles)
        lstOptions = [("", "Standard", paint_look(None))]
        lstOptions += [(objTheme.strId, objTheme.strName, paint_look(objTheme)) for objTheme in lstThemes]
        self.wgtFiles = Gallery("Colors", lstOptions, objChosen.strId if objChosen else "", self._choose)
        self.layFiles.addWidget(self.wgtFiles)
        lstWords = []
        if objChosen is not None and objChosen.strBy and not objChosen.blnOurs:
            lstWords.append(shown(f"Made by {objChosen.strBy}."))
        if objChosen is not None and objChosen.only:
            lstWords.append(
                shown(
                    "This theme only has dark colors, so light and dark look the same."
                    if objChosen.only == "dark"
                    else "This theme only has light colors, so light and dark look the same."
                )
            )
        self.lblFile.setText(" ".join(lstWords))
        self.lblFile.setVisible(bool(lstWords))
        self.lblWrong.setText("\n".join(f"{strName}: {shown(strProblem)}" for strName, strProblem in dicWrong.items()))
        self.lblWrong.setVisible(bool(dicWrong))
        self.btnRemove.setVisible(objChosen is not None and not objChosen.blnOurs)
        self.wgtColors.offer_theme(objChosen.look(theme.objCurrent.dark).accent if objChosen else "")
        self.wgtColors.choose(self.objOptions.strAccent)
        self._follow()

    def _follow(self) -> None:
        """Keeps an eye on the folder and on each file in it. A file that was swapped for a new one is followed again."""
        if self.pthThemes.is_dir():
            setSeen = {*self.objWatcher.files(), *self.objWatcher.directories()}
            setThere = {str(self.pthThemes), *map(str, self.pthThemes.glob("*" + themefile.ENDING))}
            if setThere - setSeen:
                self.objWatcher.addPaths(sorted(setThere - setSeen))

    def _changed(self) -> None:
        """A theme file came, went or was changed."""
        self.show_files()
        self.frmWindow.use_theme()

    def _choose(self, strId: str) -> None:
        """Uses the colors of another theme, with the accent that belongs to it."""
        self.objOptions.strAccent = colors.THEME if strId else "blue"
        self._keep("strThemeFile", strId)
        # The row is made again, so that has to wait until the click on it is over.
        QTimer.singleShot(0, self, self.show_files)

    def _add_file(self) -> None:
        """Takes in a theme file from anywhere, and uses it."""
        strPath, _ = QFileDialog.getOpenFileName(
            self.frmWindow, shown("Add a theme file"), "", shown("Theme files") + " (*.json)"
        )
        if strPath:
            self.objBridge.run(
                lambda: themefile.add(Path(strPath), self.pthThemes),
                lambda objTheme: self._choose(objTheme.strId),
                strSaid="Theme file added.",
            )

    def _make(self) -> None:
        """Writes the colors of now into a new file, uses it and opens it for changes."""
        strName = Ask.words(
            self.frmWindow,
            "Make your own theme",
            "The colors you see now are written into a file. Change them in any text editor, and the app shows them as "
            "soon as you save.",
            "Make it",
            shown("My colors"),
        )
        if not strName:
            return
        objFile = themefile.find(self.objOptions.strThemeFile, self.pthThemes)
        strAccent = self.objOptions.strAccent
        objLight, objDark = (colors.look(blnDark, strAccent, objFile) for blnDark in (False, True))
        if objFile is not None and objFile.only:
            # The look it does not have comes from the standard colors.
            objLight = objLight if objFile.objLight else colors.look(False, objDark.accent)
            objDark = objDark if objFile.objDark else colors.look(True, objLight.accent)

        def use(pthFile: Path) -> None:
            """Uses the new file and shows it in its folder."""
            self._choose(pthFile.stem)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.pthThemes)))
            self.frmWindow.say(f"Open {pthFile.name} in a text editor to change the colors.")

        self.objBridge.run(lambda: themefile.make(strName, objLight, objDark, self.pthThemes), use)

    def _remove(self) -> None:
        """Deletes the theme file in use, after a question."""
        objTheme = themefile.find(self.objOptions.strThemeFile, self.pthThemes)
        if objTheme is None or objTheme.blnOurs:
            return
        if Ask.sure(
            self.frmWindow,
            f"Remove {objTheme.strName}?",
            "The theme file is deleted, and the app goes back to its standard colors.",
            "Remove",
            blnDanger=True,
        ) and self.objBridge.attempt(lambda: themefile.remove(objTheme.strId, self.pthThemes)):
            self._choose("")

    # The other choices

    def _keep(self, strName: str, strValue: str) -> None:
        """Keeps one choice about the look and uses it at once."""
        setattr(self.objOptions, strName, strValue)
        self.objBridge.save_soon()
        self.frmWindow.use_theme()

    def _accent(self, strValue: str) -> None:
        """Uses another accent color, or lets the user mix one."""
        if strValue == OWN:
            strStart = self.objOptions.strAccent
            clrPicked = QColorDialog.getColor(
                QColor(strStart if strStart.startswith("#") else theme.objCurrent.accent),
                self.frmWindow,
                shown("Accent color"),
            )
            if not clrPicked.isValid():
                self.wgtColors.choose(strStart)
                return
            strValue = clrPicked.name()
        self.wgtColors.choose(strValue)
        self._keep("strAccent", strValue)

    def _scene(self, strValue: str) -> None:
        """Uses another landscape, or a picture of the user's own."""
        if strValue == "own":
            strPath, _ = QFileDialog.getOpenFileName(
                self.frmWindow, shown("Choose a picture"), "", "Pictures (*.png *.jpg *.jpeg *.webp)"
            )
            if strPath:
                self.objOptions.strPicture = strPath
            elif not self.objOptions.strPicture:
                self.wgtScenes.choose(self.objOptions.strLandscape)
                return
        self._keep("strLandscape", strValue)

    def _paint_own(self, pntCanvas: QPainter, recBox: QRectF, _strKey: str) -> None:
        """Paints the user's own picture in the row of landscapes."""
        strPath = self.objOptions.strPicture
        if strPath:
            tupSize = int(recBox.width()), int(recBox.height())
            pntCanvas.drawPixmap(recBox.topLeft(), sky.picture("day", *tupSize, 0, 2.0, "own", strPath))
        else:
            pntCanvas.fillRect(recBox, theme.color("raised"))
            theme.draw_tile(pntCanvas, QRectF(recBox.center().x() - 15, recBox.center().y() - 15, 30, 30), "image", "blue")
