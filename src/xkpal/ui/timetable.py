"""The timetable on the Automation page: a row for everything that happens at set times, and the dialog to change one."""

from __future__ import annotations

import copy
import time
from collections.abc import Callable
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QCheckBox, QDateEdit, QHBoxLayout, QToolButton, QWidget

from ..core import backup, presets, schedule, text
from ..core.language import shown
from ..core.layout import WINDOWS
from ..core.settings import WEEKDAYS, PlanSettings
from . import theme
from .forms import Choice, Clock, Form, NoWheel, to_time
from .widgets import Ask, Line, Panel, Switch, button, label

if TYPE_CHECKING:
    from .window import Window

NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
WHEN = (("days", "On set days"), ("every", "Again and again"), ("once", "Once"))
WHO = (
    ("always", "Do it anyway"),
    ("wait", "Wait until they are gone"),
    ("empty", "Skip it"),
    ("players", "Only do it then"),
)
# Which kinds need words, and what the field for them is called.
ASKS = {"say": "Message", "command": "Command"}


class Day(NoWheel, QDateEdit):
    """A field for a date, with a calendar."""

    def __init__(self, dtmShown: QDate) -> None:
        """Makes the calendar look like the rest of the app."""
        super().__init__(dtmShown)
        self.setCalendarPopup(True)
        wgtCalendar = self.calendarWidget()
        # Qt paints Saturday and Sunday red, which means something else here.
        for enmDay in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):
            wgtCalendar.setWeekdayTextFormat(enmDay, wgtCalendar.weekdayTextFormat(Qt.DayOfWeek.Monday))
        for strName, strIcon in (("qt_calendar_prevmonth", "chevron-left"), ("qt_calendar_nextmonth", "chevron-right")):
            btnMonth = wgtCalendar.findChild(QToolButton, strName)
            if btnMonth is not None:
                btnMonth.setIcon(QIcon(theme.icon(strIcon, "text", 16, self.devicePixelRatioF())))
        wgtCalendar.setHorizontalHeaderFormat(wgtCalendar.HorizontalHeaderFormat.SingleLetterDayNames)
        wgtCalendar.setMinimumSize(340, 260)


class Days(QWidget):
    """A box to tick for every day of the week."""

    def __init__(self, objTarget: Any, fncChanged: Callable[[], object]) -> None:
        """Shows the days that are chosen in ``lstDays``."""
        super().__init__()
        self._objTarget, self._fncChanged = objTarget, fncChanged
        layMain = QHBoxLayout(self)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(14)
        for strDay, strName in zip(WEEKDAYS, NAMES, strict=True):
            chkBox = QCheckBox(shown(strDay))
            chkBox.setAccessibleName(shown(strName))
            chkBox.setChecked(strDay in objTarget.lstDays)
            chkBox.toggled.connect(lambda blnOn, strDay=strDay: self._set(strDay, blnOn))
            layMain.addWidget(chkBox)
        layMain.addStretch(1)

    def _set(self, strDay: str, blnOn: bool) -> None:
        """Adds or removes one day. They stay in the order of the week."""
        setChosen = {*self._objTarget.lstDays, strDay} if blnOn else {*self._objTarget.lstDays} - {strDay}
        self._objTarget.lstDays = [strName for strName in WEEKDAYS if strName in setChosen]
        self._fncChanged()


