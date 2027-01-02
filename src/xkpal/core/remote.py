"""Talks to the xKiller website: signing in, pair codes, product keys, reports and orders.

The app always calls out; nothing calls in. Whatever the website writes is only ever shown as text.
"""

from __future__ import annotations

import base64
import json
import re
import secrets
import time
import unicodedata
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .. import __version__, services
from . import chatguard, doubt, proof
from .download import USER_AGENT, closed
from .proof import Signed
from .settings import BadgeSettings

MAX_ANSWER = 256 * 1024
MOST_BADGES = 60
# Windows Credential Manager holds at most 1280 characters.
TOKEN = range(16, 1281)

_REASONS = {
    404: "That product key is not right.",
    409: "This product key is in use on another computer. Remove it there first.",
    410: "This product key was taken back.",
    429: "Too many tries. Wait a while and try again.",
}
_PAIR_REASONS = {
    403: "The sign-in was refused on the website.",
    410: "It took too long, or the answer was no. Try again with a new code.",
    429: "Too many tries. Wait a while and try again.",
}
# What the website's owner says about somebody who is no business: not looked at yet, right, or not right.
NONE, OPEN, BUSINESS, BLOCKED = "none", "open", "business", "blocked"
_CODE = re.compile(r"[A-Z0-9]{4}-[A-Z0-9]{4}")


class RemoteError(RuntimeError):
    """The website could not be reached or refused, in words the user can read."""

    def __init__(self, strMessage: str, intStatus: int = 0, strWebsite: str = "") -> None:
        """Keeps the website's answer code, which decides what happens next, and its own words if it sent any."""
        super().__init__(strMessage)
        self.intStatus = intStatus
        self.strWebsite = strWebsite


@dataclass(frozen=True, slots=True)
class Standing:
    """What the website says about an account or a product key."""

    strAccount: str = ""
    blnActive: bool = False
    # How many days the app may go on without reaching the website. 0 means for ever.
    intOfflineDays: int = 0
    strWarning: str = ""
    # The website is able to control this app.
    blnRemote: bool = False
    # A commercial license, and the moment it ends. 0 means never.
    blnCommercial: bool = False
    dblUntil: float = 0.0
    # Who it is there.
    strRank: str = ""
    intLevel: int = 0
    dblSince: float = 0.0
    intFace: int = 0
    tupBadges: tuple[BadgeSettings, ...] = ()
    # The words of the website and their signature. Empty when they hold a token, which is only kept in a safe place.
    tupProof: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Pass:
    """A token, and what the website said when it handed it out."""

    strToken: str = field(repr=False)
    objStanding: Standing


@dataclass(frozen=True, slots=True)
class Order:
    """One thing the website asks this app to do."""

    intId: int
    strServer: str
    strOrder: str
    strText: str


@dataclass(frozen=True, slots=True)
class PairCode:
    """A sign-in that waits for its person on the website."""

    # Only this app and the website know the ticket. The code is for people.
    strTicket: str = field(repr=False)
    strCode: str
    dblEvery: float
    dblUntil: float

    def page(self, intPort: int = 0) -> str:
        """Where the person says yes. It is built here, so the website cannot send anyone to another address.

        With a port, the browser comes back to this app afterwards.
        """
        return f"{services.PAIR_PAGE}{self.strCode}" + (f"/{intPort}" if intPort else "")


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """Following one could send the token to another address."""

    def redirect_request(self, *_tupArguments: Any) -> None:
        """Never follows the website to another address."""
        return None


_objOpener = urllib.request.build_opener(_NoRedirects)


def plain(varWords: Any, intLongest: int = 300) -> str:
    """Words from the website on one line, without signs that nobody can see or that turn text around."""
    if not isinstance(varWords, str):
        return ""
    strSpaced = "".join(
        " " if strSign.isspace() else strSign
        for strSign in varWords[: intLongest * 4]
        if strSign.isspace() or not unicodedata.category(strSign).startswith("C")
    )
    return " ".join(strSpaced.split())[:intLongest]


