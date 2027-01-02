"""The assistant in the chat of the games: who thinks for it, how it talks, what it may do, and a question to try it."""

from __future__ import annotations

import contextlib
from functools import partial
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from ..core import access, account, minds, persona, remote, thinking
from ..core.games import houserules
from ..core.language import shown
from ..core.settings import MindSettings
from .folds import FeatureForm
from .forms import Choice, Form
from .links import go
from .widgets import Line, button, clear, label

if TYPE_CHECKING:
    from collections.abc import Callable

    from PySide6.QtGui import QShowEvent

    from .bridge import Bridge
    from .window import Window

_NOTES = 2000


class Minds(QWidget):
    """Who thinks, one below the other. The first one is asked first."""

    def __init__(self, objBridge: Bridge) -> None:
        """Draws the list, and below it what can be added."""
        super().__init__()
        self.objBridge, self.objEngine = objBridge, objBridge.objEngine
        self.objOptions = self.objEngine.settings.objAssistant
        layAll = QVBoxLayout(self)
        layAll.setContentsMargins(0, 0, 0, 0)
        layAll.setSpacing(8)
        self.layRows = QVBoxLayout()
        self.layRows.setSpacing(8)
        layAll.addLayout(self.layRows)
        self.cboAdd = Choice()
        self.cboAdd.activated.connect(self._add)
        layAll.addWidget(self.cboAdd, 0, Qt.AlignmentFlag.AlignLeft)
        self.lblAllowed: QLabel | None = None
        self.dicTrouble: dict[str, QLabel] = {}
        self._draw()

    def _draw(self) -> None:
        """Draws all of them anew."""
        clear(self.layRows)
        self.lblAllowed, self.dicTrouble = None, {}
        for intAt, objMind in enumerate(self.objOptions.lstMinds):
            self.layRows.addWidget(self._box(intAt, objMind))
        setHere = {objMind.strMind for objMind in self.objOptions.lstMinds}
        self.cboAdd.clear()
        self.cboAdd.addItem(shown("Add an AI"), "")
        for strId, strName in minds.NAMES.items():
            if strId not in setHere:
                self.cboAdd.addItem(shown(strName), strId)
        self.cboAdd.setVisible(self.cboAdd.count() > 1)

    def _box(self, intAt: int, objMind: MindSettings) -> Form:
        """One of them, with what it needs."""
        frmMind = Form(self.objBridge, minds.NAMES.get(objMind.strMind, objMind.strMind))
        if objMind.strMind == minds.WEBSITE:
            strWords = "Needs your xKiller account. Questions go there, without the names of players."
        elif objMind.strMind == minds.HOME:
            strWords = "Nothing leaves your network."
        else:
            strWords = "Questions go to this service, without the names of players. It may cost money."
        frmMind.add(label(strWords, "soft"))
        if objMind.strMind == minds.WEBSITE:
            self.lblAllowed = label("", "soft")
            frmMind.add(self.lblAllowed, blnJoined=True)
        elif objMind.strMind == minds.HOME:
            strHelp = "Ollama, LM Studio and others, here or in your network."
            frmMind.text("Address", strHelp, objMind, "strAddress", thinking.USUAL)
        elif (objService := minds.BY_ID.get(objMind.strMind)) is not None:
            frmMind.secret("Key", "", objService.secret, "Paste your key")
        lstButtons = []
        if objMind.strMind in minds.BY_ID:
            lstButtons.append(button("Get key", partial(go, minds.BY_ID[objMind.strMind].strPage)))
        if objMind.strMind != minds.WEBSITE:
            cboModel = Choice()
            cboModel.setMinimumWidth(200)
            self._fill(cboModel, objMind, [])
            cboModel.currentIndexChanged.connect(partial(self._pick, cboModel, objMind))
            frmMind.add(Line("Model", "", cboModel))
            btnLook = button("Look for models")
            btnLook.clicked.connect(partial(self._look, btnLook, cboModel, objMind))
            lstButtons.append(btnLook)
        if intAt:
            lstButtons.append(button("Ask first", partial(self._first, objMind)))
        if len(self.objOptions.lstMinds) > 1:
            lstButtons.append(button("Remove", partial(self._remove, objMind)))
        if lstButtons:
            frmMind.add_row(*lstButtons, 1, blnJoined=False)
        self.dicTrouble[objMind.strMind] = label("", "bad")
        frmMind.add(self.dicTrouble[objMind.strMind], blnJoined=True)
        return frmMind

    def _changed(self) -> None:
        """Keeps the list and shows it."""
        self.objBridge.save_soon()
        self._draw()
        self.refresh()

    def _add(self, _intIndex: int) -> None:
        """One more, at the end."""
        if strId := str(self.cboAdd.currentData() or ""):
            self.objOptions.lstMinds.append(MindSettings(strId))
            self._changed()

    def _first(self, objMind: MindSettings) -> None:
        """This one is asked before all others."""
        self.objOptions.lstMinds.remove(objMind)
        self.objOptions.lstMinds.insert(0, objMind)
        self._changed()

    def _remove(self, objMind: MindSettings) -> None:
        """Takes one out. Its key stays with the passwords until somebody removes it."""
        self.objOptions.lstMinds.remove(objMind)
        self._changed()

    # Models

    def _fill(self, cboModel: Choice, objMind: MindSettings, lstModels: list[str]) -> None:
        """Puts the models into the list, with the chosen one even when nobody asked for them yet."""
        cboModel.blockSignals(True)
        cboModel.clear()
        cboModel.addItem(shown("The first one"), "")
        for strModel in sorted({*lstModels, objMind.strModel} - {""}, key=str.casefold):
            cboModel.addItem(strModel, strModel)
        cboModel.setCurrentIndex(max(0, cboModel.findData(objMind.strModel)))
        cboModel.blockSignals(False)

    def _pick(self, cboModel: Choice, objMind: MindSettings, _intIndex: int) -> None:
        """Keeps the chosen model."""
        objMind.strModel = str(cboModel.currentData() or "")
        self.objBridge.save_soon()

    def _look(self, btnLook: QPushButton, cboModel: Choice, objMind: MindSettings, _blnDown: bool = False) -> None:
        """Asks which models there are."""
        btnLook.setEnabled(False)
        self.objBridge.run(
            lambda: thinking.models(self.objEngine, objMind),
            partial(self._fill, cboModel, objMind),
            fncEnded=lambda: btnLook.setEnabled(True),
        )

    # How it goes

    def showEvent(self, evtShown: QShowEvent) -> None:
        """Asks the website how many questions are left, once somebody looks."""
        super().showEvent(evtShown)
        if self.lblAllowed is not None and account.signed_in(self.objEngine):
            self.objBridge.run(self._left, lambda _varNone: self.refresh())

    def _left(self) -> None:
        """Keeps the answer where the assistant keeps it too."""
        objPart = self.objEngine.objFeatures.get("assistant")
        if objPart is not None:
            # An older website does not know the question, and nobody has to hear of that.
            with contextlib.suppress(remote.RemoteError):
                objPart.objAllowed = remote.allowance(account.token(self.objEngine, account.SIGN_IN))

    def refresh(self) -> None:
        """Shows who did not answer and why, and how many questions the website has left."""
        objPart = self.objEngine.objFeatures.get("assistant")
        for strId, lblTrouble in self.dicTrouble.items():
            strWhy = objPart.dicSick.get(strId, (0.0, ""))[1] if objPart is not None else ""
            lblTrouble.setText(shown(strWhy))
            lblTrouble.setVisible(bool(strWhy))
        objAllowed = objPart.objAllowed if objPart is not None else None
        if self.lblAllowed is not None:
            strLeft = ""
            if objAllowed is not None:
                strUsed = f"Questions today: {objAllowed.intUsed}"
                strOf = f"Questions today: {objAllowed.intUsed} of {objAllowed.intMost}, as {objAllowed.strRank}"
                strLeft = strUsed if objAllowed.intMost < 0 else strOf
            self.lblAllowed.setText(shown(strLeft))
            self.lblAllowed.setVisible(bool(strLeft))


