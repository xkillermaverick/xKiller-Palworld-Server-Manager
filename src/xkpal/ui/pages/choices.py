"""How this app looks and behaves."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QStandardPaths, QTimer
from PySide6.QtWidgets import QFileDialog

from ...core import administrator, autostart, desktop, language, report
from ...core.language import shown
from ...core.layout import MAC, WINDOWS
from ..forms import Form
from ..languages import missing_letters
from ..links import show_place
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

        pnlBehave = Form(self.objBridge, "Opening and closing")
        chkStartup = Switch("Open at sign-in", autostart.is_on(self.objEngine.objPaths.strProfile))
        chkStartup.toggled.connect(self._startup)
        strWhere = "macOS lists it under System Settings, General, Login Items." if MAC else ""
        pnlBehave.add(Line("Open at sign-in", strWhere, chkStartup))
        pnlBehave.switch("Start minimized", "As an icon next to the clock.", objOptions, "blnStartMinimized")
        pnlBehave.switch("Start screen", "The logo while the app opens.", objOptions, "blnStartScreen")
        chkKeep = pnlBehave.switch(
            "Keep running in the background",
            "Backups and restarts only happen while the app is running.",
            objOptions,
            "blnCloseToTray",
        )
        if WINDOWS:
            chkAdmin = pnlBehave.switch(
                "Run as administrator",
                "Hardly ever needed.",
                objOptions,
                "blnAsAdministrator",
            )
            self.objBridge.run(administrator.may_ask, chkAdmin.setEnabled)
        self.add(pnlBehave)
        # With a service, closing the window leaves everything to that.
        self.pnlAlone = Unattended(frmWindow, lambda blnOn: chkKeep.parentWidget().setVisible(not blnOn))
        self.add(self.pnlAlone)
        self.add(self._places())

        pnlCare = Card("Help", "Leaves out addresses, player IDs and passwords.")
        pnlCare.add_row(
            button("Save report", self._report),
            button(
                "Open app folder",
                lambda: show_place(self.objEngine.objPaths.pthRoot),
            ),
            1,
        )
        self.add(pnlCare)
        pnlPartners = Form(self.objBridge, "")
        pnlPartners.switch(
            "Show partner offers",
            "A hint at paid links on xkillerclan.com, where the app suggests something to buy.",
            objOptions,
            "blnPartners",
        )
        self.add(pnlPartners)
        self.finish()

    def shown(self) -> None:
        """Another program can change the service, so it is looked at each time the page opens."""
        self.pnlAlone.look()

    def _languages(self) -> Form:
        """The language of the window. The names are written as the people who speak them write them."""
        pnlLanguage = Form(self.objBridge)
        objOptions = self.objEngine.settings.objInterface
        strOwn = language.NAMES[language.of_computer()]
        pnlLanguage.choice(
            "Language",
            "The log stays in English.",
            objOptions,
            "strLanguage",
            [("auto", f"System language: {strOwn}"), *language.NAMES.items()],
            # The page this list is on is made again, so that has to wait until the list is closed.
            lambda _: QTimer.singleShot(0, self.frmWindow, self.frmWindow.use_language),
        )
        pnlLanguage.choice(
            "Language of messages",
            "Alerts, bots and what the app says in the game.",
            objOptions,
            "strTold",
            [("app", "Same as the app"), *language.NAMES.items()],
        )
        if strMissing := missing_letters():
            pnlLanguage.add(label(strMissing, "warn"))
        pnlLanguage.add_row(button("Improve a translation", self._correct), 1)
        return pnlLanguage

    def _correct(self) -> None:
        """Opens a file for the user's own words, which count before the ones of the app."""
        strCode = language.current()
        if strCode == language.ENGLISH:
            self.frmWindow.say("Choose another language first. English is what the others are made from.")
            return
        if self.objBridge.attempt(lambda: language.own_file(strCode, self.objEngine.objPaths.languages)):
            show_place(self.objEngine.objPaths.languages)
            self.frmWindow.say(f"Write your own words in {strCode}.json. They are used when the app opens again.")

    def _places(self) -> Group:
        """Where the app can be opened from: the menu, the desktop and the taskbar."""
        objPaths = self.objEngine.objPaths
        pnlPlaces = Group("Shortcuts", "With the app's own logo and name.")
        self.chkMenu = Switch(desktop.IN_MENU, desktop.in_menu(objPaths.strProfile))
        self.chkMenu.toggled.connect(self._menu)
        pnlPlaces.add(Line(desktop.IN_MENU, "", self.chkMenu))
        pthDesktop = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DesktopLocation))
        chkDesktop = Switch("On the desktop", desktop.on_desktop(pthDesktop, objPaths.strProfile).exists())
        chkDesktop.toggled.connect(
            lambda blnOn: self.objBridge.attempt(lambda: desktop.set_on_desktop(blnOn, pthDesktop, objPaths))
        )
        pnlPlaces.add(Line("On the desktop", "", chkDesktop))
        self.btnPin = button("Pin", self._pin)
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
            self.frmWindow, shown("Save report"), "Palworld manager report.zip", "Zip (*.zip)"
        )
        if strPath:
            self.objBridge.run(lambda: report.save(self.objEngine, Path(strPath)), strSaid="Report saved.")


create = Choices
