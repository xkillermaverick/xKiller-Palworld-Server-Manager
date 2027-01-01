"""One line for each server, with a small view of it under its own sky, and the questions that go with several of them."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QPainter, QPainterPath, QPaintEvent, QResizeEvent
from PySide6.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QLineEdit, QScrollArea, QVBoxLayout, QWidget

from ..core import text
from ..core.engine import State
from ..core.language import Name, shown
from ..core.linked.code import LinkError
from ..core.linked.copying import RIGHTS, Part
from ..core.linked.line import Reach
from ..core.linked.spare import Spare
from ..core.linked.turns import Job, Step, Turn
from ..core.paths import clean_profile
from ..core.schedule import every
from . import scenery
from .forms import Choice
from .widgets import EDGE, Ask, Switch, button, label, row, set_role

if TYPE_CHECKING:
    from ..core.linked.copying import Difference
    from ..core.parts.servers import Server, Servers
    from .window import Window

# Below these widths a line leaves out what matters least: first what comes next, then the memory, then the speed.
ROOM = (("next", 780), ("memory", 680), ("speed", 610), ("players", 500))
NARROWEST = 400  # The line without any reading.
WARNINGS = (0, 1, 5, 10, 15, 30)
# Minutes a server is watched after its update, before the others follow.
WATCHES = (10, 30, 60, 360, 1440)
# How often a spare server gets a copy, and after how many minutes of silence it opens.
SPARE_HOURS = (1, 3, 6, 12, 24)
SPARE_SILENT = (0, 5, 10, 30, 60)
PARTS = {Part.WORLD: "World settings", Part.SPEED: "Speed", Part.MODS: "Mods"}
STEP_WORDS = {
    Step.WAITING: "Waiting for its turn.",
    Step.WORKING: "Working on it.",
    Step.DONE: "Done.",
    Step.FAILED: "Failed.",
    Step.LEFT_OUT: "Left alone.",
}
STEP_ROLES = {Step.DONE: "good", Step.FAILED: "bad", Step.WORKING: "busy"}


def sky_of(objServer: Server) -> str:
    """The sky that fits a server, the same as on its own dashboard."""
    match objServer.enmReach:
        case Reach.HERE:
            strState = str(objServer.dicState.get("state", ""))
            enmState = State(strState) if strState in State else State.AWAY
            return scenery.mood(enmState, bool(objServer.dicState.get("asleep")))
        case Reach.CLOSED:
            return "asleep"
        case Reach.LOOKING:
            return "dawn"
        case _:
            return "storm"


def words_of(objServer: Server) -> tuple[str, str]:
    """How a server is doing in one sentence, and how that sentence should look."""
    if objServer.enmReach is Reach.LOOKING:
        return "Looking for it.", "soft"
    # This window can not be closed: its own part for the others is just not ready yet.
    if objServer.enmReach is Reach.CLOSED and objServer.blnThis:
        return "Looking for it.", "soft"
    if objServer.enmReach is Reach.CLOSED:
        return "Its window is closed, so nothing watches it.", "soft"
    if objServer.enmReach is not Reach.HERE:
        return objServer.strProblem or "It cannot be reached.", "warn" if objServer.enmReach is Reach.AWAY else "bad"
    dicState = objServer.dicState
    if dicJob := dicState.get("job"):
        strPercent = f", {dicJob['percent']:.0f}%" if dicJob.get("percent") else ""
        return f"{dicJob.get('name', 'Working')}{strPercent}.", "busy"
    if dicState.get("paused") and not dicState.get("running"):
        return f"Paused. {dicState['paused']}", "warn"
    if dicState.get("asleep"):
        return "Asleep until somebody joins.", "soft"
    if dicState.get("running") and dicState.get("link") == "ready":
        return "Running.", "good"
    if dicState.get("running"):
        return "Running, but it does not answer yet.", "warn"
    return f"{dicState.get('words', 'Closed')}.", "soft"


# What a server is called while nobody has given it a name, from core/parts/servers.py.
UNNAMED = ("First server", "Linked server")


class View(QWidget):
    """A small picture of the server's landscape. Its sky says how the server is doing, and so do the words beside it."""

    def __init__(self, strLandscape: str) -> None:
        """Starts under the first light of the day."""
        super().__init__()
        self._strLandscape, self._strMood = strLandscape, "dawn"
        self.setFixedSize(92, 56)

    def show_mood(self, strMood: str) -> None:
        """Changes the sky."""
        if strMood != self._strMood:
            self._strMood = strMood
            self.update()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the picture with round corners."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        shpFrame = QPainterPath()
        shpFrame.addRoundedRect(QRectF(self.rect()), 9, 9)
        pntCanvas.setClipPath(shpFrame)
        pixView = scenery.picture(
            self._strMood, self.width(), self.height(), 0, self.devicePixelRatioF(), self._strLandscape
        )
        pntCanvas.drawPixmap(0, 0, pixView)