def _read(bytRaw: bytes) -> dict[str, Any] | None:
    """The answer as names and values, or nothing when it is something else or too large."""
    try:
        varAnswer = json.loads(bytRaw) if len(bytRaw) <= MAX_ANSWER else None
    except ValueError:
        return None
    return varAnswer if isinstance(varAnswer, dict) else None


def _post(strUrl: str, dicBody: dict[str, Any], dicReasons: dict[int, str] | None = None) -> Signed:
    """Sends one message to the website and reads its answer, up to a size limit.

    Only an answer that the website signed for this very question counts.
    """
    if not strUrl.startswith("https://"):
        raise RemoteError("The website is only used over a secure address.")
    if strWhy := closed(strUrl):
        raise RemoteError(strWhy)
    strOnce = secrets.token_hex(16)
    bytData = json.dumps({**dicBody, "once": strOnce}, ensure_ascii=False).encode("utf-8")
    dicHeaders = {"User-Agent": USER_AGENT, "Content-Type": "application/json", "Accept": "application/json"}
    objRequest = urllib.request.Request(strUrl, bytData, dicHeaders, method="POST")
    try:
        with _objOpener.open(objRequest, timeout=20) as objResponse:
            dicAnswer = _read(objResponse.read(MAX_ANSWER + 1))
    except urllib.error.HTTPError as excError:
        with excError:
            try:
                # These words are not signed, so they are left out as soon as something is wrong with them.
                strWebsite = plain((_read(excError.read(MAX_ANSWER + 1)) or {}).get("error"))
                strWebsite = "" if doubt.words(strWebsite) else strWebsite
            except OSError:
                strWebsite = ""
        strOurs = (dicReasons or {}).get(excError.code, f"The website answered with error {excError.code}.")
        raise RemoteError(strWebsite or strOurs, excError.code, strWebsite) from None
    except (OSError, ValueError):
        raise RemoteError("The website is not answering.") from None
    if dicAnswer is None:
        raise RemoteError("The website sent an answer this app could not read.")
    try:
        return proof.read(strUrl, dicAnswer, strOnce)
    except proof.NotOurs as excError:
        raise RemoteError(str(excError)) from None


def _number(varValue: Any, dblLow: float, dblHigh: float, dblElse: float) -> float:
    """A number from the website, kept between two others."""
    if isinstance(varValue, bool) or not isinstance(varValue, (int, float)) or varValue != varValue:
        return dblElse
    return float(min(dblHigh, max(dblLow, varValue)))


def _token(dicAnswer: dict[str, Any], strName: str) -> str:
    """Reads a token or a ticket, and refuses anything that does not look like one."""
    varToken = dicAnswer.get(strName)
    blnRight = isinstance(varToken, str) and len(varToken) in TOKEN and varToken.isascii() and varToken.isprintable()
    if not blnRight or " " in varToken:
        raise RemoteError("The website sent an answer this app could not read.")
    return varToken


def _three(varWords: Any, intLongest: int) -> list[str]:
    """Words in English, Spanish and Japanese. None at all when something is wrong with one of them."""
    lstWords = [plain(varOne, intLongest) for varOne in varWords[:3]] if isinstance(varWords, list) else []
    blnGood = len(lstWords) == 3 and all(lstWords) and not any(doubt.words(strOne) for strOne in lstWords)
    return lstWords if blnGood else []


