"""Where every change to the look goes through: it keeps the step back, saves, and shows the change at once."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QObject, QTimer, Signal

from ...core import colors, lookfile, skin, themefile
from ...core.lookhistory import LookHistory
from .. import theme

if TYPE_CHECKING:
    from ..window import Window

# A slider sends a number for every step of the mouse. The window follows it so many times in a second at most.
_FOLLOWS = 40
# What stands in the settings for each part of a look, and what it is without any choice.
_USUAL: dict[str, dict[str, Any]] = {
    lookfile.COLORS: {"strTheme": "dark", "strThemeFile": "", "strAccent": "blue", "dicColors": {}},
    lookfile.SHAPES: {},
    lookfile.BACKGROUND: {"strLandscape": "hills"},
    lookfile.ARRANGEMENT: {"lstPages": [], "lstPagesAway": [], "dicPageNames": {}, "lstCards": [], "lstCardsAway": []},
}
# The groups of single choices that belong to a part. What shows through goes with the background, as it does on the page.
_GROUPS = {lookfile.SHAPES: (skin.SHAPE,), lookfile.BACKGROUND: (skin.BACK, skin.SEE)}


class Desk(QObject):
    """The look the user is working on."""

    # The look is another one now, so everything that shows a choice has to follow.
    sigChanged = Signal()

    def __init__(self, frmWindow: Window) -> None:
        """Reads the steps back that were written down."""
        super().__init__(frmWindow)
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.objHistory = LookHistory(self.objEngine.objPaths.looks)
        self._tmrWear = QTimer(self, singleShot=True, interval=_FOLLOWS)
        self._tmrWear.timeout.connect(self.wear)

    @property
    def options(self) -> Any:
        """The choices about the look, as they stand in the settings."""
        return self.objEngine.settings.objInterface

    @property
    def file(self) -> themefile.ThemeFile | None:
        """The theme file in use. It was read when the window put it on."""
        return theme.objFile

    # Changing

    def change(self, strWhat: str, *, blnSoon: bool = False, **dicNew: Any) -> None:
        """Takes over new values. With ``blnSoon`` the window follows a moment later, for something that keeps moving."""
        if all(getattr(self.options, strName) == varValue for strName, varValue in dicNew.items()):
            return
        self.objHistory.remember(self.options, strWhat)
        for strName, varValue in dicNew.items():
            setattr(self.options, strName, varValue)
        self.objBridge.save_soon()
        if not blnSoon:
            self.wear()
        elif not self._tmrWear.isActive():
            self._tmrWear.start()

    def choose(self, strKey: str, varValue: Any, *, blnSoon: bool = False) -> None:
        """Changes one of the single choices in ``core/skin.py``."""
        self.change(strKey, blnSoon=blnSoon, dicLook={**self.options.dicLook, strKey: varValue})

    def value(self, strKey: str) -> Any:
        """What one of the single choices is now, wherever it comes from."""
        if strKey == "shape.style":
            dicFile = self.file.dicSkin if self.file is not None else {}
            return self.options.dicLook.get(strKey, dicFile.get(strKey, skin.AUTO))
        return getattr(theme.objSkin, skin.BY_KEY[strKey].strField)

    def wear(self) -> None:
        """Gives the window the look of now."""
        self._tmrWear.stop()
        self.frmWindow.use_theme()
        self.sigChanged.emit()

    def arrange(self, strWhat: str, **dicNew: Any) -> None:
        """Changes what is where, and shows it in the list at the side."""
        self.objHistory.remember(self.options, strWhat)
        for strName, varValue in dicNew.items():
            setattr(self.options, strName, varValue)
        self.frmWindow.arranged()
        self.sigChanged.emit()

    # Steps back

    def step(self, blnBack: bool) -> None:
        """Goes one step back, or does again what was undone."""
        self._tmrWear.stop()
        if (self.objHistory.undo if blnBack else self.objHistory.redo)(self.options):
            self._all_new()

    def reset(self, *tupParts: str) -> None:
        """Gives parts of the look back what they were at the start. One step back brings the choices again."""
        self.objHistory.remember(self.options)
        setGroups = {strGroup for strPart in tupParts for strGroup in _GROUPS.get(strPart, ())}
        self.options.dicLook = {
            strKey: varValue
            for strKey, varValue in self.options.dicLook.items()
            if skin.BY_KEY[strKey].group not in setGroups
        }
        for strPart in tupParts:
            for strName, varValue in _USUAL[strPart].items():
                setattr(self.options, strName, type(varValue)(varValue))
        if not self.options.strThemeFile and self.options.strLandscape == skin.FROM_THEME:
            self.options.strLandscape = "hills"
        self._all_new()

    def _all_new(self) -> None:
        """Anything can be another one now, so all of it is shown again."""
        self.frmWindow.use_theme()
        self.frmWindow.arranged()
        self.sigChanged.emit()

    # Whole looks

    def use(self, objTheme: themefile.ThemeFile | None, setParts: set[str] | None = None) -> None:
        """Wears a theme, with everything in it or only some parts."""
        self.objHistory.remember(self.options)
        lookfile.use(self.options, objTheme, set(lookfile.PARTS) if setParts is None else setParts)
        self._all_new()

    def take_picture(self, pthSource: Path) -> None:
        """Checks a picture or video and puts it behind the window."""
        setKeep = {*self.objHistory.pictures, self.options.strPicture}
        blnRedraw = self.objEngine.settings.objScanner.blnRedraw
        self.objBridge.run(
            lambda: lookfile.take_background(
                pthSource, self.objEngine.objPaths.backgrounds, blnRedraw=blnRedraw, setKeep=setKeep
            ),
            lambda pthNew: self.change("picture", strLandscape=skin.OWN, strPicture=str(pthNew)),
            fncEnded=self.sigChanged.emit,
        )

    # Own colors

    def mix(self, strName: str, strColor: str) -> bool:
        """Uses a color of the user's own for one thing. Says no when words could not be read any more."""
        objNow = theme.objCurrent
        strLook = "dark" if objNow.dark else "light"
        dicOwn = {**self.options.dicColors.get(strLook, {}), strName: strColor.upper()}
        if not colors.fits(objNow, dicOwn):
            return False
        self.change(f"{strLook}.{strName}", dicColors={**self.options.dicColors, strLook: dicOwn})
        return True

    @property
    def mixed(self) -> dict[str, str]:
        """The colors of the user's own in the look of now."""
        return self.options.dicColors.get("dark" if theme.objCurrent.dark else "light", {})

    def unmix(self) -> None:
        """Goes back to the colors the look came with."""
        strLook = "dark" if theme.objCurrent.dark else "light"
        self.change(
            "unmix", dicColors={strOne: dicOwn for strOne, dicOwn in self.options.dicColors.items() if strOne != strLook}
        )