class Reading(QWidget):
    """A number with what it counts under it."""

    def __init__(self, strName: str, intWide: int) -> None:
        """Starts without a number."""
        super().__init__()
        self.setFixedWidth(intWide)
        self.lblValue = label("", "name", blnWrap=False)
        self.lblName = label(strName, "soft", blnWrap=False)
        layColumn = QVBoxLayout(self)
        layColumn.setContentsMargins(0, 0, 0, 0)
        layColumn.setSpacing(1)
        layColumn.addStretch(1)
        layColumn.addWidget(self.lblValue)
        layColumn.addWidget(self.lblName)
        layColumn.addStretch(1)

    def tell(self, strValue: str, strName: str = "") -> None:
        """Shows a number. Without one its place stays empty, so the columns stay in line."""
        self.lblValue.setText(shown(strValue))
        if strName:
            self.lblName.setText(shown(strName))
        self.lblName.setVisible(bool(strValue))


class ServerLine(QWidget):
    """One server: its mark, its view, its name and how it is doing, a few numbers, and what can be done with it."""

    def __init__(
        self,
        objServer: Server,
        strScene: str,
        fncPicked: Callable[[str, bool], object],
        fncOpen: Callable[[str], object],
        fncMore: Callable[[str, QWidget], object],
    ) -> None:
        """Builds the line. ``show`` fills it, as often as something changes."""
        super().__init__()
        self.strId = objServer.strId
        self.chkPicked = QCheckBox()
        self.chkPicked.toggled.connect(lambda blnOn: fncPicked(self.strId, blnOn))
        self.wgtView = View(strScene)
        self.lblName = label("", "name")
        self.lblState = label("", "soft")
        self.lblWhere = label("", "soft")
        layWords = QVBoxLayout()
        layWords.setSpacing(1)
        for lblOne in (self.lblName, self.lblState, self.lblWhere):
            layWords.addWidget(lblOne)
        self.dicReadings = {
            "players": Reading("players", 66),
            "speed": Reading("FPS", 48),
            "memory": Reading("memory", 66),
            "next": Reading("", 116),
        }
        self.btnOpen = button("Open", lambda: fncOpen(self.strId))
        self.btnMore = button("More", lambda: fncMore(self.strId, self.btnMore))
        layMain = QHBoxLayout(self)
        layMain.setContentsMargins(EDGE[0], EDGE[1] + 1, EDGE[2], EDGE[3] + 1)
        layMain.setSpacing(12)
        layMain.addWidget(self.chkPicked)
        layMain.addWidget(self.wgtView)
        layMain.addLayout(layWords, 1)
        for wgtReading in self.dicReadings.values():
            layMain.addWidget(wgtReading)
        layMain.addWidget(self.btnOpen)
        layMain.addWidget(self.btnMore)
        self.show_server(objServer, None)

    def show_server(self, objServer: Server, objTurn: Turn | None) -> None:
        """Shows the server as it is now, or how far it is in the round that is going on."""
        dicState = objServer.dicState
        # A name somebody gave stays as it is.
        blnNamed = objServer.strTitle not in UNNAMED
        self.lblName.setText(objServer.strTitle if blnNamed else shown(objServer.strTitle))
        self.lblWhere.setText(shown(objServer.strWhere))
        self.wgtView.show_mood(sky_of(objServer))
        if objTurn is not None:
            strNote = f"{objTurn.strNote.rstrip('.')}." if objTurn.strNote else ""
            strWords, strRole = strNote or STEP_WORDS[objTurn.enmStep], STEP_ROLES.get(objTurn.enmStep, "soft")
        else:
            strWords, strRole = words_of(objServer)
        self.lblState.setText(shown(strWords))
        set_role(self.lblState, strRole)
        blnAnswers = bool(dicState.get("running")) and dicState.get("link") == "ready"
        self.dicReadings["players"].tell(f"{dicState['players']} of {dicState['most']}" if blnAnswers else "")
        self.dicReadings["speed"].tell(str(dicState["frames"]) if blnAnswers else "")
        self.dicReadings["memory"].tell(text.size(dicState["memory"]) if dicState.get("memory") else "")
        lstNext = [
            (dblAt, strWhat)
            for strKey, strWhat in (("restart", "Next restart"), ("backup", "Next backup"))
            if (dblAt := dicState.get(strKey))
        ]
        dblAt, strWhat = min(lstNext, default=(0.0, ""))
        self.dicReadings["next"].tell(text.when(dblAt) if dblAt else "", strWhat)
        for wgtControl, strWhy in ((self.chkPicked, "Select"), (self.btnOpen, "Open"), (self.btnMore, "More about")):
            wgtControl.setAccessibleName(shown(f"{strWhy} {objServer.strTitle}"))
        # This window is open already. Its button keeps its place, so that everything stays in line.
        self.btnOpen.setEnabled(not objServer.blnThis and (objServer.blnHere or objServer.enmReach is Reach.HERE))

    def set_picked(self, blnOn: bool) -> None:
        """Shows the mark without telling anybody."""
        self.chkPicked.blockSignals(True)
        self.chkPicked.setChecked(blnOn)
        self.chkPicked.blockSignals(False)

    def minimumSizeHint(self) -> QSize:
        """Says that the line can be narrow, because it leaves out readings then."""
        return QSize(NARROWEST, super().minimumSizeHint().height())

    def resizeEvent(self, evtQt: QResizeEvent) -> None:
        """Leaves out what does not fit."""
        super().resizeEvent(evtQt)
        for strName, intLeast in ROOM:
            self.dicReadings[strName].setVisible(self.width() >= intLeast)