def _card(dicAnswer: dict[str, Any]) -> dict[str, Any]:
    """Who somebody is on the website: rank, picture and badges. An older website says nothing about it."""
    varCard = dicAnswer.get("card")
    if not isinstance(varCard, dict):
        return {}
    try:
        dblSince = datetime.fromisoformat(plain(varCard.get("since"), 40)).timestamp()
    except (ValueError, OverflowError, OSError):
        dblSince = 0.0
    lstBadges = []
    varBadges = varCard.get("badges")
    for varOne in varBadges[:MOST_BADGES] if isinstance(varBadges, list) else []:
        lstName = _three(varOne.get("name"), 40) if isinstance(varOne, dict) else []
        if lstName:
            lstHow = _three(varOne.get("how"), 120)
            lstBadges.append(BadgeSettings(plain(varOne.get("id"), 40), plain(varOne.get("sign"), 40), lstName, lstHow))
    strRank = plain(varCard.get("rank"), 20)
    return {
        "strRank": "" if doubt.words(strRank) else strRank,
        "intLevel": int(_number(varCard.get("level"), 0, 4, 0)),
        "dblSince": dblSince,
        "intFace": int(_number(varCard.get("face"), 0, 2**53, 0)),
        "tupBadges": tuple(lstBadges),
    }


def _standing(objSigned: Signed, *, blnAccount: bool) -> Standing:
    """Reads what the website says about an account or a key."""
    dicAnswer = objSigned.dicSaid
    strAccount = plain(dicAnswer.get("account"), 60)
    if blnAccount and not strAccount:
        raise RemoteError("The website sent an answer this app could not read.")
    return Standing(
        strAccount,
        # A key that was accepted is active. An account only is when the website says so.
        dicAnswer.get("active") is True if blnAccount else True,
        int(_number(dicAnswer.get("offline_days"), 0, 3650, 0)),
        plain(dicAnswer.get("warning"), 500),
        blnAccount and dicAnswer.get("remote") is True,
        # A product key is a commercial license unless the website says otherwise. An account only is when it says so.
        dicAnswer.get("commercial") is True if blnAccount else dicAnswer.get("commercial") is not False,
        _number(dicAnswer.get("until"), 0, 2**40, 0),
        tupProof=() if "token" in dicAnswer else (objSigned.strText, objSigned.strSignature),
        **(_card(dicAnswer) if blnAccount else {}),
    )


def proven(lstProof: list[str], *, blnAccount: bool) -> tuple[Standing, float]:
    """What the website said about an account or a key before, and when, read from its own signed words.

    Raises ``NotOurs`` when it never said that.
    """
    strUrl = services.ME if blnAccount else services.ACTIVATE_LOOK
    objSigned = proof.prove(strUrl, *(lstProof if len(lstProof) == 2 else ("", "")))
    return _standing(objSigned, blnAccount=blnAccount), objSigned.dblAt


# Signing in


def ask_code(strMachine: str, strComputer: str) -> PairCode:
    """Asks the website for a pair code for this computer."""
    dicBody = {"machine": strMachine, "computer": strComputer[:60], "version": __version__[:20]}
    dicAnswer = _post(services.PAIR, dicBody, _PAIR_REASONS).dicSaid
    strCode = str(dicAnswer.get("code") or "").upper()
    if not _CODE.fullmatch(strCode):
        raise RemoteError("The website sent an answer this app could not read.")
    dblUntil = time.monotonic() + _number(dicAnswer.get("seconds"), 60, 1800, 600)
    return PairCode(_token(dicAnswer, "ticket"), strCode, _number(dicAnswer.get("every"), 2, 30, 3), dblUntil)


def look_code(objCode: PairCode) -> Pass | None:
    """The account once its person said yes on the website, or None while that has not happened."""
    if time.monotonic() > objCode.dblUntil:
        raise RemoteError(_PAIR_REASONS[410], 410)
    objSigned = _post(services.PAIR_LOOK, {"ticket": objCode.strTicket}, _PAIR_REASONS)
    if objSigned.dicSaid.get("state") == "paired":
        return Pass(_token(objSigned.dicSaid, "token"), _standing(objSigned, blnAccount=True))
    return None


def look_account(strToken: str) -> Standing:
    """Who is signed in, and what that account may do now."""
    return _standing(_post(services.ME, {"token": strToken, "version": __version__}), blnAccount=True)


