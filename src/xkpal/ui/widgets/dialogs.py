"""The small window that asks before something happens."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import (
    QDialog,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from ...core.language import shown
from ..focus import TabKey
from .basics import button, label, row


class Ask(TabKey, QDialog):
    """A question whose buttons say exactly what will happen."""

    def __init__(self, wgtParent: QWidget, strTitle: str, strText: str, strAction: str, *, blnDanger: bool = False) -> None:
        """Prepares a question with two buttons. The safe one is chosen when it is dangerous."""
        super().__init__(wgtParent)
        self.setWindowTitle(shown(strTitle))
        self.setMinimumWidth(460)
        self.layBody = QVBoxLayout(self)
        self.layBody.setContentsMargins(26, 22, 26, 20)
        self.layBody.setSpacing(12)
        self.layBody.addWidget(label(strTitle, "section"))
        if strText:
            self.layBody.addWidget(label(strText, "soft"))
        self.layFields = QVBoxLayout()
        self.layFields.setSpacing(6)
        self.layBody.addLayout(self.layFields)
        self.lblProblem = label("", "bad")
        self.lblProblem.hide()
        self.layBody.addWidget(self.lblProblem)
        self.btnBack = btnBack = button("Cancel", self.reject)
        self.btnGo = button(strAction, self.accept, "destroy" if blnDanger else "primary")
        self.layBody.addSpacing(6)
        self.layButtons = row(1, btnBack, self.btnGo)
        self.layBody.addLayout(self.layButtons)
        if blnDanger:
            btnBack.setDefault(True)
            btnBack.setFocus()
        else:
            self.btnGo.setDefault(True)

    def fit(self) -> None:
        """Makes the window as tall as what is in it."""
        # What was shown or hidden just now is measured anew, from the inside out, and not with the next event.
        for wgtOne in reversed(self.findChildren(QWidget)):
            if wgtOne.layout() is not None:
                wgtOne.layout().activate()
        # Qt guesses the height of wrapped text from a narrow window, which leaves gaps in a wide one.
        self.ensurePolished()
        self.layBody.activate()
        intWide = max(self.minimumWidth(), self.layBody.minimumSize().width())
        self.resize(
            intWide, self.layBody.heightForWidth(intWide) if self.layBody.hasHeightForWidth() else self.sizeHint().height()
        )

    def exec(self) -> int:
        """Freed once answered, so questions do not pile up in memory."""
        self.fit()
        intAnswer = super().exec()
        self.deleteLater()
        return intAnswer

    @classmethod
    def sure(cls, wgtParent: QWidget, strTitle: str, strText: str, strAction: str, *, blnDanger: bool = False) -> bool:
        """Asks and says if the answer was yes."""
        return cls(wgtParent, strTitle, strText, strAction, blnDanger=blnDanger).exec() == QDialog.DialogCode.Accepted

    @classmethod
    def words(
        cls,
        wgtParent: QWidget,
        strTitle: str,
        strText: str,
        strAction: str,
        strStart: str = "",
        strHint: str = "",
        tupMore: tuple[str, Callable[[], object]] | None = None,
        **varMore: Any,
    ) -> str | None:
        """Ask for one line of text. None means the user backed out. ``tupMore`` is a button for those who have none yet."""
        objDialog = cls(wgtParent, strTitle, strText, strAction, **varMore)
        txtField = QLineEdit(strStart)
        txtField.setPlaceholderText(shown(strHint))
        txtField.setAccessibleName(shown(strTitle))
        txtField.setMaxLength(300)
        objDialog.layFields.addWidget(txtField)
        if tupMore is not None:
            btnMore = button(*tupMore)
            btnMore.setAutoDefault(False)
            objDialog.layButtons.insertWidget(0, btnMore)
        txtField.setFocus()
        return txtField.text().strip() if objDialog.exec() == QDialog.DialogCode.Accepted else None