class PlanDialog(Ask):
    """Asks what to do and when. Nothing is kept before the button is pressed."""

    def __init__(self, frmWindow: Window, objPlan: PlanSettings, *, blnNew: bool) -> None:
        """Shows an entry, or the start of a new one."""
        super().__init__(frmWindow, "New entry" if blnNew else "Edit entry", "", "Add" if blnNew else "Save")
        self.setMinimumWidth(560)
        self.objEngine, self.objDraft = frmWindow.objEngine, copy.deepcopy(objPlan)
        self.blnDelete = False
        if not self.objDraft.strDate:
            self.objDraft.strDate = QDate.currentDate().addDays(1).toString("yyyy-MM-dd")
        frmRows = self.frmRows = Form(frmWindow.objBridge, blnPlain=True, fncDraft=self._show)
        self.layFields.addWidget(frmRows)
        lstGames = [(objOne.strId, objOne.strName) for objOne in self.objEngine.settings.objGames.lstServers]
        if lstGames or self.objDraft.strServer:
            frmRows.choice(
                "Server", "", self.objDraft, "strServer", (("", "Palworld"), *lstGames), lambda _strId: self._kinds()
            )
        self.cboDo = frmRows.choice("What", "", self.objDraft, "strDo", self._may_do())

        self.txtWords = frmRows.text("Message", "", self.objDraft, "strText", blnWide=True, intLimit=schedule.LONGEST)
        # Every letter counts at once, so that the button right after it already knows.
        self.txtWords.textChanged.connect(self._words)
        self.wgtWords = self.txtWords.parentWidget()
        self.cboPreset = self._presets()
        self.wgtPreset = frmRows.add(Line("Preset", "Your presets are under World settings.", self.cboPreset))
        self.wgtHours = self._row(
            frmRows.number("Back to normal after", "", self.objDraft, "intHours", "hours", strZero="Never")
        )

        # Kept apart from the message until the end, so that neither turns up in the field of the other.
        self.objProgram = SimpleNamespace(strText=self.objDraft.strText if self.objDraft.strDo == "program" else "")
        strKinds = "(*.exe *.bat *.cmd *.ps1)" if WINDOWS else "(*)"
        self.wgtProgram = self._row(self._row(frmRows.file("Program or script", "", self.objProgram, "strText", strKinds)))

        frmRows.choice("When", "", self.objDraft, "strWhen", WHEN)
        self.wgtEvery = self._row(frmRows.number("Every", "", self.objDraft, "intEveryMinutes", "minutes"))
        dtmChosen = QDate.fromString(self.objDraft.strDate, "yyyy-MM-dd")
        self.wgtDay = Day(dtmChosen if dtmChosen.isValid() else QDate.currentDate().addDays(1))
        self.wgtDay.setFixedWidth(172)
        self.wgtDay.setDisplayFormat(shown("MMM d, yyyy"))
        self.wgtDay.dateChanged.connect(lambda dtmNew: self._keep("strDate", dtmNew.toString("yyyy-MM-dd")))
        self.wgtDate = frmRows.add(Line("Date", "", self.wgtDay))
        self.wgtClock = Clock(to_time(self.objDraft.strTime))
        self.wgtClock.setDisplayFormat(shown("h:mm AP"))
        self.wgtClock.setFixedWidth(172)
        self.wgtClock.timeChanged.connect(lambda dtmNew: self._keep("strTime", dtmNew.toString("HH:mm")))
        self.wgtTime = frmRows.add(Line("Time", "", self.wgtClock))
        self.wgtDays = frmRows.add(Line("Days", "", Days(self.objDraft, self._show), blnStacked=True))

        self.wgtWho = self._row(frmRows.choice("If somebody is playing", "", self.objDraft, "strWho", WHO))
        self.wgtWarn = self._row(
            frmRows.number("Warn players", "", self.objDraft, "intWarnMinutes", "minutes before", strZero="No warning")
        )
        self.wgtLate = self._row(
            frmRows.switch("Catch up", "Do it later if this app was closed at that time.", self.objDraft, "blnLate")
        )
        if not blnNew:
            btnDelete = button("Delete", self._delete, "danger")
            btnDelete.setAutoDefault(False)
            self.layButtons.insertWidget(0, btnDelete)
        self._show()

    def _may_do(self) -> tuple[tuple[str, str], ...]:
        """What can be planned for the chosen server."""
        return tuple((schedule.GAME_TITLES if self.objDraft.strServer else schedule.TITLES).items())

    def _kinds(self) -> None:
        """Another server was chosen, which can do other things. What was chosen stays where it can."""
        strDo = self.objDraft.strDo
        self.cboDo.blockSignals(True)
        self.cboDo.clear()
        for strValue, strWords in self._may_do():
            self.cboDo.addItem(shown(strWords), strValue)
        self.cboDo.setCurrentIndex(max(0, self.cboDo.findData(strDo)))
        self.cboDo.blockSignals(False)
        self.objDraft.strDo = str(self.cboDo.currentData())
        self._show()

    @staticmethod
    def _row(wgtControl: QWidget) -> QWidget:
        """The whole row of a field."""
        return wgtControl.parentWidget()

    def _presets(self) -> Choice:
        """A list with every preset. One that was deleted stays in it, and says so."""
        cboMade = Choice()
        lstFound = [objItem.strName for objItem in (*presets.BUILT_IN, *presets.saved(self.objEngine.objPaths.presets))]
        for strName in lstFound:
            cboMade.addItem(shown(strName), strName)
        strNow = self.objDraft.strText if self.objDraft.strDo == "preset" else ""
        if strNow and strNow not in lstFound:
            cboMade.addItem(shown(f"{strNow} (deleted)"), strNow)
        cboMade.setCurrentIndex(max(0, cboMade.findData(strNow)))
        cboMade.setMinimumWidth(200)
        return cboMade

    def _words(self, strWords: str) -> None:
        """Keeps what was typed."""
        self.objDraft.strText = strWords.strip()
        self.lblProblem.hide()

    def _keep(self, strName: str, strValue: str) -> None:
        """Keeps a date or a time."""
        setattr(self.objDraft, strName, strValue)
        self.lblProblem.hide()

    def _show(self) -> None:
        """Shows only what belongs to the choices."""
        objDraft = self.objDraft
        blnPreset, blnTimed = objDraft.strDo == "preset", objDraft.strWhen != "every"
        self.wgtWords.setVisible(objDraft.strDo in ASKS)
        self.wgtWords.lblName.setText(shown(ASKS.get(objDraft.strDo, "Message")))
        self.txtWords.setAccessibleName(shown(ASKS.get(objDraft.strDo, "Message")))
        self.wgtPreset.setVisible(blnPreset)
        self.wgtProgram.setVisible(objDraft.strDo == "program")
        self.wgtHours.setVisible(blnPreset)
        self.wgtEvery.setVisible(not blnTimed)
        self.wgtDate.setVisible(objDraft.strWhen == "once")
        self.wgtTime.setVisible(blnTimed)
        self.wgtDays.setVisible(objDraft.strWhen == "days")
        self.wgtWho.setVisible(objDraft.strDo != "start")
        self.wgtWarn.setVisible(objDraft.strDo in schedule.CLOSING and objDraft.strWho in ("always", "players"))
        self.wgtLate.setVisible(blnTimed)
        self.lblProblem.hide()
        self.frmRows.pnlMain.update()
        self.fit()

    def accept(self) -> None:
        """Closes only when everything is there."""
        if self.objDraft.strDo == "preset":
            self.objDraft.strText = str(self.cboPreset.currentData() or "")
        elif self.objDraft.strDo == "program":
            self.objDraft.strText = self.objProgram.strText
        schedule.tidy(self.objDraft)
        blnStart = backup.starting_world(self.objEngine.backup_folder) is not None
        if strProblem := schedule.problem_in(self.objDraft, time.time(), blnStart=blnStart):
            self.lblProblem.setText(shown(strProblem))
            self.lblProblem.show()
            self.fit()
            return
        super().accept()

    def _delete(self) -> None:
        """Deletes the entry. An event that is on ends first, which the timetable does itself."""
        self.blnDelete = True
        super().accept()


