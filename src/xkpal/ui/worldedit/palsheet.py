"""The sheet that changes a Pal, or the same thing about many of them at once.

Nothing is written while it is open. It collects what was touched in one dictionary, and that is the change. With several
Pals chosen, everything nobody touched stays as each of them has it.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import QRectF, QSignalBlocker, QSize, Qt
from PySide6.QtGui import QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QDialog,
    QFrame,
    QGridLayout,
    QLineEdit,
    QScrollArea,
    QScroller,
    QVBoxLayout,
    QWidget,
)

from ...core.language import Name, shown
from ...core.worlds import game
from ...core.worlds.beings import Details
from ...core.worlds.edit import Being
from ...core.worlds.game import objGame
from .. import theme
from ..flow import Flow
from ..focus import framed
from ..look.controls import Slide
from ..widgets import Ask, Broad, Group, Line, Switch, Tabs, button, label, row
from . import marks, pickers
from .pickers import Pick

_TALENTS = (("health", "Health"), ("attack", "Attack"), ("defense", "Defense"))
_SOULS = (*_TALENTS, ("work", "Work speed"))
_GENDERS = ("Female", "Male")


class Dial(Slide):
    """A slider that can stand open: several Pals have different numbers, and nobody chose one yet."""

    def __init__(
        self, strName: str, intLeast: int, intMost: int, varStart: int | None, fncMoved: Callable[[int], None]
    ) -> None:
        """Shows the number they all have, or a dash."""
        super().__init__(strName, intLeast, intMost)
        self.setMaximumWidth(16_777_215)
        if varStart is None:
            self.lblNumber.setText("-")
        else:
            self.show_value(varStart)
        self.sigMoved.connect(fncMoved)

    def choose(self, intValue: int) -> None:
        """Moves to a number as if somebody had dragged it there."""
        self.show_value(intValue)
        self.sigMoved.emit(intValue)


class Badge(QWidget):
    """The round badge of a Pal, in the colors of its elements."""

    def __init__(self, lstElements: list[str], intSize: int = 52) -> None:
        """Remembers the elements."""
        super().__init__()
        self._lstMarks = marks.elements(lstElements)
        self.setFixedSize(intSize, intSize)

    def show_elements(self, lstElements: list[str]) -> None:
        """Shows the elements of another Pal."""
        self._lstMarks = marks.elements(lstElements)
        self.update()

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the badge."""
        marks.orb(QPainter(self), QRectF(self.rect()), self._lstMarks)


