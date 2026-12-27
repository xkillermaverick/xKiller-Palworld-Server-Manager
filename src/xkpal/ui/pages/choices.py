"""How this app looks and behaves."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF, QStandardPaths, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import QColorDialog, QFileDialog

from ...core import administrator, autostart, desktop, language, report
from ...core.language import shown
from ...core.layout import MAC, SYSTEM, WINDOWS
from .. import sky, theme
from ..forms import Form
from ..languages import missing_letters
from ..looks import OWN, Gallery, Swatches, paint_scene, paint_theme
from ..unattended import Unattended
from ..widgets import Card, Group, Line, Page, Switch, button, label

if TYPE_CHECKING:
    from ..window import Window


class Choices(Page):
    """The page with the look of the app and how it starts."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("App settings")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        objOptions = self.objEngine.settings.objInterface

        self.add(self._languages())
        pnlLook = Form(self.objBridge, "Appearance")
        fncThemes = [
            ("light", "Light", paint_theme),
            ("dark", "Dark", paint_theme),
            ("system", f"Same as {SYSTEM}", paint_theme),
        ]
        pnlLook.add(Line("Theme", "", Gallery("Theme", fncThemes, objOptions.strTheme, self._theme), blnStacked=True))
        self.wgtColors = Swatches(objOptions.strAccent, self._accent)
        pnlLook.add(
            Line("Accent color", "Used for what is chosen and for the main button.", self.wgtColors, blnStacked=True)
        )
        fncScenes = [(strKey, strName, paint_scene) for strKey, (strName, _, _) in sky.LANDSCAPES.items()]
        self.wgtScenes = Gallery(
            "Landscape", [*fncScenes, ("own", "Your picture", self._paint_own)], objOptions.strLandscape, self._scene
        )
        pnlLook.add(
            Line(
                "Landscape",
                "The view behind the server's name. The sky always shows how the server is doing.",
                self.wgtScenes,
                blnStacked=True,
            )
        )
        pnlLook.choice(
            "Touch controls",
            "Larger buttons and rows. Automatic follows what you use, also when you control this computer from a phone.",
            objOptions,
            "strTouch",
            [("auto", "Automatic"), ("on", "Always"), ("off", "Never")],
            lambda _: self.frmWindow.use_theme(),
        )
        pnlLook.number(
            "Size", "Makes everything smaller or larger the next time the app opens.", objOptions, "intScale", "%"
        )
        self.add(pnlLook)

        pnlBehave = Form(self.objBridge, "Opening and closing")
        chkStartup = Switch("Open when I sign in to this computer", autostart.is_on(self.objEngine.objPaths.strProfile))
        chkStartup.toggled.connect(self._startup)
        strWhere = "macOS lists it under System Settings, General, Login Items. It has to stay allowed there." if MAC else ""
        pnlBehave.add(Line("Open when I sign in to this computer", strWhere, chkStartup))
        pnlBehave.switch(
            "Start out of sight", "Opens as an icon next to the clock, without this window.", objOptions, "blnStartMinimized"
        )
        chkKeep = pnlBehave.switch(
            "Keep running when I close the window",
            "Backups and restarts only happen while the app is running.",
            objOptions,
            "blnCloseToTray",
        )
        if WINDOWS:
            chkAdmin = pnlBehave.switch(
                "Always open as administrator",
                "Hardly ever needed. Windows asks each time, except when the app opens by itself as you sign in. "
                "The server still runs without these rights.",
                objOptions,
                "blnAsAdministrator",
            )
            self.objBridge.run(administrator.may_ask, chkAdmin.setEnabled)
        self.add(pnlBehave)
        # With a service, closing the window leaves everything to that.
        self.pnlAlone = Unattended(frmWindow, lambda blnOn: chkKeep.parentWidget().setVisible(not blnOn))
        self.add(self.pnlAlone)
        self.add(self._places())

        pnlCare = Card("Help", "The report leaves out passwords, addresses and player IDs, so it is safe to share.")
        pnlCare.add_row(
            button("Save a problem report", self._report),
            button(
                "Open the app's folder",
                lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.objEngine.objPaths.pthRoot))),
            ),
            1,
        )
        self.add(pnlCare)
        self.finish()

    def shown(self) -> None:
        """Another program can change the service, so it is looked at each time the page opens."""
        self.pnlAlone.look()

    def _languages(self) -> Form:
        """The language of the window. The names are written as the people who speak them write them."""
        pnlLanguage = Form(self.objBridge, "Language")
        objOptions = self.objEngine.settings.objInterface
        strOwn = language.NAMES[language.of_computer()]
        pnlLanguage.choice(
            "Language of this app",
            "The log and the files the app writes stay in English, so that anybody can help you with them.",
            objOptions,
            "strLanguage",
            [("auto", f"Same as this computer: {strOwn}"), *language.NAMES.items()],
            # The page this list is on is made again, so that has to wait until the list is closed.
            lambda _: QTimer.singleShot(0, self.frmWindow, self.frmWindow.use_language),
        )
        if strMissing := missing_letters():
            pnlLanguage.add(label(strMissing, "warn"))
        pnlLanguage.add_row(button("Put a translation right", self._correct), 1)
        return pnlLanguage

    def _correct(self) -> None:
        """Opens a file for the user's own words, which count before the ones of the app."""
        strCode = language.current()
        if strCode == language.ENGLISH:
            self.frmWindow.say("Choose another language first. English is what the others are made from.")
            return
        if self.objBridge.attempt(lambda: language.own_file(strCode, self.objEngine.objPaths.languages)):
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.objEngine.objPaths.languages)))
            self.frmWindow.say(f"Write your own words in {strCode}.json. They are used when the app opens again.")

    def _places(self) -> Group:
        """Where the app can be opened from: the menu, the desktop and the taskbar."""
        objPaths = self.objEngine.objPaths
        pnlPlaces = Group("Where to open it from", "With the app's own logo and name.")
        self.chkMenu = Switch(desktop.IN_MENU, desktop.in_menu(objPaths.strProfile))
        self.chkMenu.toggled.connect(self._menu)
        pnlPlaces.add(Line(desktop.IN_MENU, "", self.chkMenu))
        pthDesktop = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation))
        chkDesktop = Switch("On the desktop", desktop.on_desktop(pthDesktop, objPaths.strProfile).exists())
        chkDesktop.toggled.connect(
            lambda blnOn: self.objBridge.attempt(lambda: desktop.set_on_desktop(blnOn, pthDesktop, objPaths))
        )
        pnlPlaces.add(Line("On the desktop", "", chkDesktop))
        self.btnPin = button("Pin it", self._pin)
        self.btnPin.setAccessibleDescription(shown(desktop.ON_BAR))
        blnCan = desktop.can_pin()
        pnlPlaces.add(Line(desktop.ON_BAR, desktop.HOW if blnCan else desktop.BY_HAND, self.btnPin if blnCan else None))
        if not blnCan:
            # It belongs to the page even when it is not shown, so it goes away with it.
            self.btnPin.setParent(self)
            self.btnPin.hide()
        return pnlPlaces

    def _pin(self) -> None:
        """Asks to be pinned, and waits for the answer without holding up the window."""
        lstAnswer: list[desktop.Later] = []
        if not self.objBridge.attempt(lambda: lstAnswer.append(desktop.pin(self.objEngine.objPaths))):
            return
        self.chkMenu.setChecked(True)  # Only something in the menu can be pinned, so it was added.
        self.btnPin.setEnabled(False)
        tmrLook = QTimer(self)

        def look() -> None:
            """Looks if there is an answer."""
            try:
                blnYes = lstAnswer[0]()
            except OSError:
                blnYes = False
            if blnYes is None:
                return
            tmrLook.stop()
            self.btnPin.setEnabled(True)
            strWords = desktop.PINNED if blnYes else f"It was not pinned. {desktop.BY_HAND}"
            self.frmWindow.say(strWords, "good" if blnYes else "")

        tmrLook.timeout.connect(look)
        tmrLook.start(400)

    def _keep(self, strName: str, strValue: str) -> None:
        """Keeps one choice about the look and uses it at once."""
        setattr(self.objEngine.settings.objInterface, strName, strValue)
        self.objBridge.save_soon()
        self.frmWindow.use_theme()

    def _theme(self, strValue: str) -> None:
        """Uses another theme."""
        self._keep("strTheme", strValue)

    def _accent(self, strValue: str) -> None:
        """Uses another accent color, or lets the user mix one."""
        if strValue == OWN:
            strStart = self.objEngine.settings.objInterface.strAccent
            clrPicked = QColorDialog.getColor(
                QColor(strStart if strStart.startswith("#") else "#0071E3"), self.frmWindow, "Accent color"
            )
            if not clrPicked.isValid():
                self.wgtColors.choose(strStart)
                return
            strValue = clrPicked.name()
        self.wgtColors.choose(strValue)
        self._keep("strAccent", strValue)

    def _scene(self, strValue: str) -> None:
        """Uses another landscape, or a picture of the user's own."""
        objOptions = self.objEngine.settings.objInterface
        if strValue == "own":
            strPath, _ = QFileDialog.getOpenFileName(
                self.frmWindow, shown("Choose a picture"), "", "Pictures (*.png *.jpg *.jpeg *.webp)"
            )
            if strPath:
                objOptions.strPicture = strPath
            elif not objOptions.strPicture:
                self.wgtScenes.choose(objOptions.strLandscape)
                return
        self._keep("strLandscape", strValue)

    def _paint_own(self, pntCanvas: QPainter, recBox: QRectF, _strKey: str) -> None:
        """Paints the user's own picture in the row of landscapes."""
        strPath = self.objEngine.settings.objInterface.strPicture
        if strPath:
            tupSize = int(recBox.width()), int(recBox.height())
            pntCanvas.drawPixmap(recBox.topLeft(), sky.picture("day", *tupSize, 0, 2.0, "own", strPath))
        else:
            pntCanvas.fillRect(recBox, theme.color("raised"))
            theme.draw_tile(pntCanvas, QRectF(recBox.center().x() - 15, recBox.center().y() - 15, 30, 30), "image", "blue")

    def _startup(self, blnOn: bool) -> None:
        """Starts the app at sign-in, or no longer."""
        if self.objBridge.attempt(lambda: autostart.set_on(blnOn, self.objEngine.objPaths.strProfile)):
            self.objEngine.settings.objInterface.blnStartWithWindows = blnOn
            self.objBridge.save_soon()

    def _menu(self, blnOn: bool) -> None:
        """Adds the app to the menu of the computer, or takes it out."""
        self.objBridge.attempt(lambda: desktop.set_in_menu(blnOn, self.objEngine.objPaths))

    def _report(self) -> None:
        """Saves a problem report where the user wants it."""
        strPath, _ = QFileDialog.getSaveFileName(
            self.frmWindow, shown("Save a problem report"), "Palworld manager report.zip", "Zip (*.zip)"
        )
        if strPath:
            self.objBridge.run(lambda: report.save(self.objEngine, Path(strPath)), strSaid="Report saved.")


create = Choices
