"""What the app does by itself. Everything here is off until it is turned on."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ...core import gamecopies, presets
from ...core.language import shown
from ...core.settings import WEEKDAYS
from ..forms import Choice, Clock, FeatureForm, Form, Lines, to_time
from ..timetable import NAMES, Days, Entries
from ..widgets import Line, Page, button, label

if TYPE_CHECKING:
    from ..window import Window

OFF = "Not set"


class Times(QWidget):
    """The times of day a restart happens."""

    def __init__(self, objTarget, varChanged) -> None:
        """Shows a time field for every time in the settings."""
        super().__init__()
        self._objTarget, self._varChanged = objTarget, varChanged
        self._layMain = QHBoxLayout(self)
        self._layMain.setContentsMargins(0, 0, 0, 0)
        self._layMain.setSpacing(8)
        self._draw()

    def _draw(self) -> None:
        """Draws every time again."""
        from ..widgets import clear

        clear(self._layMain)
        for intIndex, varMoment in enumerate(self._objTarget.lstTimes):
            objField = Clock(to_time(varMoment))
            objField.setDisplayFormat(shown("h:mm AP"))
            objField.setKeyboardTracking(False)
            objField.setAccessibleName(shown(f"Restart time {intIndex + 1}"))
            objField.setFixedWidth(112)
            objField.timeChanged.connect(lambda varTime, intIndex=intIndex: self._set(intIndex, varTime.toString("HH:mm")))
            self._layMain.addWidget(objField)
            if len(self._objTarget.lstTimes) > 1:
                btnRemove = button("Remove", lambda intIndex=intIndex: self._remove(intIndex), "link")
                btnRemove.setAccessibleName(shown(f"Remove restart time {intIndex + 1}"))
                self._layMain.addWidget(btnRemove)
        if len(self._objTarget.lstTimes) < 4:
            self._layMain.addWidget(button("Add time", self._add))
        self._layMain.addStretch(1)

    def _set(self, intIndex: int, strValue: str) -> None:
        """Keeps a changed time."""
        self._objTarget.lstTimes[intIndex] = strValue
        self._varChanged()

    def _add(self) -> None:
        """Adds a time."""
        self._objTarget.lstTimes.append("16:00")
        self._varChanged()
        self._draw()

    def _remove(self, intIndex: int) -> None:
        """Removes a time."""
        del self._objTarget.lstTimes[intIndex]
        self._varChanged()
        self._draw()


class Automation(Page):
    """The page with everything the app can do by itself."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page, one group for every feature."""
        super().__init__("Automation", "")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.wgtEntries: Entries | None = None
        fncBuilders = (
            self._crash,
            self._backups,
            self._restarts,
            self._timetable,
            self._memory,
            self._saves,
            self._world_check,
            self._sleep,
            self._messages,
            self._themes,
        )
        if self.objEngine.distant:
            fncBuilders = (self._messages,)
            self.add(label("Backups, restarts and updates have to be set up on the computer that runs the server.", "soft"))
        # Close together, so what is off reads as one short list.
        self.layParts = QVBoxLayout()
        self.layParts.setSpacing(10)
        self.layBody.addLayout(self.layParts)
        for fncBuild in fncBuilders:
            fncBuild()
        self.finish()

    def _form(self, strFeatureId: str) -> Form:
        """Starts the group of one feature."""
        pnlForm = FeatureForm(self.objBridge, strFeatureId)
        self.layParts.addWidget(pnlForm)
        return pnlForm.pnlInside

    def _crash(self) -> None:
        """What to do after a crash."""
        pnlForm, objOptions = self._form("crash_restart"), self.objEngine.settings.objCrash
        pnlForm.number(
            "Give up after", "Stops trying when the server keeps failing.", objOptions, "intMaxRestarts", "restarts"
        )
        pnlForm.number("Within", "Only failures in this period count.", objOptions, "intWindowMinutes", "minutes")
        pnlForm.number(
            "Restart when it stops answering for",
            "Catches a server that is open but stuck.",
            objOptions,
            "intFrozenMinutes",
            "minutes",
            strZero="Never",
        )
        pnlForm.switch(
            "Also restart after a normal close",
            "",
            objOptions,
            "blnRestartAfterCleanExit",
        )

    def _backups(self) -> None:
        """When to back up and how much to keep."""
        pnlForm, objOptions = self._form("backups"), self.objEngine.settings.objBackup
        pnlForm.number("Back up every", "", objOptions, "intEveryMinutes", "minutes")
        lstCount, lstDays = [], []

        def show(strKeep: str) -> None:
            """Shows the fields that belong to the chosen way of keeping backups."""
            for varItem in (*lstCount, *lstDays):
                varItem.setVisible(strKeep == "count")

        pnlForm.choice(
            "Keep",
            "All of two days, one a day for a month, then one a month. Yours stay until you delete them.",
            objOptions,
            "strKeep",
            (("spread", "Fewer as they get older"), ("count", "Newest only")),
            show,
        )
        lstCount.append(pnlForm.number("How many", "", objOptions, "intKeepCount", "backups").parentWidget())
        lstDays.append(
            pnlForm.number(
                "Delete after", "The newest one is always kept.", objOptions, "intKeepDays", "days", strZero="Never"
            ).parentWidget()
        )
        show(objOptions.strKeep)
        pnlForm.switch("Back up before every restart", "", objOptions, "blnBeforeRestart")
        pnlForm.switch(
            "Only while the server is running", "A stopped world does not change.", objOptions, "blnOnlyWhenRunning"
        )
        pnlForm.switch(
            "Only after somebody played",
            "The last backup has everything until then.",
            objOptions,
            "blnOnlyWhenPlayed",
        )
        self.btnMakers = button("Change", lambda: self.frmWindow.open("backups"), "link")
        self.wgtMakers = Line("Palworld makes copies too", "They are beside the world, on the same disk.", self.btnMakers)
        pnlForm.add(self.wgtMakers)

    def _restarts(self) -> None:
        """When to restart."""
        pnlForm, objOptions = self._form("scheduled_restart"), self.objEngine.settings.objRestart
        lstDaily: list[QWidget] = []
        lstHours: list[QWidget] = []

        def show(strMode: str) -> None:
            """Shows the fields that belong to the chosen way of restarting."""
            for wgtItem in lstDaily:
                wgtItem.setVisible(strMode == "daily")
            for wgtItem in lstHours:
                wgtItem.setVisible(strMode == "interval")

        pnlForm.choice(
            "Restart", "", objOptions, "strMode", (("daily", "At set times"), ("interval", "Every few hours")), show
        )
        lstDaily.append(pnlForm.add(Line("Times", "", Times(objOptions, self.objBridge.save_soon), blnStacked=True)))
        lstDaily.append(pnlForm.add(Line("Days", "", Days(objOptions, self.objBridge.save_soon), blnStacked=True)))
        lstHours.append(pnlForm.number("Restart every", "", objOptions, "dblEveryHours", "hours").parentWidget())
        pnlForm.number(
            "Warn players",
            "They see a countdown in the game.",
            objOptions,
            "intWarnMinutes",
            "minutes before",
            strZero="No warning",
        )
        pnlForm.switch("Wait until nobody is playing", "", objOptions, "blnWaitUntilEmpty")
        show(objOptions.strMode)

    def _timetable(self) -> None:
        """Everything that happens at set times."""
        self.wgtEntries = Entries(self.frmWindow)
        self._form("timetable").add(self.wgtEntries)

    def showEvent(self, evtShown: QShowEvent) -> None:
        """Looks who makes backups each time the page opens."""
        if not self.objEngine.distant:
            self.wgtMakers.setVisible(gamecopies.makers(self.objEngine) == gamecopies.BOTH)
        super().showEvent(evtShown)

    def refresh(self) -> None:
        """Brings the times in the timetable up to date."""
        if self.wgtEntries is not None:
            self.wgtEntries.refresh()

    def _memory(self) -> None:
        """When to restart because of memory use."""
        pnlForm, objOptions = self._form("memory_guard"), self.objEngine.settings.objMemory
        pnlForm.number("Limit", "Palworld needs at least 8 GB, and 16 GB is better.", objOptions, "dblLimitGb", "GB")
        pnlForm.number("Only after it stays above for", "", objOptions, "intMinutes", "minutes")
        pnlForm.number("Warn players", "", objOptions, "intWarnMinutes", "minutes before", strZero="No warning")

    def _saves(self) -> None:
        """What to do when the world is no longer saved."""
        pnlForm, objOptions = self._form("save_watch"), self.objEngine.settings.objSaveWatch
        pnlForm.number("Tell me after", "", objOptions, "intMinutes", "minutes without a save")
        pnlForm.switch("Restart the server too", "Anything since the last good save is lost.", objOptions, "blnRestart")

    def _world_check(self) -> None:
        """Looking at the world before the server opens it."""
        strText = "If nothing helps, the server stays off."
        self._form("world_check").add(label(strText, "soft"))

    def _sleep(self) -> None:
        """When to stop an empty server."""
        pnlForm, objOptions = self._form("sleep"), self.objEngine.settings.objSleep
        pnlForm.number("Close when empty for", "", objOptions, "intMinutes", "minutes")
        pnlForm.switch(
            "Wake when someone joins",
            "They can join about a minute later.",
            objOptions,
            "blnWakeOnJoin",
        )

    def _messages(self) -> None:
        """Messages that repeat, and the welcome."""
        pnlForm, objOptions = self._form("messages"), self.objEngine.settings.objMessages
        pnlForm.text(
            "Welcome",
            "{name} becomes the player's name.",
            objOptions,
            "strWelcome",
            blnWide=True,
            intLimit=200,
        )
        wgtLines = Lines(
            objOptions.lstLines, "Message", lambda lstNew: self._lines(objOptions, "lstLines", lstNew), "Add message"
        )
        pnlForm.add(Line("Repeat these", "One at a time, in order, while someone is playing.", wgtLines, blnStacked=True))
        pnlForm.number("One message every", "", objOptions, "intEveryMinutes", "minutes")
        if self.objEngine.distant:
            return
        wgtCommands = Lines(
            objOptions.lstCommands, "Command", lambda lstNew: self._lines(objOptions, "lstCommands", lstNew), "Add command"
        )
        pnlForm.add(
            Line(
                "Run these commands", "They need RCON, which is under World settings, Network.", wgtCommands, blnStacked=True
            )
        )
        pnlForm.number("Run every", "", objOptions, "intCommandMinutes", "minutes")

    def _lines(self, objTarget, strName: str, lstNew: list[str]) -> None:
        """Keeps a changed list of lines."""
        if getattr(objTarget, strName) != lstNew:
            setattr(objTarget, strName, lstNew)
            self.objBridge.save_soon()

    def _themes(self) -> None:
        """Which preset to use on which day."""
        pnlForm = self._form("theme_days")
        pnlForm.add(label("Needs scheduled restarts.", "soft"))
        dicChosen = self.objEngine.settings.dicThemes
        lstFound = [objItem.strName for objItem in (*presets.BUILT_IN, *presets.saved(self.objEngine.objPaths.presets))]
        for strDay, strName in zip(WEEKDAYS, NAMES, strict=True):
            cboBox = Choice()
            cboBox.addItem(shown(OFF), "")
            for strPreset in lstFound:
                cboBox.addItem(shown(strPreset), strPreset)
            if dicChosen.get(strDay) and dicChosen[strDay] not in lstFound:
                cboBox.addItem(shown(f"{dicChosen[strDay]} (deleted)"), dicChosen[strDay])
            cboBox.setCurrentIndex(max(0, cboBox.findData(dicChosen.get(strDay, ""))))
            cboBox.setMinimumWidth(200)
            cboBox.currentIndexChanged.connect(
                lambda _, strDay=strDay, cboBox=cboBox: self._theme(strDay, cboBox.currentData())
            )
            pnlForm.add(Line(strName, "", cboBox))

    def _theme(self, strDay: str, strPreset: str) -> None:
        """Keeps the preset for one day."""
        if strPreset:
            self.objEngine.settings.dicThemes[strDay] = strPreset
        else:
            self.objEngine.settings.dicThemes.pop(strDay, None)
        self.objBridge.save_soon()


create = Automation