class Chip(QAbstractButton):
    """A skill in a list. Pressing it takes it out again."""

    def __init__(self, strName: str, objMark: marks.Mark, strText: str, fncAway: Callable[[], None]) -> None:
        """Shows its icon, its name and a cross."""
        super().__init__()
        self.setText(strName)
        self._objMark = objMark
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(strText)
        self.setAccessibleName(shown(f"Remove {Name(strName)}"))
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.clicked.connect(lambda: fncAway())

    def sizeHint(self) -> QSize:
        """Room for the icon, the name and the cross."""
        intWide = self.fontMetrics().boundingRect(self.text()).width()
        return QSize(intWide + 66, 38 if theme.blnTouch else 32)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints the chip."""
        pntCanvas = QPainter(self)
        pntCanvas.setRenderHint(QPainter.RenderHint.Antialiasing)
        recBox = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        pntCanvas.setPen(QPen(theme.color("ink"), 2) if framed(self) else QPen(theme.color("hair"), 1))
        pntCanvas.setBrush(theme.color("hover" if self.underMouse() else "raised"))
        pntCanvas.drawRoundedRect(recBox, recBox.height() / 2, recBox.height() / 2)
        marks.orb(pntCanvas, QRectF(recBox.left() + 5, recBox.center().y() - 10.5, 21, 21), [self._objMark])
        pntCanvas.setFont(theme.body_font(13, theme.QFont.Weight.Medium))
        pntCanvas.setPen(theme.color("text"))
        pntCanvas.drawText(
            recBox.adjusted(33, 0, -26, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text()
        )
        marks.glyph(pntCanvas, recBox.center().__class__(recBox.right() - 15, recBox.center().y()), "x", "soft", 14)


class Chips(Broad):
    """The passive skills or the attacks, with a button that adds one more."""

    def __init__(self, strKind: str, lstHas: list[str] | None, fncChanged: Callable[[list[str]], None]) -> None:
        """Shows what the Pal has. ``None`` stands for several Pals with different ones."""
        super().__init__()
        self._strKind, self._fncChanged = strKind, fncChanged
        self.lstHas = list(lstHas or [])
        self._blnOpen = lstHas is None
        self._layFlow = Flow(self, 8)
        self._layFlow.setContentsMargins(14, 12, 14, 12)
        self._show()

    def _show(self) -> None:
        """Builds the chips again."""
        while self._layFlow.count():
            objItem = self._layFlow.takeAt(0)
            if objItem and (wgtOld := objItem.widget()):
                wgtOld.hide()
                wgtOld.deleteLater()
        if self._blnOpen:
            self._layFlow.addWidget(label("They differ. Adding one replaces them all.", "soft", blnWrap=False))
        for strOne in self.lstHas:
            self._layFlow.addWidget(self._chip(strOne))
        if len(self.lstHas) < pickers.MOST[self._strKind]:
            self.btnAdd = button("Add", self._add)
            self.btnAdd.setAutoDefault(False)
            self.btnAdd.setAccessibleName(shown("Add a passive skill" if self._strKind == "passives" else "Add an attack"))
            self._layFlow.addWidget(self.btnAdd)
        for intAt in range(self._layFlow.count()):
            self._layFlow.itemAt(intAt).widget().show()
        self.updateGeometry()

    def _chip(self, strOne: str) -> Chip:
        """The chip for one skill."""
        if self._strKind == "passives":
            strText = objGame.dicAll["passives"].get(strOne, {}).get("what", "")
            return Chip(objGame.passive(strOne), pickers.passive_mark(strOne), strText, lambda: self._remove(strOne))
        dicMove = objGame.dicAll["moves"].get(strOne, {})
        objMark = marks.elements([dicMove.get("element", "Normal")])[0]
        strText = f"{shown(objMark.strName)}, {dicMove['power']}" if dicMove.get("power") else shown(objMark.strName)
        return Chip(objGame.move(strOne), objMark, strText, lambda: self._remove(strOne))

    def _add(self) -> None:
        """Asks which one."""
        setHas = set(self.lstHas)
        if self._strKind == "passives":
            objPick = Pick(self, "Add a passive skill", "Add", pickers.passives(setHas), "Search passive skills")
        else:
            objPick = Pick(self, "Add an attack", "Add", pickers.moves(setHas), "Search attacks")
        if strNew := objPick.ask():
            self._change([*self.lstHas, strNew])

    def _remove(self, strOne: str) -> None:
        """Takes one out."""
        self._change([strHas for strHas in self.lstHas if strHas != strOne])

    def _change(self, lstNew: list[str]) -> None:
        """Shows the new list and passes it on."""
        self.lstHas, self._blnOpen = lstNew, False
        self._show()
        self._fncChanged(lstNew)


def common(lstPals: Sequence[Being], *tupPath: str) -> Any:
    """What all of them have, or None when they differ."""
    lstFound: list[Any] = []
    for objPal in lstPals:
        varValue: Any = objPal.dicShown
        for strPart in tupPath:
            varValue = varValue.get(strPart, 0) if isinstance(varValue, dict) else varValue
        if varValue not in lstFound:
            lstFound.append(varValue)
    return lstFound[0] if len(lstFound) == 1 else None


class PalSheet(Ask):
    """Everything about a Pal on one sheet."""

    def __init__(
        self, wgtParent: QWidget, lstPals: Sequence[Being], strAction: str = "Done", *, blnNew: bool = False
    ) -> None:
        """Shows how the Pals are now. ``blnNew`` is one that does not exist yet, so its kind is always part of the answer."""
        self._lstPals, self._blnOne = list(lstPals), len(lstPals) == 1
        strTitle = "Add a Pal" if blnNew else "Edit a Pal" if self._blnOne else f"Edit {len(lstPals)} Pals"
        super().__init__(wgtParent, strTitle, "", strAction)
        self.dicSet: Details = {}
        self._objKind = objGame.kind(lstPals[0].dicShown["kind"])
        self._blnNew = blnNew
        wgtInside = QWidget()
        wgtInside.setObjectName("content")
        self._layGrid = QGridLayout(wgtInside)
        self._layGrid.setContentsMargins(2, 2, 12, 2)
        self._layGrid.setHorizontalSpacing(18)
        self._layGrid.setVerticalSpacing(16)
        self._lstLeft = [self._basics(), self._special()]
        self._lstRight = [self._talents(), self._souls()]
        self.pnlWork = Group("Work", "Ranks on top of its own.")
        self._lstWide = [self._skills("passives"), self._skills("moves")]
        self._arrange()
        self._fill_work()
        self.wgtScroll = QScrollArea()
        self.wgtScroll.setObjectName("page")
        self.wgtScroll.setWidgetResizable(True)
        self.wgtScroll.setFrameShape(QFrame.Shape.NoFrame)
        self.wgtScroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.wgtScroll.setWidget(wgtInside)
        QScroller.grabGesture(self.wgtScroll.viewport(), QScroller.ScrollerGestureType.TouchGesture)
        self.layFields.addWidget(self.wgtScroll)
        btnBest = button("Make it the best", self.best)
        btnBest.setAutoDefault(False)
        btnBest.setToolTip(shown("Highest level, stars, trust, talents and soul upgrades. Skills stay."))
        self.layButtons.insertWidget(0, btnBest)
        recRoom = wgtParent.window().rect()
        self._sizRoom = QSize(min(860, recRoom.width() - 48), min(760, recRoom.height() - 40))
        self.setMinimumSize(min(460, self._sizRoom.width()), 320)

    def fit(self) -> None:
        """As large as it has to be, and never larger than the window behind it."""
        self.resize(self._sizRoom)

    def _arrange(self) -> None:
        """Two columns, or one in a narrow window."""
        blnTwo = self.parentWidget().window().width() >= 820
        intLine = 0
        for wgtWide in self._lstWide:
            wgtWide.setParent(None)
        layLeft, layRight = QVBoxLayout(), QVBoxLayout()
        for layOne, lstParts in ((layLeft, self._lstLeft), (layRight, [*self._lstRight])):
            layOne.setSpacing(16)
            for wgtPart in lstParts:
                layOne.addWidget(wgtPart)
            layOne.addStretch(1)
        self._layGrid.addLayout(layLeft, intLine, 0)
        self._layGrid.addLayout(layRight, 0 if blnTwo else 1, 1 if blnTwo else 0)
        intLine = 1 if blnTwo else 2
        for wgtWide in (*self._lstWide, self.pnlWork):
            self._layGrid.addWidget(wgtWide, intLine, 0, 1, 2 if blnTwo else 1)
            intLine += 1
        self._layGrid.setRowStretch(intLine, 1)
        self._layGrid.setColumnStretch(0, 1)
        if blnTwo:
            self._layGrid.setColumnStretch(1, 1)

    # The parts

    def _basics(self) -> Group:
        """Which Pal it is, its name, gender, level, stars and trust."""
        pnlMain = Group("Pal")
        if self._blnOne:
            dicPal = self._lstPals[0].dicShown
            self.wgtBadge = Badge(dicPal["elements"])
            self.lblKind = label(Name(dicPal["species"]), "name")
            self.lblElements = label(self._elements(), "soft")
            layWords = QVBoxLayout()
            layWords.setSpacing(1)
            layWords.addWidget(self.lblKind)
            layWords.addWidget(self.lblElements)
            btnKind = button("Change", self._other_kind)
            btnKind.setAutoDefault(False)
            wgtHead = QWidget()
            layHead = row(self.wgtBadge, intSpacing=12)
            layHead.addLayout(layWords, 1)
            layHead.addWidget(btnKind)
            layHead.setContentsMargins(16, 12, 16, 12)
            wgtHead.setLayout(layHead)
            pnlMain.add(wgtHead)
            self.txtName = QLineEdit(dicPal["name"])
            self.txtName.setMaxLength(24)
            self.txtName.setPlaceholderText(dicPal["species"])
            self.txtName.textEdited.connect(lambda strName: self._touch("name", strName))
            pnlMain.add(Line("Name", "", self.txtName))
        self.wgtGender = Tabs(_GENDERS)
        varGender = common(self._lstPals, "gender")
        with QSignalBlocker(self.wgtGender):
            if varGender in _GENDERS:
                self.wgtGender.pick(_GENDERS.index(varGender))
            else:
                self.wgtGender.pick(-1)
        self.wgtGender.sigChosen.connect(lambda intAt: self._touch("gender", _GENDERS[intAt]))
        pnlMain.add(Line("Gender", "", self.wgtGender))
        self.wgtLevel = self._dial("Level", 1, game.MOST_LEVEL, "level")
        self.wgtStars = self._dial("Stars", 0, game.MOST_STARS, "stars")
        lstTrust = objGame.dicAll["trust"]
        self.wgtTrust = Dial(
            "Trust",
            lstTrust[0][0],
            lstTrust[-1][0],
            common(self._lstPals, "trust_rank"),
            lambda intRank: self._touch("trust", dict(lstTrust)[intRank]),
        )
        for strName, wgtDial in (("Level", self.wgtLevel), ("Stars", self.wgtStars), ("Trust", self.wgtTrust)):
            pnlMain.add(Line(strName, "", wgtDial, blnStacked=True))
        return pnlMain

    def _elements(self) -> str:
        """The elements in words, with the number the Pal has in the Paldeck."""
        strWords = ", ".join(shown(objMark.strName) for objMark in marks.elements(self._objKind.lstElements))
        return f"{strWords}, {self._objKind.intNumber:03}" if self._objKind.intNumber > 0 else strWords

    def _dial(self, strTitle: str, intLeast: int, intMost: int, strName: str) -> Dial:
        """A slider for one number."""
        return Dial(strTitle, intLeast, intMost, common(self._lstPals, strName), lambda intTo: self._touch(strName, intTo))

    def _special(self) -> Group:
        """Alpha, Lucky and awakened."""
        pnlMain = Group("Special")
        self.dicSwitches: dict[str, Switch] = {}
        for strName, objMark in (("alpha", marks.ALPHA), ("lucky", marks.LUCKY), ("awake", marks.AWAKE)):
            chkOne = Switch(objMark.strName, bool(common(self._lstPals, strName)))
            chkOne.toggled.connect(lambda blnOn, strName=strName: self._switched(strName, blnOn))
            self.dicSwitches[strName] = chkOne
            pnlMain.add(Line(objMark.strName, "", chkOne, wgtLead=_Mark(objMark)))
        self._follow_alpha()
        return pnlMain

    def _many(self, strTitle: str, strName: str, tupParts: Sequence[tuple[str, str]], intMost: int) -> Group:
        """Several sliders that belong together."""
        pnlMain = Group(strTitle)
        for strPart, strShown in tupParts:
            wgtDial = Dial(
                strShown,
                0,
                intMost,
                common(self._lstPals, strName, strPart),
                lambda intTo, strPart=strPart: self.dicSet.setdefault(strName, {}).__setitem__(strPart, intTo),
            )
            self._dicDials[strName, strPart] = wgtDial
            pnlMain.add(Line(strShown, "", wgtDial, blnStacked=True))
        return pnlMain

    def _talents(self) -> Group:
        """What a Pal is born with."""
        self._dicDials: dict[tuple[str, str], Dial] = {}
        return self._many("Talents", "talents", _TALENTS, game.MOST_TALENT)

    def _souls(self) -> Group:
        """What Pal souls were used for."""
        return self._many("Soul upgrades", "souls", _SOULS, game.MOST_SOUL)

    def _skills(self, strKind: str) -> Group:
        """The passive skills or the attacks."""
        pnlMain = Group("Passive skills" if strKind == "passives" else "Attacks")
        wgtChips = Chips(strKind, common(self._lstPals, strKind), lambda lstNew: self._touch(strKind, lstNew))
        pnlMain.add(wgtChips)
        if strKind == "passives":
            self.wgtPassives = wgtChips
        else:
            self.wgtMoves = wgtChips
        return pnlMain

    def _fill_work(self) -> None:
        """The work this Pal can do. Several Pals can do different work, so they have none here."""
        self.pnlWork.empty()
        dicOwn = self._objKind.dicWork
        dicMore = self._lstPals[0].dicShown["work"]
        lstWork = [
            strWork for strWork in objGame.dicAll["work"] if self._blnOne and (dicOwn.get(strWork) or dicMore.get(strWork))
        ]
        self.pnlWork.setVisible(bool(lstWork))
        for strWork in lstWork:
            objMark = marks.WORK.get(strWork, marks.NEUTRAL)
            wgtDial = Dial(
                objMark.strName,
                0,
                game.MOST_WORK,
                dicMore.get(strWork, 0),
                lambda intTo, strWork=strWork: self.dicSet.setdefault("work", {}).__setitem__(strWork, intTo),
            )
            strOwn = f"Rank {dicOwn[strWork]}" if dicOwn.get(strWork) else ""
            self.pnlWork.add(Line(objMark.strName, strOwn, wgtDial, wgtLead=_Mark(objMark)))

    # What happens when something is touched

    def _touch(self, strName: str, varValue: Any) -> None:
        """Remembers what was chosen."""
        self.dicSet[strName] = varValue

    def _switched(self, strName: str, blnOn: bool) -> None:
        """A Lucky Pal is always an Alpha, so those two switches move together."""
        self._touch(strName, blnOn)
        strOther = {"lucky": "alpha", "alpha": "lucky"}.get(strName, "")
        if strOther and blnOn == (strName == "lucky") and self.dicSwitches[strOther].isChecked() != blnOn:
            with QSignalBlocker(self.dicSwitches[strOther]):
                self.dicSwitches[strOther].setChecked(blnOn)
            self.dicSwitches[strOther].update()
            self._touch(strOther, blnOn)

    def _follow_alpha(self) -> None:
        """Not every Pal has an Alpha."""
        blnCan = self._objKind.blnAlpha or not self._blnOne
        for strName in ("alpha", "lucky"):
            self.dicSwitches[strName].setEnabled(blnCan)

    def _other_kind(self) -> None:
        """Makes another Pal of it."""
        if strKind := Pick(self, "Choose a Pal", "Choose", pickers.pals(), "Search Pals").ask():
            self.show_kind(strKind)

    def show_kind(self, strKind: str) -> None:
        """Shows another kind of Pal. The work it can do and its elements change with it."""
        self._objKind = objGame.kind(strKind)
        self._touch("kind", strKind)
        self.wgtBadge.show_elements(self._objKind.lstElements)
        self.lblKind.setText(self._objKind.strName)
        self.lblElements.setText(self._elements())
        self.txtName.setPlaceholderText(self._objKind.strName)
        self._follow_alpha()
        if not self._objKind.blnAlpha:
            for strName in ("alpha", "lucky"):
                self.dicSwitches[strName].setChecked(False)
        self._fill_work()

    def best(self) -> None:
        """Everything with a number goes to its end."""
        self.wgtLevel.choose(game.MOST_LEVEL)
        self.wgtStars.choose(game.MOST_STARS)
        self.wgtTrust.choose(objGame.dicAll["trust"][-1][0])
        for (strName, _strPart), wgtDial in self._dicDials.items():
            wgtDial.choose(game.MOST_TALENT if strName == "talents" else game.MOST_SOUL)

    def ask(self) -> Details:
        """Opens it. Returns what is to be different, or nothing."""
        dicSet = self.dicSet
        if self._blnNew:
            dicSet["kind"] = self._objKind.strId
        return dicSet if self.exec() == QDialog.DialogCode.Accepted else {}


class _Mark(QWidget):
    """An icon in its own color, in front of a line."""

    def __init__(self, objMark: marks.Mark) -> None:
        """Remembers it."""
        super().__init__()
        self._objMark = objMark
        self.setFixedSize(26, 26)

    def paintEvent(self, _evtQt: QPaintEvent) -> None:
        """Paints it as a small badge."""
        marks.orb(QPainter(self), QRectF(self.rect()), [self._objMark])