# Questions


def _field(objDialog: Ask, strTitle: str, wgtField: QWidget, strText: str = "") -> None:
    """Adds a named field to a question."""
    lblTitle = label(strTitle, "name")
    lblTitle.setBuddy(wgtField)
    wgtField.setAccessibleName(shown(strTitle))
    objDialog.layFields.addWidget(lblTitle)
    objDialog.layFields.addWidget(wgtField)
    if strText:
        objDialog.layFields.addWidget(label(strText, "soft"))
    objDialog.layFields.addSpacing(6)


@dataclass(slots=True)
class How:
    """How several servers do a job."""

    dicWith: dict[str, Any] = field(default_factory=dict)
    intTogether: int = 1
    blnStop: bool = True
    # Which one goes first, and for how many minutes it is watched before the others follow. 0 means not at all.
    intFirst: int = 0
    intWatch: int = 0
    blnBack: bool = True


def _switched(objDialog: Ask, strTitle: str, blnOn: bool, strText: str = "") -> Switch:
    """Adds a line with a switch to a question."""
    chkLine = Switch(strTitle, blnOn)
    wgtLine = QWidget()
    layLine = row(label(strTitle, "name"), chkLine)
    layLine.setContentsMargins(0, 0, 0, 0)
    wgtLine.setLayout(layLine)
    objDialog.layFields.addWidget(wgtLine)
    if strText:
        objDialog.layFields.addWidget(label(strText, "soft"))
    return chkLine


