"""Where alerts go, and what they are about."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QCheckBox, QLineEdit, QVBoxLayout, QWidget

from ...core.events import Kind
from ...core.language import shown
from ..closed import Closed
from ..flow import Columns
from ..folds import FeatureForm, Fold
from ..forms import Choice, Form
from ..widgets import EDGE, Line, Page, Section, Switch, button, label

if TYPE_CHECKING:
    from ..window import Window

KINDS = (
    (Kind.CRASHED, "The server crashed"),
    (Kind.CRASH_REASON, "Why the server crashed"),
    (Kind.GAVE_UP, "The server keeps crashing"),
    (Kind.BACKUP_FAILED, "A backup failed"),
    (Kind.SAVE_STALLED, "The world stopped saving"),
    (Kind.MEMORY_HIGH, "Memory is over the limit"),
    (Kind.TASK_FAILED, "A job failed"),
    (Kind.STARTED, "The server started"),
    (Kind.STOPPED, "The server stopped"),
    (Kind.RESTARTING, "The server is restarting"),
    (Kind.PAUSED, "The server was paused or resumed"),
    (Kind.UPDATE_AVAILABLE, "A Palworld update is out"),
    (Kind.UPDATED, "The server was updated"),
    (Kind.BACKUP_DONE, "A backup was made"),
    (Kind.RESTORED, "A backup was restored"),
    (Kind.PLAYER_JOINED, "A player joined"),
    (Kind.PLAYER_LEFT, "A player left"),
    (Kind.PLAYER_MILESTONE, "A player reached a milestone"),
    (Kind.PLAYER_MODERATED, "A player was kicked or banned"),
    (Kind.PLAYER_RULE, "A player broke one of your rules"),
    (Kind.THREAT, "A virus scanner warns about a file"),
    (Kind.WATCH, "The protection watch noticed something"),
    (Kind.UNREACHABLE, "A linked server does not answer"),
    (Kind.QUESTION, "Somebody asks for help"),
)


class Alerts(Page):
    """The page that chooses which alerts to send, and where."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Alerts")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        pnlForm = FeatureForm(self.objBridge, "notifications", lambda blnOn: self.wgtWays.setVisible(blnOn), "Send alerts")
        self.pnlForm = pnlForm.pnlInside
        self.add(pnlForm)
        self._kinds()
        self.wgtWays = Section("Send to", "")
        self.wgtWays.setVisible(pnlForm.chkPower.isChecked())
        self.layPlaces = QVBoxLayout()
        self.layPlaces.setSpacing(10)
        self.layPlaces.setContentsMargins(0, 6, 0, 0)
        self.wgtWays.layOuter.addLayout(self.layPlaces)
        self.add(self.wgtWays)
        for fncBuild in (self._discord, self._pushover, self._ntfy, self._telegram, self._slack, self._email, self._webhook):
            fncBuild()
        pnlGreetings = Form(self.objBridge)
        pnlGreetings.switch(
            "Greetings",
            "Holiday wishes and messages from xKiller Clan, here in the app.",
            self.objEngine.settings.objInterface,
            "blnGreetings",
        )
        self.add(pnlGreetings)
        self.finish()

    def _kinds(self) -> None:
        """Shows a check box for every kind of event."""
        objOptions = self.objEngine.settings.objNotifications
        self.pnlForm.add(label("Tell me when", "name"))
        wgtHolder = QWidget()
        layGrid = Columns(wgtHolder, 8)
        layGrid.setContentsMargins(EDGE[0], 0, EDGE[2], 4)
        for enmKind, strWords in KINDS:
            chkBox = QCheckBox(shown(strWords))
            chkBox.setChecked(enmKind in objOptions.lstKinds)
            chkBox.toggled.connect(lambda blnOn, enmKind=enmKind: self._kind(enmKind, blnOn))
            layGrid.addWidget(chkBox)
        self.pnlForm.add(wgtHolder, blnJoined=True)
        self.pnlForm.add(label("Joining, leaving and milestones need Player history.", "soft"), blnJoined=True)
        self._words()

    def _words(self) -> None:
        """One kind at a time: the owner's own words for it, and if it makes a sound."""
        objOptions = self.objEngine.settings.objNotifications
        cboKind, txtWords, chkSound = Choice(), QLineEdit(), Switch("Sound", True)
        for enmKind, strWords in KINDS:
            cboKind.addItem(shown(strWords), str(enmKind))
        cboKind.setAccessibleName(shown("Message"))
        txtWords.setMaxLength(200)
        txtWords.setMinimumWidth(260)
        txtWords.setPlaceholderText(shown("As it is"))

        def read() -> None:
            """Shows what is saved for the chosen kind."""
            strKind = cboKind.currentData()
            txtWords.setText(objOptions.dicWords.get(strKind, ""))
            with QSignalBlocker(chkSound):
                chkSound.setChecked(strKind not in objOptions.lstSilent)

        def keep() -> None:
            """Keeps the words. Without any, the message is as it always was."""
            strKind, strOwn = cboKind.currentData(), " ".join(txtWords.text().split())
            if strOwn != objOptions.dicWords.get(strKind, ""):
                objOptions.dicWords = (
                    {**objOptions.dicWords, strKind: strOwn}
                    if strOwn
                    else {strOne: strHave for strOne, strHave in objOptions.dicWords.items() if strOne != strKind}
                )
                self.objBridge.save_soon()

        def sound(blnOn: bool) -> None:
            """Keeps if it makes a sound."""
            strKind = cboKind.currentData()
            lstOther = [strOne for strOne in objOptions.lstSilent if strOne != strKind]
            objOptions.lstSilent = lstOther if blnOn else [*lstOther, strKind]
            self.objBridge.save_soon()

        cboKind.currentIndexChanged.connect(read)
        txtWords.editingFinished.connect(keep)
        chkSound.toggled.connect(sound)
        read()
        self.pnlForm.add(Line("Message", "", cboKind))
        strHelp = "{message} stands for the usual sentence, {server} for the name of the server."
        self.pnlForm.add(Line("Your own words", strHelp, txtWords), blnJoined=True)
        strHelp = "Discord, Telegram, ntfy, Pushover, Bark and Gotify can do without."
        self.pnlForm.add(Line("Sound", strHelp, chkSound), blnJoined=True)
        self.cboKind, self.txtWords, self.chkSound = cboKind, txtWords, chkSound

    def _kind(self, strKind: str, blnOn: bool) -> None:
        """Adds or removes one kind of event."""
        objOptions = self.objEngine.settings.objNotifications
        objOptions.lstKinds = [strName for strName in objOptions.lstKinds if strName != strKind] + (
            [str(strKind)] if blnOn else []
        )
        self.objBridge.save_soon()

    def _way(self, strTitle: str, strText: str, objTarget) -> Form:
        """A place alerts can go: its switch, and its details while it is on."""
        pnlFold = Fold(
            self.objBridge, strTitle, strText, objTarget.blnEnabled, lambda blnOn: setattr(objTarget, "blnEnabled", blnOn)
        )
        self.layPlaces.addWidget(pnlFold)
        return pnlFold.pnlInside

    def _test(self, pnlInside: Form, strName: str) -> None:
        """Adds a button that sends a test alert."""
        from ...core.parts import notify

        pnlInside.add_row(
            button(
                "Send test",
                lambda: self.objBridge.run(lambda: notify.send_test(self.objEngine, strName), strSaid="Test sent."),
            ),
            1,
        )

    def _discord(self) -> None:
        """The fields for a Discord channel."""
        objTarget = self.objEngine.settings.objNotifications.objDiscord
        pnlInside = self._way("Discord channel", "", objTarget)
        pnlInside.add(Closed(self.objBridge, "discord.alerts"))
        pnlInside.secret(
            "Webhook address",
            "In Discord, open the channel's settings, then Integrations, then Webhooks.",
            "discord_webhook",
            "https://discord.com/api/webhooks/",
        )
        pnlInside.text("Name shown in Discord", "", objTarget, "strName", intLimit=80)
        self._test(pnlInside, "discord")

    def _email(self) -> None:
        """The fields for email."""
        objTarget = self.objEngine.settings.objNotifications.objEmail
        pnlInside = self._way("Email", "Gmail and Outlook need an app password.", objTarget)
        pnlInside.text("Mail server", "", objTarget, "strHost")
        pnlInside.number("Port", "", objTarget, "intPort")
        pnlInside.choice(
            "Security",
            "",
            objTarget,
            "strSecurity",
            (
                ("starttls", "STARTTLS, usually port 587"),
                ("tls", "TLS, usually port 465"),
                ("none", "None, home networks only"),
            ),
        )
        pnlInside.text("User name", "", objTarget, "strUsername")
        pnlInside.secret("Password", "", "email_password")
        pnlInside.text("Sender", "Leave it empty to use the user name.", objTarget, "strSender")
        txtTo = QLineEdit(", ".join(objTarget.lstRecipients))
        txtTo.setPlaceholderText(shown("you@example.com, friend@example.com"))

        def keep() -> None:
            """Keeps the addresses, which are typed with commas between them."""
            lstNew = [strPart.strip() for strPart in txtTo.text().split(",") if strPart.strip()]
            if lstNew != objTarget.lstRecipients:
                objTarget.lstRecipients = lstNew
                self.objBridge.save_soon()

        txtTo.editingFinished.connect(keep)
        pnlInside.add(Line("To", "", txtTo, blnStacked=True))
        self._test(pnlInside, "email")

    def _ntfy(self) -> None:
        """The fields for ntfy."""
        objTarget = self.objEngine.settings.objNotifications.objNtfy
        pnlInside = self._way("Phone, through ntfy", "Free app for iPhone and Android.", objTarget)
        pnlInside.secret(
            "Topic",
            "Pick a long name nobody can guess, then add the same one in the ntfy app.",
            "ntfy_topic",
            "my-server-k3v9x2",
        )
        pnlInside.text("Server", "Change this only if you run your own.", objTarget, "strServer")
        pnlInside.secret("Access token", "Only needed for a private topic.", "ntfy_token")
        self._test(pnlInside, "ntfy")

    def _pushover(self) -> None:
        """The fields for Pushover."""
        objTarget = self.objEngine.settings.objNotifications.objPushover
        pnlInside = self._way(
            "Phone, through Pushover", "An app for iPhone and Android. It costs a few dollars once.", objTarget
        )
        pnlInside.secret("User key", "On your first page at pushover.net.", "pushover_user")
        pnlInside.secret("Application token", "Make an application at pushover.net and copy its token.", "pushover_token")
        pnlInside.text("Device", "Leave it empty for all your devices.", objTarget, "strDevice", intLimit=25)
        pnlInside.switch("Problems break through quiet hours", "A crash makes a sound even at night.", objTarget, "blnLoud")
        self._test(pnlInside, "pushover")

    def _telegram(self) -> None:
        """The fields for Telegram."""
        objTarget = self.objEngine.settings.objNotifications.objTelegram
        pnlInside = self._way("Telegram", "Uses the bot you set up under Bots and commands.", objTarget)
        pnlInside.text("Chat", "Leave empty to message everyone on the bot's list.", objTarget, "strChat", "-1001234567890")
        self._test(pnlInside, "telegram")

    def _slack(self) -> None:
        """The fields for a Slack channel."""
        objTarget = self.objEngine.settings.objNotifications.objSlack
        pnlInside = self._way("Slack channel", "", objTarget)
        pnlInside.secret(
            "Webhook address",
            "Make a Slack app and turn on Incoming Webhooks.",
            "slack_webhook",
            "https://hooks.slack.com/services/",
        )
        self._test(pnlInside, "slack")

    def _webhook(self) -> None:
        """The fields for any other web address."""
        objTarget = self.objEngine.settings.objNotifications.objWebhook
        pnlInside = self._way(
            "Other service", "Home Assistant, Gotify, Bark, WeCom, DingTalk, or JSON to your own address.", objTarget
        )
        pnlInside.secret("Address", "", "webhook_url", "https://example.com/alerts")
        pnlInside.secret("Signing key", "Optional. Your program can then check that a message is real.", "webhook_key")
        self._test(pnlInside, "webhook")
        self.lblProblem = label("", "bad")
        self.layPlaces.addWidget(self.lblProblem)

    def refresh(self) -> None:
        """Shows why the last alert was not sent, if that happened."""
        objRuntime = self.objEngine.objFeatures.get("notifications")
        self.lblProblem.setText(shown("\n".join(objRuntime.dicLastError.values()) if objRuntime else ""))
        self.lblProblem.setVisible(bool(self.lblProblem.text()))


create = Alerts