class AssistantTab(QWidget):
    """Everything about it."""

    def __init__(self, frmWindow: Window) -> None:
        """Draws it once. What belongs only to one way to think is hidden for the others."""
        super().__init__()
        self.objEngine, self.objBridge = frmWindow.objEngine, frmWindow.objBridge
        self.objOptions = self.objEngine.settings.objAssistant
        layAll = QVBoxLayout(self)
        layAll.setContentsMargins(0, 0, 0, 0)
        self.pnlForm = FeatureForm(self.objBridge, "assistant", lambda _blnOn: self.refresh())
        layAll.addWidget(self.pnlForm)
        pnlInside = self.pnlForm.pnlInside
        self.lblState = label("", "soft")
        pnlInside.add(self.lblState)
        pnlInside.text("Name", "Players call it by this name.", self.objOptions, "strName", "Joyeuse", intLimit=24)
        pnlInside.choice(
            "When it answers",
            "In natural talk it follows the chat and joins in when it fits. Each server can have its own choice under Rules.",
            self.objOptions,
            "strWhen",
            houserules.ANSWERS,
            lambda _varNew: self.refresh(),
        )
        self.wgtMinds = Minds(self.objBridge)
        pnlInside.add(Line("Who answers", "When one does not answer, the next one does.", self.wgtMinds, blnStacked=True))
        pnlInside.choice(
            "Personality",
            "The tone. Its rules stay the same.",
            self.objOptions,
            "strMask",
            persona.MASKS,
            lambda _varNew: self.refresh(),
        )
        self.txtMask = self._long(self.objOptions.strOwnMask, "A space pirate who only trusts her cat.", self._own_mask)
        pnlInside.add(self.txtMask, blnJoined=True)
        self.txtNotes = self._long(self.objOptions.strNotes, "Rules, Discord, events, and who runs it.", self._note)
        strHelp = (
            "It already knows how full the server is, its map, its rules and the next restart. Write no passwords here."
        )
        pnlInside.add(Line("What it should know", strHelp, self.txtNotes, blnStacked=True))
        self.lblGuard = label("", "soft")
        pnlInside.switch(
            "Chat Guard",
            "Turns down tricks, hacking and questions for passwords before an AI is asked, and looks at every answer."
            " Without it only the rules of the AI count.",
            self.objOptions,
            "blnGuard",
            lambda _varNew: self.refresh(),
        )
        pnlInside.add(self.lblGuard, blnJoined=True)
        self.wgtRank, self.wgtRole = self._exceptions()
        pnlInside.number(
            "Limit for an hour",
            "How often the AI is asked, on all servers together. Natural talk needs the most.",
            self.objOptions,
            "intEachHour",
            strZero="No limit",
        )
        self.txtTry, self.btnTry = QLineEdit(), button("Ask", self._try)
        self.txtTry.setMaxLength(300)
        self.txtTry.setPlaceholderText(shown("When is the next restart?"))
        self.txtTry.returnPressed.connect(self._try)
        self.lblSaid = label("")
        pnlInside.add(Line("Try it", "", self.txtTry, blnStacked=True))
        pnlInside.add_row(self.btnTry, 1, blnJoined=False)
        pnlInside.add(self.lblSaid, blnJoined=True)
        self.frmMay = Form(
            self.objBridge, "What people may do with it", "A role counts where the game tells whose account it is."
        )
        for strName, strTitle, strHelp in persona.MAY:
            tupWho = persona.WHO[:2] if strName == "strMayAsk" else persona.WHO
            self.frmMay.choice(strTitle, strHelp, self.objOptions, strName, tupWho)
        layAll.addWidget(self.frmMay)
        self.refresh()

    def _exceptions(self) -> tuple[Line, Line]:
        """For whom Chat Guard makes an exception: from a rank on the website, and from a role here."""
        pnlInside = self.pnlForm.pnlInside
        lstRoles = access.roles(self.objEngine.settings.objAccess.lstRoles)
        cboRank = pnlInside.choice(
            "Exception: rank on the website",
            "It builds things for them and does homework. Tricks stay closed. Players allow this under Connections there.",
            self.objOptions,
            "strFreeRank",
            persona.RANKS,
        )
        cboRole = pnlInside.choice(
            "Exception: role here",
            "For everybody who may do at least as much as this role.",
            self.objOptions,
            "strFreeRole",
            [(persona.NOBODY, "Nobody"), *((objRole.strId, objRole.strName) for objRole in lstRoles)],
        )
        return cboRank.parentWidget(), cboRole.parentWidget()

    @staticmethod
    def _long(strIs: str, strHint: str, fncChanged: Callable[[], None]) -> QPlainTextEdit:
        """A field for a few lines."""
        txtItem = QPlainTextEdit(strIs)
        txtItem.setFixedHeight(96)
        txtItem.setTabChangesFocus(True)
        txtItem.setPlaceholderText(shown(strHint))
        txtItem.textChanged.connect(fncChanged)
        return txtItem

    # The rest

    def _note(self) -> None:
        """Keeps what it should know."""
        self.objOptions.strNotes = self.txtNotes.toPlainText()[:_NOTES]
        self.objBridge.save_soon()

    def _own_mask(self) -> None:
        """Keeps the personality in the words of the host."""
        self.objOptions.strOwnMask = self.txtMask.toPlainText()[: persona.LONGEST]
        self.objBridge.save_soon()

    def _try(self) -> None:
        """Asks it here, without a game."""
        objPart, strAsked = self.objEngine.objFeatures.get("assistant"), self.txtTry.text().strip()
        if objPart is None or not strAsked or not self.btnTry.isEnabled():
            return
        self.btnTry.setEnabled(False)
        self.lblSaid.setText(shown("Thinking."))

        def ended() -> None:
            """The button works again, also when nobody answered."""
            self.btnTry.setEnabled(True)
            self.lblSaid.setText("")

        self.objBridge.run(lambda: objPart.try_it(strAsked), self.lblSaid.setText, fncEnded=ended)

    def refresh(self) -> None:
        """Shows how to talk with it, or what is wrong."""
        objPart = self.objEngine.objFeatures.get("assistant")
        strProblem = objPart.strProblem if objPart is not None else ""
        self.txtMask.setVisible(self.objOptions.strMask == persona.OWN)
        self.wgtMinds.refresh()
        self.frmMay.setVisible(bool(self.objEngine.settings.dicFeatures.get("assistant")))
        strName = self.objOptions.strName.strip() or "Joyeuse"
        strMark = self.objEngine.settings.objChat.strMark or "!"
        match self.objOptions.strWhen:
            case "command":
                strHow = f"Players write {strMark}ask and their question."
            case "always":
                strHow = "It talks with everybody, and is quiet while people talk among themselves."
            case _:
                strHow = f"Players write “{strName}, when is the restart?” or {strMark}ask."
        self.lblState.setText(shown(strProblem or strHow))
        intNo = objPart.turned_down if objPart is not None and self.objOptions.blnGuard else 0
        self.lblGuard.setText(shown(f"Turned down in a day: {intNo}") if intNo else "")
        self.lblGuard.setVisible(bool(intNo))
        self.wgtRank.setVisible(self.objOptions.blnGuard)
        self.wgtRole.setVisible(self.objOptions.blnGuard)
