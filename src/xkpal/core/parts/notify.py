"""Sends chosen events to every alert service that is switched on."""

from __future__ import annotations

import json
import logging
import queue
import smtplib
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from email.message import EmailMessage

from ..download import USER_AGENT
from ..engine import Engine
from ..events import Event, Level
from ..features import BaseRuntime

log = logging.getLogger(__name__)

COLORS = {Level.INFO: 0x4F86A6, Level.GOOD: 0x3E9B6E, Level.WARNING: 0xC98A1B, Level.ERROR: 0xB3202A}
IDLE = 20


class AlertError(RuntimeError):
    pass


def _post(url: str, data: bytes, headers: dict[str, str]) -> None:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise AlertError("The web address is not valid.")
    request = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, **headers}, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            response.read(4096)
    except urllib.error.HTTPError as error:
        error.close()
        if error.code in (401, 403, 404):
            raise AlertError(f"{parts.hostname} refused the message ({error.code}). Check the address.") from error
        raise AlertError(f"{parts.hostname} answered with error {error.code}.") from error
    except OSError as error:
        raise AlertError(f"Could not reach {parts.hostname}.") from error


def send_discord(engine: Engine, event: Event) -> None:
    url = engine.secrets.get("discord_webhook")
    host = urllib.parse.urlsplit(url).hostname or ""
    if not url.startswith("https://") or not (host == "discord.com" or host.endswith((".discord.com", "discordapp.com"))):
        raise AlertError("Paste the webhook address from Discord first.")
    embed = {
        "title": event.title[:256],
        "description": event.detail[:2000],
        "color": COLORS.get(Level(event.level), COLORS[Level.INFO]),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(event.at)),
    }
    body = {
        "username": engine.settings.notifications.discord.name[:80] or "Palworld server",
        "embeds": [embed],
        # Player names can contain @everyone. Nothing in an alert may ping anyone.
        "allowed_mentions": {"parse": []},
    }
    _post(url, json.dumps(body).encode(), {"Content-Type": "application/json"})


def send_email(engine: Engine, event: Event) -> None:
    options = engine.settings.notifications.email
    sender = options.sender or options.username
    if not options.host or not sender or not options.recipients:
        raise AlertError("Fill in the mail server, sender and at least one recipient.")
    message = EmailMessage()
    message["Subject"] = " ".join(f"Palworld server: {event.title}".split())
    message["From"] = sender
    message["To"] = ", ".join(options.recipients)
    message.set_content(f"{event.title}\n\n{event.detail}\n\n{time.strftime('%c', time.localtime(event.at))}\n")
    context = ssl.create_default_context()
    try:
        if options.security == "tls":
            connection: smtplib.SMTP = smtplib.SMTP_SSL(options.host, options.port, timeout=20, context=context)
        else:
            connection = smtplib.SMTP(options.host, options.port, timeout=20)
        with connection:
            if options.security == "starttls":
                connection.starttls(context=context)
            password = engine.secrets.get("email_password")
            if options.username and password:
                connection.login(options.username, password)
            connection.send_message(message)
    except smtplib.SMTPAuthenticationError as error:
        raise AlertError("The mail server refused the sign-in. Gmail needs an app password here.") from error
    except (OSError, smtplib.SMTPException) as error:
        raise AlertError(f"The mail server did not accept the message: {error}") from error


def send_ntfy(engine: Engine, event: Event) -> None:
    topic = engine.secrets.get("ntfy_topic").strip()
    if not topic:
        raise AlertError("Enter an ntfy topic first.")
    priority = {Level.ERROR: 5, Level.WARNING: 4}.get(Level(event.level), 3)
    body = {"topic": topic, "title": event.title, "message": event.detail or event.title, "priority": priority}
    headers = {"Content-Type": "application/json"}
    if token := engine.secrets.get("ntfy_token"):
        headers["Authorization"] = f"Bearer {token}"
    _post(engine.settings.notifications.ntfy.server.rstrip("/"), json.dumps(body).encode(), headers)


def send_webhook(engine: Engine, event: Event) -> None:
    body = {"kind": event.kind, "title": event.title, "detail": event.detail, "level": event.level, "at": event.at}
    _post(engine.secrets.get("webhook_url"), json.dumps(body).encode(), {"Content-Type": "application/json"})


Sender = Callable[[Engine, Event], None]
SENDERS: dict[str, tuple[str, Sender]] = {
    "discord": ("Discord", send_discord),
    "email": ("Email", send_email),
    "ntfy": ("ntfy", send_ntfy),
    "webhook": ("Web address", send_webhook),
}


def send_test(engine: Engine, name: str) -> None:
    SENDERS[name][1](engine, Event("test", "Test alert", "Alerts from your Palworld server will look like this."))


class Alerts(BaseRuntime):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self._queue: queue.Queue[Event] = queue.Queue(maxsize=100)
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._stopping = threading.Event()
        self._unsubscribe: Callable[[], None] | None = None
        self.last_error: dict[str, str] = {}

    def start(self) -> None:
        self._unsubscribe = self.engine.bus.subscribe(self._heard)

    def stop(self) -> None:
        if self._unsubscribe:
            self._unsubscribe()
        self._stopping.set()

    def _heard(self, message: object) -> None:
        if not isinstance(message, Event) or message.kind not in self.engine.settings.notifications.kinds:
            return
        try:
            self._queue.put_nowait(message)
        except queue.Full:
            log.warning("Too many alerts are waiting, so one was dropped")
            return
        with self._lock:
            if self._worker is None:
                self._worker = self.engine.background(self._work, "alerts")

    def _work(self) -> None:
        """Runs while there is something to send, then ends."""
        while not self._stopping.is_set():
            try:
                event = self._queue.get(timeout=IDLE)
            except queue.Empty:
                with self._lock:
                    if self._queue.empty():
                        self._worker = None
                        return
                continue
            for name, (label, sender) in SENDERS.items():
                if getattr(self.engine.settings.notifications, name).enabled:
                    self._deliver(name, label, sender, event)

    def _deliver(self, name: str, label: str, sender: Sender, event: Event) -> None:
        for pause in (3, 15, 0):
            try:
                sender(self.engine, event)
                self.last_error.pop(name, None)
                return
            except AlertError as error:
                self.last_error[name] = str(error)
                log.warning("%s alert failed: %s", label, error)
            if pause and self._stopping.wait(pause):
                return


def create(engine: Engine) -> Alerts:
    return Alerts(engine)
