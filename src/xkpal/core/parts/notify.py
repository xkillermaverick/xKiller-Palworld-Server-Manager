"""Sends chosen events to every alert service that is switched on."""

from __future__ import annotations

import contextlib
import json
import logging
import queue
import re
import smtplib
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import replace
from email.message import EmailMessage
from email.utils import formataddr, formatdate

from .. import account
from ..business import signed
from ..download import USER_AGENT
from ..engine import Engine
from ..events import Event, Level
from ..features import BaseRuntime
from . import telegram

logApp = logging.getLogger(__name__)

COLORS = {Level.INFO: 0x4F86A6, Level.GOOD: 0x3E9B6E, Level.WARNING: 0xC98A1B, Level.ERROR: 0xB3202A}
IDLE = 20
PUSHOVER = "https://api.pushover.net/1/messages.json"
# A whole web address, or one sign that means something to Discord.
_rgxSigns = re.compile(r"https?://\S+|[\\*_~`|<>\[\]#]")


class AlertError(RuntimeError):
    """An alert could not be sent, in words the user can read."""

    pass


class _NoDetours(urllib.request.HTTPRedirectHandler):
    """Refuses to be sent on. The message would be lost on the way, and a token could reach somebody else."""

    def redirect_request(self, *_varAnything: object) -> None:
        """Never follows, so the answer counts as an error that is shown."""
        return None


_objOpener = urllib.request.build_opener(_NoDetours)


def _post(strUrl: str, bytData: bytes, dicHeaders: dict[str, str]) -> str:
    """Sends one alert to a web address. Returns the start of the answer."""
    objParts = urllib.parse.urlsplit(strUrl)
    if objParts.scheme not in ("https", "http") or not objParts.hostname:
        raise AlertError("The web address is not valid.")
    objRequest = urllib.request.Request(
        strUrl, data=bytData, headers={"User-Agent": USER_AGENT, **dicHeaders}, method="POST"
    )
    try:
        with _objOpener.open(objRequest, timeout=15) as objResponse:
            return str(objResponse.read(4096).decode("utf-8", "replace"))
    except urllib.error.HTTPError as excError:
        excError.close()
        if excError.code in (401, 403, 404):
            raise AlertError(f"{objParts.hostname} refused the message ({excError.code}). Check the address.") from excError
        raise AlertError(f"{objParts.hostname} answered with error {excError.code}.") from excError
    except OSError as excError:
        raise AlertError(f"Could not reach {objParts.hostname}.") from excError


def _told(objEngine: Engine, objEvent: Event) -> Event:
    """The same event in the language that was chosen for messages, or in the owner's own words."""
    strTitle = objEngine.told(objEvent.strTitle)
    if strOwn := objEngine.settings.objNotifications.dicWords.get(objEvent.strKind, "").strip():
        strTitle = strOwn.replace("{server}", objEngine.server_name).replace("{message}", strTitle)
    return replace(objEvent, strTitle=strTitle, strDetail=objEngine.told(objEvent.strDetail))


def _silent(objEngine: Engine, objEvent: Event) -> bool:
    """Says if this kind of event comes without a sound, where a service can do that."""
    return objEvent.strKind in objEngine.settings.objNotifications.lstSilent


def _seal(objEngine: Engine) -> str:
    """The newest seal of the event log. Out there, nobody on this computer can change it any more."""
    strWitness = objEngine.objEventFile.witness
    return f"{objEngine.told('Seal')} {strWitness}" if strWitness else ""


def plain(strText: str) -> str:
    """The text as it is, so a player's name cannot turn into a link or a heading on Discord."""
    return _rgxSigns.sub(lambda mchSign: mchSign[0] if len(mchSign[0]) > 1 else f"\\{mchSign[0]}", strText)


