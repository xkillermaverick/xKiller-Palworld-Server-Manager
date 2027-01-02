"""Asks a language model: Joyeuse on xkillerclan.com, a program on a computer at home, or a service with the host's key.

All services but Claude speak the language that OpenAI began, and so do Ollama, LM Studio, llama.cpp and Jan. Another one
is one more line in ``MINDS``. A key goes only to the service it belongs to, and never into a log or a message.
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from . import account, remote
from .download import DownloadError, fetch_json
from .ways.panels import WayError, tidy_url

if TYPE_CHECKING:
    from .engine import Engine

WEBSITE, HOME = "website", "home"
# Where Ollama listens when nobody changed it. LM Studio has port 1234.
USUAL = "http://127.0.0.1:11434/v1"
_PATIENCE = 90.0
_LIMIT = 2_000_000
# Models that think first use up words while they do. That is why they get more room than an answer in a chat needs.
_ROOM = 2000


class ThinkError(Exception):
    """Nobody thought about it. The words say why."""


@dataclass(frozen=True, slots=True)
class Mind:
    """A service that answers for a key of the host."""

    strId: str
    strName: str
    strUrl: str
    # Where somebody gets the key.
    strPage: str

    @property
    def secret(self) -> str:
        """The name of the saved key."""
        return f"ai_{self.strId}"


MINDS = (
    Mind("claude", "Claude", "https://api.anthropic.com/v1", "https://platform.claude.com/"),
    Mind("chatgpt", "ChatGPT", "https://api.openai.com/v1", "https://platform.openai.com/"),
    Mind(
        "gemini",
        "Gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "https://aistudio.google.com/",
    ),
    Mind("grok", "Grok", "https://api.x.ai/v1", "https://console.x.ai/"),
    Mind("mistral", "Mistral", "https://api.mistral.ai/v1", "https://console.mistral.ai/"),
    Mind("deepseek", "DeepSeek", "https://api.deepseek.com", "https://platform.deepseek.com/"),
    Mind("groq", "Groq", "https://api.groq.com/openai/v1", "https://console.groq.com/"),
    Mind("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", "https://openrouter.ai/"),
)
BY_ID = {objMind.strId: objMind for objMind in MINDS}


class _Stay(urllib.request.HTTPRedirectHandler):
    """A program at home has no reason to send anybody elsewhere."""

    def redirect_request(self, *_tupAll: Any) -> None:
        """Nothing is followed."""
        return


# Nothing for a computer at home goes through a proxy.
_objOpener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Stay())


def models(objEngine: Engine) -> list[str]:
    """What the chosen service or the program at home has."""
    varAll = _call(objEngine, "/models")
    lstAll = varAll.get("data") if isinstance(varAll, dict) else None
    lstNames = [str(dicOne.get("id") or "") for dicOne in lstAll or [] if isinstance(dicOne, dict)]
    return sorted({strName.removeprefix("models/") for strName in lstNames if strName}, key=str.casefold)


def think(
    objEngine: Engine,
    strOrder: str,
    lstFacts: list[str],
    lstBefore: list[tuple[str, str]],
    strAsked: str,
    *,
    blnAlways: bool = False,
) -> str:
    """The answer to a question. ``strOrder`` says who answers and how, ``lstBefore`` what was asked and answered lately.

    ``blnAlways`` tells the website that nobody asked Joyeuse. For the others that stands in the order.
    """
    if objEngine.settings.objAssistant.strMind == WEBSITE:
        return _joyeuse(objEngine, lstFacts, lstBefore, strAsked, blnAlways)
    objOptions = objEngine.settings.objAssistant
    strModel = objOptions.strModel or next(iter(models(objEngine)), "")
    if not strModel:
        raise ThinkError("There is no model yet.")
    strSystem = f"{strOrder}\n\nWhat you know:\n" + "\n".join(lstFacts)
    lstTurns = [
        {"role": strRole, "content": strText}
        for strWas, strSaid in lstBefore
        for strRole, strText in (("user", strWas), ("assistant", strSaid))
    ]
    lstTurns.append({"role": "user", "content": strAsked})
    if objOptions.strMind == "claude":
        varSaid = _call(
            objEngine,
            "/messages",
            {"model": strModel, "max_tokens": _ROOM, "system": strSystem, "messages": lstTurns},
        )
        lstParts = varSaid.get("content") if isinstance(varSaid, dict) else None
        strSaid = "".join(
            str(dicOne.get("text") or "")
            for dicOne in lstParts or []
            if isinstance(dicOne, dict) and dicOne.get("type") == "text"
        )
    else:
        strRoom = "max_completion_tokens" if objOptions.strMind == "chatgpt" else "max_tokens"
        dicBody = {"model": strModel, strRoom: _ROOM, "messages": [{"role": "system", "content": strSystem}, *lstTurns]}
        varSaid = _call(objEngine, "/chat/completions", dicBody)
        try:
            strSaid = str(varSaid["choices"][0]["message"]["content"] or "")
        except (KeyError, IndexError, TypeError):
            strSaid = ""
    # Some think aloud first.
    strSaid = re.sub(r"<think(?:ing)?>.*?(?:</think(?:ing)?>|$)", "", strSaid, flags=re.DOTALL | re.IGNORECASE).strip()
    if not strSaid:
        raise ThinkError("There was no answer.")
    return strSaid


def _call(objEngine: Engine, strPath: str, dicBody: dict[str, Any] | None = None) -> Any:
    """Asks the chosen one, and turns every failure into plain words."""
    objOptions = objEngine.settings.objAssistant
    if objOptions.strMind == HOME:
        return _at_home(objOptions.strAddress or USUAL, strPath, dicBody)
    if (objMind := BY_ID.get(objOptions.strMind)) is None:
        raise ThinkError("Choose who answers first.")
    if not (strKey := objEngine.objSecrets.get(objMind.secret) or ""):
        raise ThinkError(f"Add your key for {objMind.strName} first.")
    dicHeaders = {"Authorization": f"Bearer {strKey}"}
    if objMind.strId == "claude":
        dicHeaders = {"x-api-key": strKey, "anthropic-version": "2023-06-01"}
    try:
        return fetch_json(objMind.strUrl + strPath, dicHeaders=dicHeaders, varBody=dicBody, dblTimeout=_PATIENCE)
    except DownloadError as excError:
        objCause = excError.__cause__
        if isinstance(objCause, urllib.error.HTTPError) and objCause.code in (401, 403):
            raise ThinkError(f"{objMind.strName} does not accept your key.") from None
        raise ThinkError(str(excError)) from None


def _at_home(strAddress: str, strPath: str, dicBody: dict[str, Any] | None) -> Any:
    """Asks a program on this computer or in the same network."""
    try:
        strUrl = tidy_url(strAddress)
    except WayError:
        raise ThinkError("This address is not in your own network, so it has to start with https://.") from None
    strUrl = strUrl if re.search(r"/v\d+$", strUrl) else f"{strUrl}/v1"
    bytBody = json.dumps(dicBody, ensure_ascii=False).encode() if dicBody is not None else None
    objAsk = urllib.request.Request(strUrl + strPath, bytBody, {"Content-Type": "application/json"})
    try:
        with _objOpener.open(objAsk, timeout=_PATIENCE) as objAnswer:
            return json.loads(objAnswer.read(_LIMIT))
    except urllib.error.HTTPError as excError:
        excError.close()
        raise ThinkError(f"The AI program answered with error {excError.code}.") from None
    except (OSError, ValueError):
        raise ThinkError("The AI program does not answer. Is it running?") from None


def _joyeuse(
    objEngine: Engine, lstFacts: list[str], lstBefore: list[tuple[str, str]], strAsked: str, blnAlways: bool
) -> str:
    """Asks the website, where whoever is signed in chose who thinks for Joyeuse. It takes a moment, so it is asked again."""
    strToken = account.token(objEngine, account.SIGN_IN) if account.signed_in(objEngine) else ""
    if not strToken:
        raise ThinkError("Sign in with your xKiller account first.")
    try:
        intThought = remote.think(strToken, strAsked, lstFacts, lstBefore, blnAlways)
        dblEnd = time.monotonic() + _PATIENCE
        while time.monotonic() < dblEnd:
            if (strSaid := remote.thought(strToken, intThought)) is not None:
                return strSaid
            time.sleep(2)
    except remote.RemoteError as excError:
        raise ThinkError(str(excError)) from None
    raise ThinkError("There was no answer.")