def ask_round(wgtParent: QWidget, objJob: Job, lstNames: Sequence[str]) -> How | None:
    """Asks how several servers should do a job: what it needs, how many at once, and if a mistake ends the round."""
    strMany = lstNames[0] if len(lstNames) == 1 else f"{len(lstNames)} servers"
    if objJob.strId == "say":
        strTitle, strAction = f"Message the players of {strMany}", "Send"
    else:
        strTitle, strAction = f"{objJob.strTitle} {strMany}?", objJob.strTitle
    strText = "" if len(lstNames) == 1 else f"{', '.join(lstNames[:-1])} and {lstNames[-1]}."
    objDialog = Ask(wgtParent, strTitle, strText, strAction)
    txtMessage = QLineEdit()
    if objJob.strId == "say":
        txtMessage.setMaxLength(300)
        txtMessage.setPlaceholderText(shown("The server restarts in ten minutes"))
        _field(objDialog, "Message", txtMessage)
        txtMessage.textChanged.connect(lambda strNow: objDialog.btnGo.setEnabled(bool(strNow.strip())))
        objDialog.btnGo.setEnabled(False)
        txtMessage.setFocus()
    cboWarn = Choice()
    if objJob.blnWarns:
        for intMinutes in WARNINGS:
            cboWarn.addItem(shown(f"{text.count(intMinutes, 'minute')} before" if intMinutes else "No warning"), intMinutes)
        _field(objDialog, "Warn players", cboWarn, "Only when somebody is playing.")
    cboFirst, cboWatch, cboPace = Choice(), Choice(), Choice()
    chkBack = chkStop = None
    if len(lstNames) > 1 and objJob.strId == "update":
        cboFirst.addItem(shown("No"), -1)
        for intAt, strName in enumerate(lstNames):
            cboFirst.addItem(Name(strName), intAt)
        _field(objDialog, "Try it on one first", cboFirst, "The others follow only when it stays healthy.")
        for intMinutes in WATCHES:
            cboWatch.addItem(shown(text.duration(intMinutes * 60)), intMinutes)
        _field(objDialog, "Watch it for", cboWatch)
        strAlso = "To the world from before the update too. A backup is made first."
        chkBack = _switched(objDialog, "Go back if it breaks", True, strAlso)
        # The list with its name, the gap below it, and the switch with its words.
        intAll = objDialog.layFields.count()
        lstLater = [objDialog.layFields.itemAt(intAt) for intAt in range(intAll - 5, intAll)]

        def chosen() -> None:
            """Only a first server is watched."""
            for objItem in lstLater:
                if (wgtPart := objItem.widget()) is not None:
                    wgtPart.setVisible(cboFirst.currentData() >= 0)
            objDialog.fit()

        cboFirst.currentIndexChanged.connect(chosen)
        chosen()
    if len(lstNames) > 1:
        cboPace.addItem(shown("One by one"), 1)
        for intCount in (2, 3, 5):
            if intCount < len(lstNames):
                cboPace.addItem(shown(f"{intCount} at a time"), intCount)
        cboPace.addItem(shown("All at once"), 0)
        # A message is there in a moment, so nobody has to wait for the others.
        cboPace.setCurrentIndex(cboPace.count() - 1 if objJob.strId in ("say", "save") else 0)
        strWhy = "Players can stay on the others meanwhile." if objJob.strId in ("restart", "update", "stop") else ""
        _field(objDialog, "Pace", cboPace, strWhy)
        chkStop = _switched(objDialog, "Stop on errors", True)
    if objDialog.exec() != Ask.DialogCode.Accepted:
        return None
    dicWith: dict[str, Any] = {}
    if objJob.strId == "say":
        dicWith["message"] = txtMessage.text().strip()
    if objJob.blnWarns:
        dicWith["minutes"] = cboWarn.currentData()
    objHow = How(dicWith, int(cboPace.currentData() or 0) if len(lstNames) > 1 else 1)
    if chkStop is not None:
        objHow.blnStop = chkStop.isChecked()
    if chkBack is not None and cboFirst.currentData() >= 0:
        objHow.intFirst, objHow.intWatch = cboFirst.currentData(), cboWatch.currentData()
        objHow.blnBack = chkBack.isChecked()
    return objHow