def send_discord(objEngine: Engine, objEvent: Event) -> None:
    """Sends an alert to a Discord channel."""
    if strRefusal := account.refusal(objEngine, "discord.alerts"):
        raise AlertError(strRefusal)
    strUrl = objEngine.objSecrets.get("discord_webhook")
    strHost = urllib.parse.urlsplit(strUrl).hostname or ""
    if not strUrl.startswith("https://") or not (
        strHost in ("discord.com", "discordapp.com") or strHost.endswith((".discord.com", ".discordapp.com"))
    ):
        raise AlertError("Paste the webhook address from Discord first.")
    dicEmbed = {
        "title": plain(objEvent.strTitle)[:256],
        "description": plain(objEvent.strDetail)[:2000],
        "color": COLORS.get(Level(objEvent.strLevel), COLORS[Level.INFO]),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(objEvent.dblAt)),
        **({"footer": {"text": strSeal}} if (strSeal := _seal(objEngine)) else {}),
    }
    dicBody = {
        "username": objEngine.settings.objNotifications.objDiscord.strName[:80] or "Palworld server",
        "embeds": [dicEmbed],
        # Player names can contain @everyone. Nothing in an alert may ping anyone.
        "allowed_mentions": {"parse": []},
        **({"flags": 4096} if _silent(objEngine, objEvent) else {}),
    }
    _post(strUrl, json.dumps(dicBody).encode(), {"Content-Type": "application/json"})


def send_email(objEngine: Engine, objEvent: Event) -> None:
    """Sends an alert by email."""
    lstTo = objEngine.settings.objNotifications.objEmail.lstRecipients
    if not lstTo:
        raise AlertError("Fill in the mail server, sender and at least one recipient.")
    strText = (
        f"{objEvent.strTitle}\n\n{objEvent.strDetail}\n\n{time.strftime('%c', time.localtime(objEvent.dblAt))}\n"
        f"{_seal(objEngine)}\n"
    )
    post_mail(objEngine, lstTo, f"Palworld server: {objEvent.strTitle}", strText)


def post_mail(objEngine: Engine, lstTo: Sequence[str], strSubject: str, strText: str, strFrom: str = "") -> None:
    """Hands an email to the mail server, over an encrypted connection unless the user turned that off."""
    objOptions = objEngine.settings.objNotifications.objEmail
    strSender = objOptions.strSender or objOptions.strUsername
    if not objOptions.strHost or not strSender:
        raise AlertError("Fill in the mail server and the sender under Alerts first.")
    objMessage = EmailMessage()
    objMessage["Subject"] = " ".join(strSubject.split())
    objMessage["From"] = formataddr((" ".join(strFrom.split()), strSender)) if strFrom else strSender
    objMessage["To"] = ", ".join(lstTo)
    objMessage["Date"] = formatdate(localtime=True)
    objMessage.set_content(strText)
    objContext = ssl.create_default_context()
    try:
        if objOptions.strSecurity == "tls":
            objConnection: smtplib.SMTP = smtplib.SMTP_SSL(
                objOptions.strHost, objOptions.intPort, timeout=20, context=objContext
            )
        else:
            objConnection = smtplib.SMTP(objOptions.strHost, objOptions.intPort, timeout=20)
        with objConnection:
            if objOptions.strSecurity == "starttls":
                objConnection.starttls(context=objContext)
            strPassword = objEngine.objSecrets.get("email_password")
            if objOptions.strUsername and strPassword:
                objConnection.login(objOptions.strUsername, strPassword)
            objConnection.send_message(objMessage)
    except smtplib.SMTPAuthenticationError as excError:
        raise AlertError("The mail server refused the sign-in. Gmail needs an app password here.") from excError
    except (OSError, smtplib.SMTPException) as excError:
        raise AlertError(f"The mail server did not accept the message: {excError}") from excError


def send_ntfy(objEngine: Engine, objEvent: Event) -> None:
    """Sends an alert to a phone through ntfy."""
    strTopic = objEngine.objSecrets.get("ntfy_topic").strip()
    if not strTopic:
        raise AlertError("Enter an ntfy topic first.")
    intPriority = {Level.ERROR: 5, Level.WARNING: 4}.get(Level(objEvent.strLevel), 3)
    intPriority = 2 if _silent(objEngine, objEvent) else intPriority
    dicBody = {
        "topic": strTopic,
        "title": objEvent.strTitle,
        "message": objEvent.strDetail or objEvent.strTitle,
        "priority": intPriority,
    }
    dicHeaders = {"Content-Type": "application/json"}
    if strToken := objEngine.objSecrets.get("ntfy_token"):
        dicHeaders["Authorization"] = f"Bearer {strToken}"
    _post(objEngine.settings.objNotifications.objNtfy.strServer.rstrip("/"), json.dumps(dicBody).encode(), dicHeaders)