def look_face(strToken: str) -> bytes:
    """The picture of whoever is signed in, as it came. Nobody has opened it yet. Empty when there is none."""
    try:
        dicAnswer = _post(services.FACE, {"token": strToken}).dicSaid
        return base64.b64decode(str(dicAnswer.get("data") or ""), validate=True)
    except RemoteError as excError:
        if excError.intStatus == 404:
            return b""
        raise
    except ValueError:
        raise RemoteError("The website sent an answer this app could not read.") from None


# Product keys


def activate(strKey: str, strMachine: str, strComputer: str) -> Pass:
    """Trades a product key for a token. The key is sent as it was typed, and is not kept."""
    dicBody = {"key": strKey.strip()[:80], "machine": strMachine, "computer": strComputer[:60], "version": __version__[:20]}
    objSigned = _post(services.ACTIVATE, dicBody, _REASONS)
    return Pass(_token(objSigned.dicSaid, "token"), _standing(objSigned, blnAccount=False))


def look_key(strToken: str) -> Standing:
    """Asks if the product key still counts."""
    objSigned = _post(services.ACTIVATE_LOOK, {"token": strToken, "version": __version__}, _REASONS)
    if objSigned.dicSaid.get("ok") is not True:
        raise RemoteError("The website sent an answer this app could not read.")
    return _standing(objSigned, blnAccount=False)


# How the app is used


@dataclass(frozen=True, slots=True)
class Verdict:
    """What the website's owner decided about this install."""

    strSaid: str
    # The signs of a business that were a false alarm.
    tupCleared: tuple[str, ...] = ()
    # The block is for the address on the internet, which others can share.
    blnByAddress: bool = False
    # Proves with the next question that it comes from the same install.
    strTicket: str = ""
    # The block is there because the code of this copy was changed.
    blnForChanges: bool = False
    # Somebody asked to be unblocked, and the answer was no.
    blnRefused: bool = False


def check_use(strInstall: str, strTicket: str, strComputer: str, dicMore: dict[str, Any]) -> Verdict:
    """Asks if this install may go on. ``dicMore`` is what else there is to tell."""
    dicWho = {"install": strInstall, "ticket": strTicket, "computer": strComputer}
    dicWho = {strName: strValue for strName, strValue in dicWho.items() if strValue}
    dicAnswer = _post(services.USE, {**dicWho, "version": __version__, **dicMore}, _REASONS).dicSaid
    strSaid, varCleared = dicAnswer.get("verdict"), dicAnswer.get("cleared")
    if strSaid not in (NONE, OPEN, BUSINESS, BLOCKED):
        raise RemoteError("The website sent an answer this app could not read.")
    lstCleared = [plain(varOne, 20) for varOne in varCleared[:20]] if isinstance(varCleared, list) else []
    strGiven = _token(dicAnswer, "ticket") if dicAnswer.get("ticket") else ""
    return Verdict(
        strSaid,
        tuple(filter(None, lstCleared)),
        dicAnswer.get("by") == "address",
        strGiven,
        dicAnswer.get("why") == "changed",
        dicAnswer.get("refused") is True,
    )


# Remote control


def report(
    strToken: str, lstServers: list[dict[str, Any]], lstDone: list[dict[str, Any]], dicRanks: dict[str, Any] | None = None
) -> tuple[float, list[Order], float, dict[str, Any]]:
    """Returns how long to wait before the next report, what the website asks for, from when its settings are, and the
    ranks it has for the players in ``dicRanks``.
    """
    dicBody = {"token": strToken, "version": __version__, "servers": lstServers, "done": lstDone}
    dicAnswer = _post(services.REPORT, dicBody | ({"mmr": dicRanks} if dicRanks else {})).dicSaid
    varRanks = dicAnswer.get("mmr")
    lstOrders = []
    varAsked = dicAnswer.get("orders")
    for varRaw in varAsked[:50] if isinstance(varAsked, list) else []:
        if isinstance(varRaw, dict) and isinstance(varRaw.get("id"), int) and not isinstance(varRaw["id"], bool):
            itrWords = (str(varRaw.get(strName) or "") for strName in ("server", "do", "text"))
            lstOrders.append(Order(varRaw["id"], *itrWords))
    return (
        _number(dicAnswer.get("every"), 5, 300, 20),
        lstOrders,
        _number(dicAnswer.get("settings"), 0, 1e11, 0),
        (varRanks if isinstance(varRanks, dict) else {}),
    )


