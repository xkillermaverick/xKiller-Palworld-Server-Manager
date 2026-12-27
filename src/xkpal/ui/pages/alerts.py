"""Where alerts go, and what they are about."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtWidgets import QCheckBox, QGridLayout, QVBoxLayout, QWidget

from ...core.events import Kind
from ..forms import FeatureForm, Fold, Form
from ..widgets import EDGE, Line, Page, Section, button, label

if TYPE_CHECKING:
    from ..window import Window

KINDS = (
    (Kind.CRASHED, "The server crashed"),
    (Kind.GAVE_UP, "The server keeps crashing"),
    (Kind.BACKUP_FAILED, "A backup failed"),
    (Kind.SAVE_STALLED, "The world stopped saving"),
    (Kind.MEMORY_HIGH, "Memory is over the limit"),
    (Kind.TASK_FAILED, "A job failed"),
    (Kind.STARTED, "The server started"),
    (Kind.STOPPED, "The server stopped"),
    (Kind.RESTARTING, "The server is restarting"),
    (Kind.UPDATE_AVAILABLE, "A Palworld update is out"),
    (Kind.UPDATED, "The server was updated"),
    (Kind.BACKUP_DONE, "A backup was made"),
    (Kind.RESTORED, "A backup was restored"),
    (Kind.PLAYER_JOINED, "A player joined"),
    (Kind.PLAYER_LEFT, "A player left"),
    (Kind.PLAYER_MODERATED, "A player was kicked or banned"),
)


class Alerts(Page):
    def __init__(self, window: Window) -> None:
        super().__init__("Alerts")
        self.window_, self.engine, self.bridge = window, window.engine, window.bridge
        form = FeatureForm(self.bridge, "notifications", lambda on: self.ways.setVisible(on), "Send alerts")
        self.form = form.inside
        self.add(form)
        self._kinds()
        self.ways = Section("Where they go", "Use as many as you like.")
        self.ways.setVisible(form.power.isChecked())
        self.places = QVBoxLayout()
        self.places.setSpacing(10)
        self.places.setContentsMargins(0, 6, 0, 0)
        self.ways.outer.addLayout(self.places)
        self.add(self.ways)
        for build in (self._discord, self._email, self._ntfy, self._webhook):
            build()
        self.finish()

    def _kinds(self) -> None:
        options = self.engine.settings.notifications
        self.form.add(label("Tell me when", "name"))
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setContentsMargins(EDGE[0], 0, EDGE[2], 4)
        grid.setVerticalSpacing(8)
        half = (len(KINDS) + 1) // 2
        for index, (kind, words) in enumerate(KINDS):
            box = QCheckBox(words)
            box.setChecked(kind in options.kinds)
            box.toggled.connect(lambda on, kind=kind: self._kind(kind, on))
            grid.addWidget(box, index % half, index // half)
        self.form.add(holder, joined=True)
        self.form.add(label("Players joining and leaving also need Player history, under Players.", "soft"), joined=True)

    def _kind(self, kind: str, on: bool) -> None:
        options = self.engine.settings.notifications
        options.kinds = [name for name in options.kinds if name != kind] + ([str(kind)] if on else [])
        self.bridge.save_soon()

    def _way(self, title: str, text: str, target) -> Form:
        """A place alerts can go: its switch, and its details while it is on."""
        fold = Fold(self.bridge, title, text, target.enabled, lambda on: setattr(target, "enabled", on))
        self.places.addWidget(fold)
        return fold.inside

    def _test(self, inside: Form, name: str) -> None:
        from ...core.parts import notify

        inside.add_row(
            button("Send a test", lambda: self.bridge.run(lambda: notify.send_test(self.engine, name), said="Test sent.")), 1
        )

    def _discord(self) -> None:
        target = self.engine.settings.notifications.discord
        inside = self._way("Discord channel", "Posts through a webhook, so no bot is needed.", target)
        inside.secret(
            "Webhook address",
            "In Discord, open the channel's settings, then Integrations, then Webhooks.",
            "discord_webhook",
            "https://discord.com/api/webhooks/",
        )
        inside.text("Name shown in Discord", "", target, "name", limit=80)
        self._test(inside, "discord")

    def _email(self) -> None:
        target = self.engine.settings.notifications.email
        inside = self._way("Email", "Gmail and Outlook need an app password, not your normal one.", target)
        inside.text("Mail server", "", target, "host")
        inside.number("Port", "", target, "port")
        inside.choice(
            "Security",
            "",
            target,
            "security",
            (
                ("starttls", "STARTTLS, usually port 587"),
                ("tls", "TLS, usually port 465"),
                ("none", "None, home networks only"),
            ),
        )
        inside.text("User name", "", target, "username")
        inside.secret("Password", "", "email_password")
        inside.text("From", "Leave it empty to use the user name.", target, "sender")
        from PySide6.QtWidgets import QLineEdit

        to = QLineEdit(", ".join(target.recipients))
        to.setPlaceholderText("you@example.com, friend@example.com")

        def keep() -> None:
            new = [part.strip() for part in to.text().split(",") if part.strip()]
            if new != target.recipients:
                target.recipients = new
                self.bridge.save_soon()

        to.editingFinished.connect(keep)
        inside.add(Line("To", "", to, stacked=True))
        self._test(inside, "email")

    def _ntfy(self) -> None:
        target = self.engine.settings.notifications.ntfy
        inside = self._way("Phone, through ntfy", "A free app that shows alerts on iPhone and Android.", target)
        inside.secret(
            "Topic",
            "Pick a long name nobody can guess, then add the same one in the ntfy app.",
            "ntfy_topic",
            "my-server-k3v9x2",
        )
        inside.text("Server", "Change this only if you run your own.", target, "server")
        inside.secret("Access token", "Only needed for a private topic.", "ntfy_token")
        self._test(inside, "ntfy")

    def _webhook(self) -> None:
        target = self.engine.settings.notifications.webhook
        inside = self._way("Any other service", "Sends each alert as JSON to an address you choose.", target)
        inside.secret("Address", "", "webhook_url", "https://example.com/alerts")
        self._test(inside, "webhook")
        self.problem = label("", "bad")
        self.places.addWidget(self.problem)

    def refresh(self) -> None:
        runtime = self.engine.features.get("notifications")
        self.problem.setText(runtime.last_error if runtime and runtime.last_error else "")
        self.problem.setVisible(bool(self.problem.text()))


create = Alerts