def ask_name(wgtParent: QWidget, objServer: Server, lstGroups: Sequence[str]) -> tuple[str, str] | None:
    """Asks for another name and a group."""
    objDialog = Ask(wgtParent, "Name and group", "Only for this page.", "Save")
    txtName = QLineEdit(objServer.strTitle)
    txtName.setMaxLength(60)
    _field(objDialog, "Name", txtName, "Leave it empty to use the name from the game.")
    cboGroup, txtGroup = Choice(), QLineEdit()
    cboGroup.addItem(shown("None"), "")
    for strGroup in lstGroups:
        cboGroup.addItem(shown(strGroup), strGroup)
    cboGroup.addItem(shown("New group"), None)
    cboGroup.setCurrentIndex(max(0, cboGroup.findData(objServer.strGroup)))
    txtGroup.setMaxLength(40)
    txtGroup.setPlaceholderText(shown("Group name"))
    txtGroup.setAccessibleName(shown("Group name"))
    txtGroup.setVisible(cboGroup.currentData() is None)

    def picked() -> None:
        """A new group needs a name, the others have one."""
        txtGroup.setVisible(cboGroup.currentData() is None)
        if txtGroup.isVisible():
            txtGroup.setFocus()

    cboGroup.currentIndexChanged.connect(picked)
    _field(objDialog, "Group", cboGroup)
    objDialog.layFields.addWidget(txtGroup)
    txtName.setFocus()
    if objDialog.exec() != Ask.DialogCode.Accepted:
        return None
    strName = txtName.text().strip()
    strGroup = txtGroup.text().strip() if cboGroup.currentData() is None else str(cboGroup.currentData())
    # What the game says already does not have to be remembered.
    return "" if strName == str(objServer.dicState.get("name", "")) else strName, strGroup


def ask_which(
    wgtParent: QWidget,
    strTitle: str,
    strText: str,
    strAction: str,
    lstServers: Sequence[Server],
    setNow: Collection[str] | None = None,
) -> list[str] | None:
    """Asks which servers something is for. With ``setNow`` it changes an earlier answer, so it may also be none."""
    objDialog = Ask(wgtParent, strTitle, strText, strAction)
    lstBoxes: list[tuple[QCheckBox, str]] = []

    def look() -> None:
        """Nothing can be done without a server."""
        objDialog.btnGo.setEnabled(setNow is not None or any(chkOne.isChecked() for chkOne, _strId in lstBoxes))

    for objServer in lstServers:
        chkOne = QCheckBox(objServer.strTitle)
        chkOne.setChecked(setNow is not None and objServer.strId in setNow)
        chkOne.toggled.connect(lambda _blnOn: look())
        lstBoxes.append((chkOne, objServer.strId))
        objDialog.layFields.addWidget(chkOne)
    if not lstServers:
        objDialog.layFields.addWidget(label("None of the other servers can be reached now."))
    look()
    if objDialog.exec() != Ask.DialogCode.Accepted:
        return None
    return [strId for chkOne, strId in lstBoxes if chkOne.isChecked()]


def ask_copy(wgtParent: QWidget, objFrom: Server, lstServers: Sequence[Server]) -> tuple[list[str], set[Part]] | None:
    """Asks what other servers get from one, and which ones."""
    strText = "Its name, description, passwords, ports and number of players are not copied."
    objDialog = Ask(wgtParent, f"Copy from {objFrom.strTitle}", strText, "Compare")
    lstParts = [(QCheckBox(shown(strWords)), enmPart) for enmPart, strWords in PARTS.items()]
    lstTo = [(QCheckBox(objServer.strTitle), objServer) for objServer in lstServers]

    def look() -> None:
        """Something has to be copied, and somebody has to get it. Mods need a right of their own."""
        setRights = {RIGHTS[enmPart] for chkOne, enmPart in lstParts if chkOne.isChecked()}
        for chkOne, objServer in lstTo:
            chkOne.setEnabled(bool(setRights & objServer.setRights))
        objDialog.btnGo.setEnabled(any(chkOne.isChecked() and chkOne.isEnabled() for chkOne, _objServer in lstTo))

    objDialog.layFields.addWidget(label("What", "fold"))
    for chkPart, enmPart in lstParts:
        chkPart.setEnabled(objFrom.may(RIGHTS[enmPart]))
        chkPart.setChecked(enmPart is Part.WORLD and chkPart.isEnabled())
        chkPart.toggled.connect(lambda _blnOn: look())
        objDialog.layFields.addWidget(chkPart)
    objDialog.layFields.addWidget(label("To", "fold"))
    for chkTo, _objServer in lstTo:
        chkTo.toggled.connect(lambda _blnOn: look())
        objDialog.layFields.addWidget(chkTo)
    if not lstTo:
        objDialog.layFields.addWidget(label("None of the other servers can be reached now."))
    look()
    if objDialog.exec() != Ask.DialogCode.Accepted:
        return None
    lstIds = [objServer.strId for chkOne, objServer in lstTo if chkOne.isChecked() and chkOne.isEnabled()]
    return lstIds, {enmPart for chkOne, enmPart in lstParts if chkOne.isChecked()}