def send_pushover(objEngine: Engine, objEvent: Event) -> None:
    """Sends an alert to a phone through Pushover."""
    objOptions = objEngine.settings.objNotifications.objPushover
    strToken, strUser = objEngine.objSecrets.get("pushover_token"), objEngine.objSecrets.get("pushover_user")
    if not strToken or not strUser:
        raise AlertError("Enter your Pushover user key and an application token first.")
    dicBody = {
        "token": strToken,
        "user": strUser,
        "title": objEvent.strTitle[:250],
        "message": (objEvent.strDetail or objEvent.strTitle)[:1024],
        "priority": -1 if _silent(objEngine, objEvent) else int(objOptions.blnLoud and objEvent.strLevel == Level.ERROR),
        "timestamp": round(objEvent.dblAt),
    }
    if objOptions.strDevice:
        dicBody["device"] = objOptions.strDevice[:25]
    _post(PUSHOVER, json.dumps(dicBody).encode(), {"Content-Type": "application/json"})


def send_telegram(objEngine: Engine, objEvent: Event) -> None:
    """Sends an alert through the Telegram bot, to one chat or to everybody the bot knows."""
    strToken = objEngine.objSecrets.get("telegram_token")
    strChat = objEngine.settings.objNotifications.objTelegram.strChat.strip()
    lstChats = [strChat] if strChat else list(objEngine.settings.objTelegram.dicPeople)
    if not strToken or not lstChats:
        raise AlertError("Set up the Telegram bot under Bots and commands first, and allow yourself there.")
    lstProblems, blnSilent = [], _silent(objEngine, objEvent)
    for strOne in lstChats:
        try:
            telegram.write(strToken, strOne, f"{objEvent.strTitle}\n{objEvent.strDetail}".strip(), blnSilent=blnSilent)
        except telegram.TelegramError as excError:
            lstProblems.append(str(excError))
    # Somebody who blocked the bot must not stop the alerts of the others.
    if len(lstProblems) == len(lstChats):
        raise AlertError(lstProblems[0])


def send_slack(objEngine: Engine, objEvent: Event) -> None:
    """Sends an alert to a Slack channel."""
    strUrl = objEngine.objSecrets.get("slack_webhook")
    if not strUrl.startswith("https://hooks.slack.com/"):
        raise AlertError("Paste the webhook address from Slack first.")
    # These three have a meaning in Slack. A player's name must not be able to call everybody.
    strTitle, strDetail = (
        strText.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        for strText in (objEvent.strTitle, objEvent.strDetail)
    )
    _post(strUrl, json.dumps({"text": f"*{strTitle}*\n{strDetail}"}).encode(), {"Content-Type": "application/json"})


def _known(strUrl: str, objEvent: Event, blnSilent: bool) -> dict[str, object] | None:
    """The alert the way a known service wants it, told by its address. Nothing for every other place."""
    objParts = urllib.parse.urlsplit(strUrl)
    strDetail, blnBad = objEvent.strDetail or objEvent.strTitle, objEvent.strLevel in (Level.ERROR, Level.WARNING)
    if objParts.hostname in ("qyapi.weixin.qq.com", "oapi.dingtalk.com"):
        # WeCom takes 2048 bytes, and a sign can have three.
        return {"msgtype": "text", "text": {"content": f"{objEvent.strTitle}\n{objEvent.strDetail}".strip()[:650]}}
    if objParts.hostname == "api.day.app":
        strHow = "passive" if blnSilent else "timeSensitive" if blnBad else "active"
        return {"title": objEvent.strTitle, "body": strDetail, "level": strHow}
    if objParts.path.endswith("/message") and "token" in urllib.parse.parse_qs(objParts.query):
        return {"title": objEvent.strTitle, "message": strDetail, "priority": 1 if blnSilent else 8 if blnBad else 4}
    return None