@dataclass(frozen=True, slots=True)
class Allowed:
    """How many questions of an account the website answers today. ``intMost`` -1: as many as they like."""

    intUsed: int
    intMost: int
    strRank: str


def _allowed(dicSaid: dict[str, Any]) -> Allowed | None:
    """Reads that out of an answer, when it is there."""
    if not isinstance(dicIs := dicSaid.get("allowed"), dict):
        return None
    intMost = -1 if dicIs.get("most") is None else int(_number(dicIs.get("most"), 0, 1e9, 0))
    return Allowed(int(_number(dicIs.get("used"), 0, 1e9, 0)), intMost, plain(dicIs.get("rank"), 30))


def allowance(strToken: str) -> Allowed | None:
    """Asks how many questions are left, without using one up."""
    return _allowed(_post(services.REPORT, {"token": strToken, "version": __version__, "allowance": True}).dicSaid)


def think(
    strToken: str,
    strAsked: str,
    lstFacts: list[str],
    lstBefore: list[tuple[str, str]],
    blnTalk: bool = False,
    strStyle: str = "",
    *,
    objMay: chatguard.May | None = None,
    fncAllowed: Callable[[Allowed], None] | None = None,
) -> int:
    """Gives Joyeuse a question from the chat of a game. Returns the number under which her answer comes."""
    lstPairs = [list(tupOne) for tupOne in lstBefore]
    dicAsk = {
        "text": strAsked,
        "facts": lstFacts,
        "before": lstPairs,
        "talk": blnTalk,
        "style": strStyle,
        "homework": objMay is not None and objMay.blnHomework,
        "build": objMay is not None and objMay.blnBuild,
    }
    dicSaid = _post(services.REPORT, {"token": strToken, "version": __version__, "think": dicAsk}).dicSaid
    if fncAllowed is not None and (objAllowed := _allowed(dicSaid)) is not None:
        fncAllowed(objAllowed)
    if strNo := plain(dicSaid.get("no")):
        raise RemoteError(strNo)
    intThought = int(_number(dicSaid.get("thought"), 0, 1e15, 0))
    if not intThought:
        raise RemoteError("The website cannot do that yet.")
    return intThought


def thought(strToken: str, intThought: int) -> str | None:
    """What Joyeuse says to it, or nothing while she still thinks."""
    dicSaid = _post(services.REPORT, {"token": strToken, "version": __version__, "thought": intThought}).dicSaid
    if strNo := plain(dicSaid.get("no")):
        raise RemoteError(strNo)
    return plain(dicSaid.get("said"), 1000) or None


def note(strToken: str, strAccount: str, strText: str, strServer: str) -> None:
    """Gives the website a note of a player for their own account there. It never says if they have one."""
    dicNote = {"to": strAccount, "text": strText, "server": strServer}
    dicSaid = _post(services.REPORT, {"token": strToken, "version": __version__, "note": dicNote}).dicSaid
    if strNo := plain(dicSaid.get("no")):
        raise RemoteError(strNo)
    if not dicSaid.get("noted"):
        raise RemoteError("The website cannot do that yet.")


def reaches(strToken: str, strAccount: str, strRank: str) -> bool:
    """Says if a player has at least this rank on the website. It is also no for whoever did not allow the question there."""
    dicAsk = {"who": strAccount, "rank": strRank}
    return _post(services.REPORT, {"token": strToken, "version": __version__, "reaches": dicAsk}).dicSaid.get("is") is True


def leave(strToken: str) -> None:
    """Signs out, or takes the product key off this computer."""
    _post(services.LEAVE, {"token": strToken})