def ask_move(wgtParent: QWidget, objFrom: Server, lstServers: Sequence[Server]) -> tuple[str, int] | None:
    """Asks where the world of a server goes, and for how long its players are warned."""
    strText = (
        "Settings and mods go along. This server closes, and keeps everything it has. The world there is backed up first."
    )
    objDialog = Ask(wgtParent, f"Move the world of {objFrom.strTitle}", strText, "Move")
    cboTo, cboWarn = Choice(), Choice()
    for objServer in lstServers:
        cboTo.addItem(Name(objServer.strTitle), objServer.strId)
    _field(objDialog, "To", cboTo, "" if lstServers else "None of the other servers can be reached now.")
    for intMinutes in WARNINGS:
        cboWarn.addItem(shown(f"{text.count(intMinutes, 'minute')} before" if intMinutes else "No warning"), intMinutes)
    _field(objDialog, "Warn players", cboWarn, "Only when somebody is playing.")
    objDialog.btnGo.setEnabled(bool(lstServers))
    if objDialog.exec() != Ask.DialogCode.Accepted:
        return None
    return str(cboTo.currentData()), int(cboWarn.currentData())


def ask_spare(
    wgtParent: QWidget, objFrom: Server, lstServers: Sequence[Server], objNow: Spare | None
) -> tuple[Spare | None] | None:
    """Asks which server keeps a fresh copy of this one, and when it opens. Gives that in a tuple, or nothing."""
    objDraft = replace(objNow) if objNow is not None else Spare(objFrom.strId)
    strText = "It always has a fresh copy of this world."
    if objNow is not None and objNow.blnTook:
        strText = "The world runs on the spare server now. Move it back with Servers, Move the world."
    objDialog = Ask(wgtParent, f"Spare server for {objFrom.strTitle}", strText, "Save")
    cboTo, cboEvery, cboSilent = Choice(), Choice(), Choice()
    cboTo.addItem(shown("None"), "")
    for objServer in lstServers:
        cboTo.addItem(Name(objServer.strTitle), objServer.strId)
    cboTo.setCurrentIndex(max(0, cboTo.findData(objDraft.strTo)))
    _field(objDialog, "Server", cboTo)
    for intHours in SPARE_HOURS:
        cboEvery.addItem(shown(every(intHours * 3600)), intHours)
    cboEvery.setCurrentIndex(max(0, cboEvery.findData(objDraft.intHours)))
    _field(objDialog, "Copy", cboEvery)
    for intMinutes in SPARE_SILENT:
        cboSilent.addItem(shown(f"After {text.duration(intMinutes * 60)}" if intMinutes else "Never"), intMinutes)
    cboSilent.setCurrentIndex(max(0, cboSilent.findData(objDraft.intSilent)))
    strWhy = "What was built since the last copy is missing there. The first one is closed when it comes back."
    _field(objDialog, "Open it when this one does not answer", cboSilent, strWhy)
    if objDialog.exec() != Ask.DialogCode.Accepted:
        return None
    strTo = str(cboTo.currentData())
    if not strTo:
        return (None,)
    if strTo != objDraft.strTo:
        objDraft = Spare(objFrom.strId, strTo)
    if cboEvery.currentData() < objDraft.intHours:
        objDraft.dblLooked = 0.0
    objDraft.intHours, objDraft.intSilent = int(cboEvery.currentData()), int(cboSilent.currentData())
    return (objDraft,)


