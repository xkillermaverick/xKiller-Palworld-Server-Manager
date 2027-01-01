"""Optional Telegram bot. It asks Telegram for new messages, so nothing on this computer has to be reachable."""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from typing import Any

from .. import access, actions
from ..access import Person
from ..download import USER_AGENT
from ..engine import Engine
from ..features import BaseRuntime
from ..tasks import Task

logApp = logging.getLogger(__name__)

HOST = "https://api.telegram.org"
# Telegram keeps the question open for this long and answers as soon as somebody writes.
HOLD = 50
LONGEST = 4000
WAIT_FOR_JOB = 1800.0


class TelegramError(RuntimeError):
    """Telegram did not do what was asked, in words the user can read."""

    def __init__(self, strWords: str, *, blnFinal: bool = False) -> None:
        """``blnFinal`` means that trying again cannot help."""
        super().__init__(strWords)
        self.blnFinal = blnFinal


def ask(strToken: str, strMethod: str, dicWith: dict[str, Any], *, dblWait: float = 15.0) -> Any:
    """Calls Telegram. The token is part of the address, so an address never gets into an error or a log."""
    if not strToken or any(not (strLetter.isalnum() or strLetter in ":_-") for strLetter in strToken):
        raise TelegramError("Telegram did not accept the bot token.", blnFinal=True)
    objRequest = urllib.request.Request(
        f"{HOST}/bot{strToken}/{strMethod}",
        data=json.dumps(dicWith).encode(),
        headers={"User-Agent": USER_AGENT, "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(objRequest, timeout=dblWait) as objResponse:
            return json.loads(objResponse.read(4 * 1024 * 1024)).get("result")
    except urllib.error.HTTPError as excError:
        excError.close()
        if excError.code in (401, 404):
            raise TelegramError("Telegram did not accept the bot token.", blnFinal=True) from None
        if excError.code == 409:
            raise TelegramError("This bot token is used by another program at the same time.") from None
        raise TelegramError(f"Telegram answered with error {excError.code}.") from None
    except (OSError, ValueError, AttributeError):
        raise TelegramError("Could not reach Telegram.") from None


def write(strToken: str, strChat: str, strText: str, *, blnSilent: bool = False) -> None:
    """Sends one message."""
    dicMessage = {"chat_id": strChat, "text": strText[:LONGEST], "disable_web_page_preview": True}
    ask(strToken, "sendMessage", dicMessage | ({"disable_notification": True} if blnSilent else {}))


class TelegramBot(BaseRuntime):
    """Lets people look at and control the server from Telegram."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without a connection."""
        super().__init__(objEngine)
        self.strProblem = ""
        self.strName = ""
        self.blnConnected = False
        # People who wrote to the bot and are not on the list, so the user can add them with one click.
        self.dicAsked: OrderedDict[str, str] = OrderedDict()
        self._objHalt = threading.Event()
        self._strToken = ""

    def start(self) -> None:
        """Connects, if there is a token."""
        self._strToken = self.objEngine.objSecrets.get("telegram_token")
        self.strProblem = "" if self._strToken else "Add the bot token to connect."
        if self._strToken:
            self._objHalt = threading.Event()
            objHalt, strToken = self._objHalt, self._strToken
            threading.Thread(target=self._run, args=(strToken, objHalt), name="telegram-bot", daemon=True).start()

    def reload(self) -> None:
        """Connects again only when the token changed."""
        if self.objEngine.objSecrets.get("telegram_token") != self._strToken:
            self.stop()
            self.start()

    def stop(self) -> None:
        """Stops asking. The question that is still open ends by itself and is not answered."""
        self._objHalt.set()
        self.blnConnected = False

    def _run(self, strToken: str, objHalt: threading.Event) -> None:
        """Asks for messages again and again, and waits longer after every failure."""
        dblWait, intNext, blnFirst = 5.0, -1, True
        while not objHalt.is_set():
            try:
                if blnFirst:
                    self.strName = str((ask(strToken, "getMe", {}) or {}).get("username", ""))
                    lstMenu = [
                        {"command": objAction.strId, "description": objAction.strHelp} for objAction in actions.ACTIONS
                    ]
                    ask(strToken, "setMyCommands", {"commands": lstMenu})
                    # What was written while the app was closed is over.
                    lstOld = ask(strToken, "getUpdates", {"offset": -1, "timeout": 0}) or []
                    intNext, blnFirst = (lstOld[-1]["update_id"] + 1 if lstOld else 0), False
                self.blnConnected, self.strProblem, dblWait = True, "", 5.0
                dicWith = {"offset": intNext, "timeout": HOLD, "allowed_updates": ["message"]}
                for dicOne in ask(strToken, "getUpdates", dicWith, dblWait=HOLD + 15) or []:
                    intNext = max(intNext, int(dicOne["update_id"]) + 1)
                    if objHalt.is_set():
                        return
                    self._heard(strToken, dicOne.get("message") or {})
            except TelegramError as excError:
                self.blnConnected = False
                if objHalt.is_set():
                    return
                self.strProblem = str(excError)
                if excError.blnFinal:
                    return
                objHalt.wait(dblWait)
                dblWait = min(300.0, dblWait * 2)
            except (KeyError, TypeError, ValueError):
                logApp.warning("Telegram sent something unexpected", exc_info=True)
                objHalt.wait(5)

    def person(self, strUser: str, strName: str) -> Person:
        """Who this is, and what they may do here."""
        objOptions = self.objEngine.settings.objTelegram
        setRights = access.rights(objOptions.dicPeople.get(strUser, ""), self.objEngine.settings.objAccess.lstRoles)
        return Person(f"{strName or strUser}, on Telegram", setRights)

    def _heard(self, strToken: str, dicMessage: dict[str, Any]) -> None:
        """One message. Only commands count, and only from the last minutes."""
        dicFrom, strText = dicMessage.get("from") or {}, str(dicMessage.get("text") or "").strip()
        if not strText.startswith("/") or time.time() - float(dicMessage.get("date") or 0) > 300:
            return
        strUser, strChat = str(dicFrom.get("id", "")), str((dicMessage.get("chat") or {}).get("id", ""))
        strName = " ".join(str(dicFrom.get(strKey) or "") for strKey in ("first_name", "last_name")).strip()[:60]
        # In a group people write /status@name_of_the_bot.
        strFirst, _, strRest = strText.removeprefix("/").partition(" ")
        strWord, _, strMeant = strFirst.partition("@")
        if strMeant and strMeant.lower() != self.strName.lower():
            return
        objPerson = self.person(strUser, strName)
        if not objPerson.setRights:
            if strUser not in self.dicAsked:
                self.dicAsked[strUser] = strName or strUser
                while len(self.dicAsked) > 10:
                    self.dicAsked.popitem(last=False)
                self._answer(strToken, strChat, f"The owner of this server has to allow you first. Your ID is {strUser}.")
            return
        if strWord.lower() in ("start", "help") and not (
            strWord.lower() == "start" and objPerson.may("power") and not strRest
        ):
            self._answer(strToken, strChat, actions.list_for(objPerson, "/"))
            return
        self.objEngine.background(lambda: self._do(strToken, strChat, objPerson, f"{strWord} {strRest}"), "telegram command")

    def _do(self, strToken: str, strChat: str, objPerson: Person, strLine: str) -> None:
        """Does what was asked for, and says how it went."""
        strId, dicWith = actions.split(strLine)
        objAction = actions.BY_ID.get(strId)
        if objAction is None:
            self._answer(strToken, strChat, "There is no such command. /help lists them.")
            return
        try:
            varResult = actions.perform(self.objEngine, objPerson, strId, dicWith)
        except actions.TROUBLE as excError:
            self._answer(strToken, strChat, str(excError))
            return
        logApp.info("%s used /%s", objPerson.strName, strId)
        self._answer(strToken, strChat, actions.answer(objAction, varResult))
        if isinstance(varResult, Task) and varResult.objFinished.wait(WAIT_FOR_JOB):
            strBegun = actions.answer(objAction, varResult).rstrip(".")
            self._answer(strToken, strChat, varResult.strProblem or f"{strBegun}: done.")

    def _answer(self, strToken: str, strChat: str, strText: str) -> None:
        """Writes back. A message that gets lost is not worth a second try."""
        try:
            write(strToken, strChat, self.objEngine.told(strText))
        except TelegramError as excError:
            logApp.info("Could not answer on Telegram: %s", excError)


def create(objEngine: Engine) -> TelegramBot:
    """Makes this feature for the engine."""
    return TelegramBot(objEngine)