def send_webhook(objEngine: Engine, objEvent: Event) -> None:
    """Sends an alert to another service it recognizes, such as Gotify, or as JSON to the user's own web address.

    A program reads the JSON, so its words stay English.
    """
    strUrl, strKey = objEngine.objSecrets.get("webhook_url").strip(), objEngine.objSecrets.get("webhook_key").strip()
    dicHeaders = {"Content-Type": "application/json"}
    dicBody = _known(strUrl, _told(objEngine, objEvent), _silent(objEngine, objEvent)) or {
        "server": objEngine.server_name,
        "kind": objEvent.strKind,
        "title": objEvent.strTitle,
        "detail": objEvent.strDetail,
        "level": objEvent.strLevel,
        "at": objEvent.dblAt,
        "by": objEvent.strBy,
    }
    bytBody = json.dumps(dicBody).encode()
    if strKey:
        if not signed.fits(strKey):
            raise AlertError("The signing key needs at least 16 letters or numbers, without spaces.")
        dicHeaders[signed.HEADER] = signed.sign(strKey, bytBody)
    strSaid = _post(strUrl, bytBody, dicHeaders)
    # WeCom and DingTalk always answer that all is well, and write the problem into the text.
    with contextlib.suppress(ValueError, AttributeError):
        dicSaid = json.loads(strSaid)
        if dicSaid.get("errcode"):
            raise AlertError(f"The service refused the message: {str(dicSaid.get('errmsg', ''))[:200]}")


Sender = Callable[[Engine, Event], None]
SENDERS: dict[str, tuple[str, Sender]] = {
    "discord": ("Discord", send_discord),
    "email": ("Email", send_email),
    "ntfy": ("ntfy", send_ntfy),
    "pushover": ("Pushover", send_pushover),
    "telegram": ("Telegram", send_telegram),
    "slack": ("Slack", send_slack),
    "webhook": ("Web address", send_webhook),
}


def _send(objEngine: Engine, strName: str, objEvent: Event) -> None:
    """Sends an event to one place."""
    SENDERS[strName][1](objEngine, objEvent if strName == "webhook" else _told(objEngine, objEvent))


def send_test(objEngine: Engine, strName: str) -> None:
    """Sends a test alert at once, so that a mistake shows straight away."""
    _send(objEngine, strName, Event("test", "Test alert", "Alerts from your Palworld server will look like this."))


class Alerts(BaseRuntime):
    """Sends the chosen events to the chosen places."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts with an empty queue and no thread."""
        super().__init__(objEngine)
        self._objQueue: queue.Queue[Event] = queue.Queue(maxsize=100)
        self._lckGuard = threading.Lock()
        self._thrWorker: threading.Thread | None = None
        self._objStopping = threading.Event()
        self._fncUnsubscribe: Callable[[], None] | None = None
        self.dicLastError: dict[str, str] = {}

    def start(self) -> None:
        """Starts listening for events."""
        self._fncUnsubscribe = self.objEngine.objBus.subscribe(self._heard)

    def stop(self) -> None:
        """Stops listening and ends the waiting for another try."""
        if self._fncUnsubscribe:
            self._fncUnsubscribe()
        self._objStopping.set()

    def pass_on(self, objEvent: Event) -> None:
        """Sends an event of another server the same way. It does not become an event of this one."""
        self._heard(objEvent)

    def _heard(self, varMessage: object) -> None:
        """Puts a chosen event in the queue. The thread only starts at the first one."""
        if not isinstance(varMessage, Event) or varMessage.strKind not in self.objEngine.settings.objNotifications.lstKinds:
            return
        try:
            self._objQueue.put_nowait(varMessage)
        except queue.Full:
            logApp.warning("Too many alerts are waiting, so one was dropped")
            return
        with self._lckGuard:
            if self._thrWorker is None:
                self._thrWorker = self.objEngine.background(self._work, "alerts")

    def _work(self) -> None:
        """Runs while there is something to send, then ends."""
        while not self._objStopping.is_set():
            try:
                objEvent = self._objQueue.get(timeout=IDLE)
            except queue.Empty:
                with self._lckGuard:
                    if self._objQueue.empty():
                        self._thrWorker = None
                        return
                continue
            for strName, (strLabel, _) in SENDERS.items():
                if strName == "discord" and not account.works(self.objEngine, "discord.alerts"):
                    continue
                if self.objEngine.settings.objNotifications.is_on(strName):
                    self._deliver(strName, strLabel, objEvent)

    def _deliver(self, strName: str, strLabel: str, objEvent: Event) -> None:
        """Sends to one place and tries twice more if that fails."""
        for intPause in (3, 15, 0):
            try:
                _send(self.objEngine, strName, objEvent)
                self.dicLastError.pop(strName, None)
                return
            except AlertError as excError:
                self.dicLastError[strName] = f"{strLabel}: {excError}"
                logApp.warning("%s alert failed: %s", strLabel, excError)
            if intPause and self._objStopping.wait(intPause):
                return


def create(objEngine: Engine) -> Alerts:
    """Makes this feature for the engine."""
    return Alerts(objEngine)