def _value(varValue: Any) -> str:
    """A setting's value in a few words."""
    if isinstance(varValue, bool):
        return "On" if varValue else "Off"
    if isinstance(varValue, float):
        return f"{varValue:g}"
    strWords = str(varValue)
    return f"{strWords[:60]}…" if len(strWords) > 60 else strWords or "Empty"


def ask_differences(wgtParent: QWidget, dicFound: Mapping[str, Sequence[Difference]]) -> bool:
    """Shows for every server what it has now and what it would get, and asks if that is right."""
    intCount = sum(len(lstFound) for lstFound in dicFound.values())
    strTitle = "Make one change?" if intCount == 1 else f"Make {intCount} changes?"
    objDialog = Ask(wgtParent, strTitle, "A server that is running uses them after its next restart.", "Copy")
    wgtInside = QWidget()
    layInside = QVBoxLayout(wgtInside)
    layInside.setContentsMargins(0, 0, 10, 0)
    layInside.setSpacing(6)
    for strServer, lstFound in dicFound.items():
        layInside.addWidget(label(strServer, "fold"))
        for objOne in lstFound:
            lblChange = label(f"{_value(objOne.varThere)} becomes {_value(objOne.varHere)}", "soft")
            layLine = row(label(objOne.strLabel), lblChange, intSpacing=16)
            layLine.setStretch(0, 1)
            layLine.setStretch(1, 1)
            layInside.addLayout(layLine)
        layInside.addSpacing(8)
    layInside.addStretch(1)
    wgtScroll = QScrollArea()
    wgtScroll.setWidgetResizable(True)
    wgtScroll.setFrameShape(QFrame.Shape.NoFrame)
    wgtScroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    wgtScroll.setWidget(wgtInside)
    wgtScroll.setFixedHeight(min(340, max(80, 34 * intCount + 46 * len(dicFound))))
    objDialog.layFields.addWidget(wgtScroll)
    return objDialog.exec() == Ask.DialogCode.Accepted


def ask_another(frmWindow: Window) -> tuple[str, str] | None:
    """Asks what one more server is called and what it starts with. The folder is empty for a server without anything."""
    objEngine = frmWindow.objEngine
    objDialog = Ask(frmWindow, "Add server", "", "Add")
    txtName = QLineEdit()
    txtName.setPlaceholderText(shown("Hard mode"))
    txtName.setMaxLength(40)
    _field(objDialog, "Name", txtName)
    cboStart, txtFolder = Choice(), QLineEdit()
    cboStart.addItem(shown("Nothing"))
    objLayout = objEngine.objLayout
    blnCan = objEngine.can_try and objLayout is not None and objLayout.installed
    wgtFolder = QWidget()
    if blnCan and objLayout is not None:
        cboStart.addItem(shown("A copy of this server"))
        _field(objDialog, "Start with", cboStart)
        layFolder = QVBoxLayout(wgtFolder)
        layFolder.setContentsMargins(0, 0, 0, 0)
        layFolder.setSpacing(6)
        layFolder.addWidget(
            label("With its mods, settings and limits. Players, worlds, bots and websites stay here.", "soft")
        )
        lblFolder = label("Folder", "name")
        lblFolder.setBuddy(txtFolder)
        layFolder.addWidget(lblFolder)
        layFolder.addWidget(txtFolder)
        objDialog.layFields.addWidget(wgtFolder)
        wgtFolder.hide()
        pthBeside = objLayout.pthRoot.parent

        def named(strName: str) -> None:
            """The folder follows the name until somebody types another one."""
            if not txtFolder.isModified():
                txtFolder.setText(str(pthBeside / (clean_profile(strName) or "PalServer 2")))

        def chosen(intStart: int) -> None:
            """Only a copy needs a folder right away."""
            wgtFolder.setVisible(intStart == 1)
            objDialog.fit()

        txtName.textChanged.connect(named)
        cboStart.currentIndexChanged.connect(chosen)
        named("")
    txtName.textChanged.connect(lambda strNow: objDialog.btnGo.setEnabled(bool(strNow.strip())))
    objDialog.btnGo.setEnabled(False)
    txtName.setFocus()
    if objDialog.exec() != Ask.DialogCode.Accepted:
        return None
    return txtName.text().strip(), txtFolder.text().strip() if cboStart.currentIndex() == 1 else ""


