"""The commercial license: the card with the product key, the reminder, and the question for a part that needs one."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import QLineEdit, QWidget

from .. import HOMEPAGE
from ..core import account, commercial, usage
from ..core.account import KEY
from ..core.language import shown
from .links import USE_GUIDE, go
from .widgets import Ask, Card, button, label, row, set_role

if TYPE_CHECKING:
    from .window import Window

# Where somebody asks for a license.
ASK_FOR_ONE = f"{HOMEPAGE}/discussions"
FOR_BUSINESS = "For a business. It opens everything that is not free."


class KeyField(QLineEdit):
    """A field for a product key. A signed one is long, and an email can break it into lines."""

    def __init__(self) -> None:
        """Starts empty."""
        super().__init__()
        self.setPlaceholderText(shown("Product key"))
        self.setAccessibleName(shown("Product key"))
        self.setMaxLength(600)


class License(Card):
    """The license of this app, or a field for its key."""

    def __init__(self, frmWindow: Window, strTitle: str = "Commercial license", strText: str = FOR_BUSINESS) -> None:
        """Builds both. ``refresh`` shows the one that fits."""
        super().__init__(strTitle, strText)
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.layOuter.addSpacing(6)
        self.lblOwner = label("", "fold")
        self.lblSays = label("")
        self.add(self.lblOwner)
        self.add(self.lblSays)
        self.txtKey = KeyField()
        self.txtKey.returnPressed.connect(self._use)
        self.btnUse = button("Activate", self._use)
        self.btnUse.setEnabled(False)
        self.txtKey.textChanged.connect(lambda strWords: self.btnUse.setEnabled(bool(strWords.strip())))
        self.wgtType = QWidget()
        layType = row(self.txtKey, self.btnUse)
        layType.setContentsMargins(0, 0, 0, 0)
        self.wgtType.setLayout(layType)
        self.add(self.wgtType)
        self.btnAsk = button("Ask for a license", lambda: go(ASK_FOR_ONE))
        self.btnRemove = button("Remove key", self._remove, "danger")
        self.add_row(button("What counts as a business", lambda: go(USE_GUIDE)), self.btnAsk, self.btnRemove, 1)
        self.refresh()

    def refresh(self) -> None:
        """Shows the license, or what is missing."""
        objOptions = self.objEngine.settings.objRemote
        blnKey = account.has_key(self.objEngine)
        objSaid = objOptions.objAccount if not blnKey and objOptions.objAccount.blnCommercial else objOptions.objKey
        self.lblOwner.setText(objSaid.strAccount)
        self.lblOwner.setVisible(bool(objSaid.strAccount))
        blnSays = blnKey or objSaid.blnCommercial or bool(objSaid.strRefused)
        if blnSays:
            strWords, strRole = account.describe(objSaid)
            self.lblSays.setText(shown(strWords))
            set_role(self.lblSays, strRole)
        self.lblSays.setVisible(blnSays)
        blnLicensed = commercial.licensed(self.objEngine)
        self.wgtType.setVisible(not blnLicensed)
        self.btnAsk.setVisible(not blnLicensed)
        self.btnRemove.setVisible(blnKey)

    def _use(self) -> None:
        """Reads the key. The field is wiped once it was accepted."""
        strKey = self.txtKey.text().strip()
        if not strKey:
            return
        self.btnUse.setEnabled(False)

        def done(_varNothing: Any) -> None:
            """The key counts."""
            self.txtKey.clear()
            self.refresh()

        self.objBridge.run(
            lambda: account.use_key(self.objEngine, strKey),
            done,
            strSaid="Your commercial license is active.",
            fncEnded=lambda: self.btnUse.setEnabled(bool(self.txtKey.text().strip())),
        )

    def _remove(self) -> None:
        """Takes the key off this computer, after asking."""
        strText = "Customers and the shop need it. The servers keep running."
        if not Ask.sure(self.frmWindow, "Remove the product key?", strText, "Remove", blnDanger=True):
            return

        def done(blnTold: bool) -> None:
            """Says if the website had to be told and was not reached."""
            self.refresh()
            if blnTold:
                self.frmWindow.say("The product key was removed.", "good")
            else:
                self.frmWindow.say(
                    "The product key was removed. The website was not reached, so remove this computer there too.", "warn"
                )

        self.objBridge.run(lambda: account.leave(self.objEngine, KEY), done)


class Reminding(Ask):
    """Reminds a business of its license. Somebody else can say from here that this is a false alarm."""

    def __init__(self, frmWindow: Window) -> None:
        """Shows what was found. Closing it in any way is the same: it comes back another day."""
        objEngine = frmWindow.objEngine
        super().__init__(frmWindow, "Commercial use", objEngine.objReminder.notice, "Get a license")
        self.btnBack.setText(shown("Close"))
        self.blnFalse = False
        if objEngine.objUsage.can_report:
            self.btnFalse = button("Not a business", self._false)
            self.btnFalse.setAutoDefault(False)
            self.layButtons.insertWidget(0, self.btnFalse)

    def _false(self) -> None:
        """Goes on to the report."""
        self.blnFalse = True
        self.reject()

    @staticmethod
    def show_now(frmWindow: Window) -> None:
        """Shows it, and does what was chosen."""
        objAsk = Reminding(frmWindow)
        blnGet = objAsk.exec() == Ask.DialogCode.Accepted
        if objAsk.blnFalse and report(frmWindow):
            return
        frmWindow.objEngine.objReminder.read()
        if blnGet:
            frmWindow.open("about:Commercial license")


def report(frmWindow: Window) -> bool:
    """Reports a false alarm, after saying what is sent. Says if somebody did.

    When the website does not look after installs, nothing is sent and there is nothing to ask.
    """
    objEngine = frmWindow.objEngine
    if not objEngine.objUsage.blocked and objEngine.objUsage.signs == [usage.SAID]:
        # It was only set to a business by mistake, which concerns nobody else.
        objEngine.objUsage.report()
        frmWindow.say("Changed to “For fun”.", "good")
        return True
    if not objEngine.objUsage.activation:
        objEngine.objUsage.report()
        frmWindow.say("You will not be reminded again.", "good")
        return True
    strText = "xKillerMaverick looks at it himself. He gets this install's ID and what the app found."
    if not objEngine.objUsage.blocked:
        strText = f"{shown(strText)} {shown('Until then you are not reminded.')}"
    strTitle = "Ask to be unblocked" if objEngine.objUsage.blocked else "Report a false alarm"
    blnChanges = objEngine.objUsage.blocked and objEngine.objUsage.options.blnForChanges
    strHint = "What did you change? (optional)" if blnChanges else "What is the server for? (optional)"
    strNote = Ask.words(frmWindow, strTitle, strText, "Send", strHint=strHint)
    if strNote is None:
        return False
    objEngine.objUsage.report(strNote)
    blnOffline = objEngine.settings.objRemote.blnOffline
    frmWindow.say("It is sent when you turn offline mode off." if blnOffline else "Your report is on its way.", "good")
    return True


RENTING = (
    "Customers and the shop are for renting out servers. Sharing yours with friends is free, and so is everything else."
)


class NeedsLicense(Ask):
    """Says that a part needs a commercial license, and takes the key right there."""

    def __init__(self, frmWindow: Window, strText: str = RENTING) -> None:
        """Only a key that counts answers this with yes."""
        super().__init__(
            frmWindow,
            "This needs a commercial license",
            strText,
            "Activate",
        )
        self.objEngine, self.objBridge = frmWindow.objEngine, frmWindow.objBridge
        self.txtKey = KeyField()
        self.txtKey.textChanged.connect(self._typed)
        self.layFields.addWidget(self.txtKey)
        self.layFields.addLayout(
            row(
                button("What counts as a business", lambda: go(USE_GUIDE), "link"),
                button("Ask for a license", lambda: go(ASK_FOR_ONE), "link"),
                1,
            )
        )
        self.btnGo.setEnabled(False)
        self.txtKey.setFocus()

    def _typed(self, strWords: str) -> None:
        """Another try begins, so the last answer is old."""
        self.btnGo.setEnabled(bool(strWords.strip()))
        self.lblProblem.hide()

    def accept(self) -> None:
        """Tries the key. The question stays open when it is wrong, with the reason."""
        strKey = self.txtKey.text().strip()
        if not strKey:
            return
        self.btnGo.setEnabled(False)
        lstProblem: list[str] = []

        def use() -> None:
            """Reads the key, in the background because the website may be asked."""
            try:
                account.use_key(self.objEngine, strKey)
                if not commercial.licensed(self.objEngine):
                    lstProblem.append("This product key is not a commercial license.")
            except (RuntimeError, OSError) as excError:
                lstProblem.append(str(excError))

        def done(_varNothing: Any) -> None:
            """Goes on, or says what is wrong."""
            if lstProblem:
                self.lblProblem.setText(shown(lstProblem[0]))
                self.lblProblem.show()
                self.btnGo.setEnabled(True)
                return
            super(NeedsLicense, self).accept()

        self.objBridge.run(use, done)