class Entries(Panel):
    """Every entry with its next time, a switch and a button, and one to add more."""

    def __init__(self, frmWindow: Window) -> None:
        """Draws the rows."""
        super().__init__(blnPlain=True)
        self.frmWindow, self.objEngine = frmWindow, frmWindow.objEngine
        self._varDrawn: Any = None
        self.refresh()

    @property
    def _plans(self) -> list[PlanSettings]:
        """The entries in the settings."""
        return self.objEngine.settings.objTimetable.lstPlans

    def refresh(self) -> None:
        """Draws the rows again, but only when one of them says something else."""
        lstRows = [(objPlan.strId, self._title(objPlan), self._about(objPlan), objPlan.blnOn) for objPlan in self._plans]
        if lstRows == self._varDrawn:
            return
        self._varDrawn = lstRows
        self.empty()
        for objPlan, (_strId, strTitle, strAbout, blnOn) in zip(self._plans, lstRows, strict=True):
            self.add(Line(strTitle, strAbout, self._controls(objPlan, strTitle, blnOn)))
        if not lstRows:
            self.add(label("Nothing is planned yet.", "soft"))
        self.btnAdd = button("Add", self._add)
        self.add_row(self.btnAdd, 1, blnJoined=not lstRows)

    def _title(self, objPlan: PlanSettings) -> str:
        """What an entry does."""
        strTitle = schedule.title_for(self.objEngine.settings, objPlan)
        return f"{strTitle}, for {text.duration(objPlan.intHours * 3600)}" if self._is_event(objPlan) else strTitle

    @staticmethod
    def _is_event(objPlan: PlanSettings) -> bool:
        """Says if it changes the world settings only for a while."""
        return objPlan.strDo == "preset" and objPlan.intHours > 0

    def _about(self, objPlan: PlanSettings) -> str:
        """When it happens, when that is next, and why it was left out the last time."""
        strWhen = schedule.plan_words(objPlan)
        objPart = self.objEngine.objFeatures.get("timetable")
        if objPart is None or not objPlan.blnOn:
            return strWhen
        dblDue, objMark = objPart.dicDue.get(objPlan.strId), objPart.dicMarks.get(objPlan.strId)
        lstSaid = [strWhen]
        if objMark is not None and objMark.dblUntil:
            lstSaid.append(f"On until {text.when(objMark.dblUntil, blnInside=True)}")
        elif dblDue is not None and objPlan.strWhen != "once":
            lstSaid.append(f"Next: {text.when(dblDue)}")
        elif dblDue is None and objMark is not None and objMark.dblDone and not objMark.strNote:
            lstSaid.append("Done")
        if objMark is not None and objMark.strNote:
            lstSaid.append(f"Left out the last time: {objMark.strNote}")
        return "\n".join(shown(strPart) for strPart in lstSaid)

    def _controls(self, objPlan: PlanSettings, strTitle: str, blnOn: bool) -> QWidget:
        """The button and the switch at the end of a row."""
        wgtBox = QWidget()
        layMain = QHBoxLayout(wgtBox)
        layMain.setContentsMargins(0, 0, 0, 0)
        layMain.setSpacing(14)
        btnEdit = button("Edit", lambda: self._edit(objPlan))
        btnEdit.setAccessibleName(shown(f"Edit {strTitle}"))
        layMain.addWidget(btnEdit)
        chkOn = Switch(strTitle, blnOn)
        chkOn.toggled.connect(lambda blnNow: self._turn(objPlan, blnNow))
        layMain.addWidget(chkOn)
        return wgtBox

    def _keep(self) -> None:
        """Saves the entries and lets the timetable look at them."""
        self.frmWindow.objBridge.save_soon()
        self.refresh()

    def _turn(self, objPlan: PlanSettings, blnOn: bool) -> None:
        """Turns one entry on or off."""
        objPlan.blnOn = blnOn
        self.frmWindow.objBridge.save_soon()

    def _add(self) -> None:
        """Asks for a new entry."""
        frmNew = PlanDialog(self.frmWindow, PlanSettings(strId=uuid4().hex, strDo="restart"), blnNew=True)
        if frmNew.exec():
            self._plans.append(frmNew.objDraft)
            self._keep()

    def _edit(self, objPlan: PlanSettings) -> None:
        """Changes or deletes an entry."""
        frmEdit = PlanDialog(self.frmWindow, objPlan, blnNew=False)
        if not frmEdit.exec():
            return
        intPlace = next((intIndex for intIndex, objOne in enumerate(self._plans) if objOne.strId == objPlan.strId), None)
        if intPlace is None:
            return
        if frmEdit.blnDelete:
            del self._plans[intPlace]
        else:
            self._plans[intPlace] = frmEdit.objDraft
        self._keep()