def ask_setup(wgtParent: QWidget, strPort: str) -> dict[str, Any] | None:
    """Asks what a setup file for other computers does there."""
    objDialog = Ask(wgtParent, "Setup file", "Other computers get this server's settings, with a new world.", "Save")
    txtFolder, txtName = QLineEdit("~/Palworld server"), QLineEdit("Palworld {computer}")
    for txtOne, strName in ((txtFolder, "Folder of the server"), (txtName, "Name of the server")):
        objDialog.layFields.addWidget(label(strName, "name"))
        txtOne.setAccessibleName(shown(strName))
        objDialog.layFields.addWidget(txtOne)
    objDialog.layFields.addWidget(label("{computer} is the name of each computer, {number} the number at its end.", "soft"))
    chkInstall, chkStart, chkPanel, chkAgree = (
        QCheckBox(shown(strWords))
        for strWords in (
            "Install the server",
            "Start it with the app",
            f"Open the control panel on port {strPort}",
            "I accept the user agreement for these computers",
        )
    )
    for chkOne in (chkInstall, chkStart):
        chkOne.setChecked(True)
    for chkOne in (chkInstall, chkStart, chkPanel, chkAgree):
        objDialog.layFields.addWidget(chkOne)

    def look() -> None:
        """Without a folder, a name and the agreement the file would stop there."""
        objDialog.btnGo.setEnabled(bool(txtFolder.text().strip() and txtName.text().strip()) and chkAgree.isChecked())

    for txtOne in (txtFolder, txtName):
        txtOne.textChanged.connect(lambda _strText: look())
    chkAgree.toggled.connect(lambda _blnOn: look())
    look()
    if objDialog.exec() != Ask.DialogCode.Accepted:
        return None
    return {
        "strFolder": txtFolder.text().strip(),
        "strName": txtName.text().strip(),
        "blnInstall": chkInstall.isChecked(),
        "blnStart": chkStart.isChecked(),
        "blnPanel": chkPanel.isChecked(),
    }


def ask_link(frmWindow: Window, objPart: Servers) -> None:
    """Asks for the code another manager shows, and stays open until it worked."""
    objDialog = Ask(
        frmWindow,
        "A server on another computer",
        "In the app there: Remote control, Your website, Link another manager. Paste the code here.",
        "Link",
    )
    txtCode = QLineEdit()
    txtCode.setPlaceholderText(shown("palworld-link."))
    _field(objDialog, "Code", txtCode, "It works once, for ten minutes.")
    txtCode.setFocus()
    objDialog.btnGo.setEnabled(False)
    txtCode.textChanged.connect(lambda strNow: objDialog.btnGo.setEnabled(bool(strNow.strip())))

    def work() -> tuple[str, str]:
        """Links it. A problem is given back in words, because it belongs into the question."""
        try:
            return objPart.link(strTyped), ""
        except LinkError as excError:
            return "", str(excError)

    strTyped = ""

    def go() -> None:
        """Tries the code. Nothing else can be pressed meanwhile."""
        nonlocal strTyped
        strTyped = txtCode.text()
        objDialog.lblProblem.hide()
        objDialog.btnGo.setEnabled(False)
        objDialog.btnGo.setText(shown("Looking for it"))
        frmWindow.objBridge.run(work, ended)

    def ended(tupSaid: tuple[str, str]) -> None:
        """Closes the question, or shows what was wrong."""
        strName, strProblem = tupSaid
        if strProblem:
            objDialog.lblProblem.setText(shown(strProblem))
            objDialog.lblProblem.show()
            objDialog.btnGo.setText(shown("Link"))
            objDialog.btnGo.setEnabled(True)
            return
        objDialog.accept()
        frmWindow.say(f"{strName} is linked.", "good")

    objDialog.btnGo.clicked.disconnect()
    objDialog.btnGo.clicked.connect(go)
    objDialog.exec()
