"""The assistant that answers in the chat of the games: who thinks for it, what it knows, and a question to try it."""

from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QVBoxLayout, QWidget

from ..core import thinking
from ..core.games import houserules
from ..core.language import shown
from .folds import FeatureForm
from .forms import Choice, Form
from .links import go
from .widgets import Line, button, label, set_role

if TYPE_CHECKING:
    from .window import Window

_NOTES = 2000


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
        pnlInside.choice(
            "Who answers",
            "",
            self.objOptions,
            "strMind",
            [
                (thinking.WEBSITE, "Joyeuse, xkillerclan.com"),
                (thinking.HOME, "An AI program at home"),
                *((objMind.strId, f"{objMind.strName}, your key") for objMind in thinking.MINDS),
            ],
            self._another,
        )
        self.lblWhere = label("", "soft")
        pnlInside.add(self.lblWhere, blnJoined=True)
        self.frmHome = Form(self.objBridge, blnPlain=True)
        self.frmHome.text(
            "Address",
            "Ollama, LM Studio and others, here or in your network.",
            self.objOptions,
            "strAddress",
            thinking.USUAL,
        )
        pnlInside.add(self.frmHome)
        self.dicKeys: dict[str, Form] = {}
        for objMind in thinking.MINDS:
            frmKey = self.dicKeys[objMind.strId] = Form(self.objBridge, blnPlain=True)
            frmKey.secret("Key", "", objMind.secret, "Paste your key")
            frmKey.add_row(button("Get key", partial(go, objMind.strPage)), 1, blnJoined=False)
            pnlInside.add(frmKey)
        self.frmModel = Form(self.objBridge, blnPlain=True)
        self.cboModel = Choice()
        self.cboModel.setMinimumWidth(200)
        self._fill([])
        self.cboModel.currentIndexChanged.connect(self._pick)
        self.frmModel.add(Line("Model", "", self.cboModel))
        self.btnLook = button("Look for models", self._look)
        self.frmModel.add_row(self.btnLook, 1, blnJoined=False)
        pnlInside.add(self.frmModel)
        self.txtNotes = QPlainTextEdit(self.objOptions.strNotes)
        self.txtNotes.setFixedHeight(96)
        self.txtNotes.setTabChangesFocus(True)
        self.txtNotes.setPlaceholderText(shown("Rules, Discord, events, and who runs it."))
        self.txtNotes.textChanged.connect(self._note)
        strHelp = (
            "It already knows how full the server is, its map, its rules and the next restart. Write no passwords here."
        )
        pnlInside.add(Line("What it should know", strHelp, self.txtNotes, blnStacked=True))
        self.lblGuard = label("", "soft")
        pnlInside.add(Line("Chat Guard", "", self.lblGuard, blnStacked=True))
        self.frmOnly = Form(self.objBridge, blnPlain=True)
        self.frmOnly.switch(
            "Chat only",
            "No code, websites, homework or other work. It turns that down with a joke.",
            self.objOptions,
            "blnChatOnly",
        )
        pnlInside.add(self.frmOnly)
        pnlInside.switch(
            "Notes to their own account",
            "With !note, players send themselves a note on xkillerclan.com. Needs your xKiller account.",
            self.objOptions,
            "blnNoteHome",
        )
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
        self._show()
        self.refresh()

    def _another(self, _varNew: object) -> None:
        """Somebody else thinks now, who has other models."""
        self.objOptions.strModel = ""
        self._fill([])
        self._show()

    def _show(self) -> None:
        """Shows what belongs to the one who thinks."""
        strMind = self.objOptions.strMind
        self.frmHome.setVisible(strMind == thinking.HOME)
        self.frmModel.setVisible(strMind != thinking.WEBSITE)
        # Joyeuse on the website only ever chats with players.
        self.frmOnly.setVisible(strMind != thinking.WEBSITE)
        for strId, frmKey in self.dicKeys.items():
            frmKey.setVisible(strId == strMind)
        if strMind == thinking.WEBSITE:
            strWords = "Needs your xKiller account. Questions go there, without the names of players."
        elif strMind == thinking.HOME:
            strWords = "Nothing leaves your network."
        else:
            strWords = "Questions go to this service, without the names of players. It may cost money."
        self.lblWhere.setText(shown(strWords))

    # Models

    def _fill(self, lstModels: list[str]) -> None:
        """Puts the models into the list, with the chosen one even when nobody asked for them yet."""
        strNow = self.objOptions.strModel
        self.cboModel.blockSignals(True)
        self.cboModel.clear()
        self.cboModel.addItem(shown("The first one"), "")
        for strModel in sorted({*lstModels, strNow} - {""}, key=str.casefold):
            self.cboModel.addItem(strModel, strModel)
        self.cboModel.setCurrentIndex(max(0, self.cboModel.findData(strNow)))
        self.cboModel.blockSignals(False)

    def _pick(self, _intIndex: int) -> None:
        """Keeps the chosen model."""
        self.objOptions.strModel = str(self.cboModel.currentData() or "")
        self.objBridge.save_soon()

    def _look(self) -> None:
        """Asks which models there are."""
        self.btnLook.setEnabled(False)
        self.objBridge.run(
            lambda: thinking.models(self.objEngine), self._fill, fncEnded=lambda: self.btnLook.setEnabled(True)
        )

    # The rest

    def _note(self) -> None:
        """Keeps what it should know."""
        self.objOptions.strNotes = self.txtNotes.toPlainText()[:_NOTES]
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
        intNo = objPart.turned_down if objPart is not None else 0
        strNo = f"Turned down in a day: {intNo}" if intNo else ""
        strGuard = "Tricks, hacking and questions for passwords are turned down before an AI is asked."
        self.lblGuard.setText(" ".join(shown(strOne) for strOne in (strGuard, strNo) if strOne))
        set_role(self.lblState, "bad" if strProblem else "soft")
