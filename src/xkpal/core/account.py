"""Whether this app is activated: by signing in, by a pair code, or by a product key.

Today it limits nothing: everything on this computer works without any of them. The website has a switch for each
optional part, with which its owner can keep all, some or none of them for activated apps, and every switch starts as
on. Nothing here is a lock, and nothing is hidden: the code is open.
"""

from __future__ import annotations

import logging
import math
import platform
import time
import uuid
from typing import TYPE_CHECKING

from . import remote, vault
from .events import Kind, Level
from .features import FEATURES
from .layout import MAC, SYSTEM, WINDOWS
from .remote import PairCode, Pass, RemoteError, Standing
from .settings import StandingSettings

if TYPE_CHECKING:
    from .engine import Engine

logApp = logging.getLogger(__name__)

DAY = 86400
SIGN_IN, KEY = "sign-in", "key"

# What the website may switch off until the app is activated. A name never changes once it was in a release.
FREE = {
    "discord.status": "Server status in Discord",
    "discord.commands": "Commands in Discord",
    "discord.alerts": "Alerts in Discord",
    **{objFeature.strSwitch: objFeature.strTitle for objFeature in FEATURES if objFeature.strId != "app_updates"},
}
SIGNED_OUT = "You were signed out on the website."
NOT_FREE = "This needs an activated app. Sign in or enter a product key under Remote control."


def machine(objEngine: Engine) -> str:
    """A random name for this computer, made once."""
    objOptions = objEngine.settings.objRemote
    if not objOptions.strMachine:
        objOptions.strMachine = str(uuid.uuid4())
        objEngine.objStore.save()
    return objOptions.strMachine


def _computer() -> str:
    """This computer's own name, so that its owner recognizes it on the website."""
    return (platform.node() or f"{SYSTEM} PC")[:60]


# Tokens


def _place(objEngine: Engine, strKind: str) -> str:
    """The name of a token in the password store. The two kinds are kept apart."""
    return machine(objEngine) if strKind == SIGN_IN else f"{machine(objEngine)} {strKind}"


def _has_store(objEngine: Engine) -> bool:
    """Windows and Mac always have a password store. A small Linux system may have none, and a service cannot open one."""
    return not objEngine.objSecrets.for_service and (WINDOWS or MAC or vault.usable())


def token(objEngine: Engine, strKind: str) -> str:
    """Reads a token, or gives nothing when there is none."""
    if objEngine.objSecrets.has(f"website {strKind}"):
        return objEngine.objSecrets.get(f"website {strKind}")
    return vault.get(_place(objEngine, strKind))


def _keep(objEngine: Engine, strKind: str, strToken: str) -> None:
    """Keeps a token in the password store, or else in a file that only this user can read."""
    if _has_store(objEngine):
        vault.put(_place(objEngine, strKind), strToken)
        objEngine.objSecrets.set(f"website {strKind}", "")
    else:
        objEngine.objSecrets.set(f"website {strKind}", strToken)


def _drop(objEngine: Engine, strKind: str) -> None:
    """Deletes a token from this computer."""
    if objEngine.objSecrets.has(f"website {strKind}"):
        objEngine.objSecrets.set(f"website {strKind}", "")
    else:
        vault.forget(_place(objEngine, strKind))


def keep_for_service(objEngine: Engine, blnWanted: bool) -> None:
    """Moves the tokens and every password to where a service can read them, or back to the usual place."""
    dicTokens = {strKind: token(objEngine, strKind) for strKind in (SIGN_IN, KEY)}
    for strKind, strToken in dicTokens.items():
        if strToken:
            _drop(objEngine, strKind)
    objEngine.objSecrets.keep_for_service(blnWanted)
    for strKind, strToken in dicTokens.items():
        if strToken:
            _keep(objEngine, strKind, strToken)


def kept_in_file(objEngine: Engine) -> bool:
    """Says if a token had to go in a file, because this computer has no password store."""
    return any(objEngine.objSecrets.has(f"website {strKind}") for strKind in (SIGN_IN, KEY))


# Coming and going


def ask_code(objEngine: Engine) -> PairCode:
    """Asks the website for a pair code for this computer."""
    return remote.ask_code(machine(objEngine), _computer())


def _note(objSaid: StandingSettings, objStanding: Standing) -> None:
    """Remembers what the website said, and when."""
    objSaid.strAccount = objStanding.strAccount
    objSaid.blnActive = objStanding.blnActive
    objSaid.intOfflineDays = objStanding.intOfflineDays
    objSaid.strWarning = objStanding.strWarning
    objSaid.dblAnswered = time.time()
    objSaid.strRefused = ""


def sign_in(objEngine: Engine, objPass: Pass) -> Standing:
    """Somebody said yes on the website. Asks once more what this account may do, and gives the newest answer."""
    objOptions = objEngine.settings.objRemote
    _keep(objEngine, SIGN_IN, objPass.strToken)
    objStanding = objPass.objStanding
    try:
        objStanding = remote.look_account(objPass.strToken)
    except RemoteError as excError:
        logApp.info("The website did not say more about the account: %s", excError)
    _note(objOptions.objAccount, objStanding)
    if objOptions.strAllowed != objStanding.strAccount:
        objOptions.strAllowed = ""
    objOptions.blnWebsiteCan, objOptions.strEnded = objStanding.blnRemote, ""
    objEngine.save_settings()
    return objStanding


def use_key(objEngine: Engine, strKey: str) -> None:
    """Activates this app with a product key. Only the token is kept."""
    objPass = remote.activate(strKey, machine(objEngine), _computer())
    _keep(objEngine, KEY, objPass.strToken)
    _note(objEngine.settings.objRemote.objKey, objPass.objStanding)
    objEngine.settings.objRemote.strEnded = ""
    objEngine.save_settings()


def leave(objEngine: Engine, strKind: str) -> bool:
    """Signs out, or takes the product key off this computer. False when the website could not be told."""
    strToken = token(objEngine, strKind)
    forget(objEngine, strKind)
    try:
        if strToken:
            remote.leave(strToken)
    except RemoteError as excError:
        logApp.info("The website was not told: %s", excError)
        return False
    return True


def allow(objEngine: Engine, *, blnAllowed: bool) -> None:
    """Keeps the answer to the question if the person who is signed in may control this app from the website."""
    objOptions = objEngine.settings.objRemote
    objOptions.strAllowed = objOptions.objAccount.strAccount if blnAllowed else ""
    objEngine.settings.dicFeatures["remote"] = blnAllowed
    objEngine.save_settings()


def forget(objEngine: Engine, strKind: str, strEnded: str = "") -> None:
    """Deletes a token and what belongs to it. The words say why, when it was not the person here."""
    objOptions = objEngine.settings.objRemote
    _drop(objEngine, strKind)
    if strKind == SIGN_IN:
        objOptions.objAccount = StandingSettings()
        objOptions.strAllowed, objOptions.blnWebsiteCan = "", False
        objEngine.settings.dicFeatures["remote"] = False
    else:
        objOptions.objKey = StandingSettings()
    objOptions.strEnded = strEnded
    objEngine.save_settings()
    if strEnded:
        strTitle = "Signed out" if strKind == SIGN_IN else "Product key taken back"
        objEngine.announce_event(Kind.NOTE, strTitle, strEnded, Level.WARNING)


# What the website said last


def signed_in(objEngine: Engine) -> bool:
    """Says if somebody is signed in on this computer."""
    return bool(objEngine.settings.objRemote.objAccount.strAccount)


def has_key(objEngine: Engine) -> bool:
    """Says if this computer has a product key."""
    return objEngine.settings.objRemote.objKey.dblAnswered > 0


def _needs_website(objSaid: StandingSettings) -> bool:
    """Says if this one has a limit, or waits for its first yes. One that counts for good never needs the website."""
    return bool(objSaid.dblAnswered) and (objSaid.intOfflineDays > 0 or not objSaid.blnActive)


def needs_website(objEngine: Engine) -> bool:
    """Says if the website has to be asked once a day about the sign-in or the key."""
    objOptions = objEngine.settings.objRemote
    return _needs_website(objOptions.objAccount) or _needs_website(objOptions.objKey)


def look(objEngine: Engine, *, blnAll: bool) -> bool:
    """Asks the website about the sign-in and the key. False when it did not answer, so it is asked again soon.

    One that counts for good is only asked about together with a look for app updates, which is ``blnAll``.
    """
    blnAnswered = True
    objOptions = objEngine.settings.objRemote
    for strKind, objSaid, fncAsk, intEnd in (
        (SIGN_IN, objOptions.objAccount, remote.look_account, 401),
        (KEY, objOptions.objKey, remote.look_key, 410),
    ):
        # A store that is locked for the moment gives nothing. That is not the same as being signed out.
        if not objSaid.dblAnswered or not (blnAll or _needs_website(objSaid)):
            continue
        if not (strToken := token(objEngine, strKind)):
            continue
        try:
            objStanding = fncAsk(strToken)
        except RemoteError as excError:
            if excError.intStatus == intEnd:
                strOurs = SIGNED_OUT if strKind == SIGN_IN else str(excError)
                forget(objEngine, strKind, excError.strWebsite or strOurs)
            elif excError.intStatus == 403 and strKind == SIGN_IN:
                objSaid.strRefused = excError.strWebsite or "This account may not control anything right now."
                objOptions.blnWebsiteCan = False
                objEngine.save_settings()
            else:
                blnAnswered = False
            continue
        _note(objSaid, objStanding)
        if strKind == SIGN_IN:
            objOptions.blnWebsiteCan = objStanding.blnRemote
        objEngine.save_settings()
    return blnAnswered


# Whether it counts


def _days(objSaid: StandingSettings, dblNow: float) -> float:
    """How many days ago the website answered. A clock that was turned back counts as far too long."""
    dblDays = (dblNow - objSaid.dblAnswered) / DAY
    return math.inf if dblDays < -1 else max(0.0, dblDays)


def counts(objSaid: StandingSettings, dblNow: float | None = None) -> bool:
    """Says if a sign-in or a key activates the app now.

    Without a limit it counts for good, also offline for years. Only a clear answer from the website ends it.
    """
    if not objSaid.dblAnswered or not objSaid.blnActive:
        return False
    return not objSaid.intOfflineDays or _days(objSaid, dblNow or time.time()) <= objSaid.intOfflineDays


def activated(objEngine: Engine) -> bool:
    """One of the ways is enough."""
    objOptions = objEngine.settings.objRemote
    return counts(objOptions.objAccount) or counts(objOptions.objKey)


def works(objEngine: Engine, strName: str) -> bool:
    """Says if one of the things in the website's switches can be used now. What the website never named is on."""
    return objEngine.settings.objRemote.dicFree.get(strName, True) or activated(objEngine)


def describe(objSaid: StandingSettings) -> tuple[str, str]:
    """If this sign-in or key activates the app, in words, and how those words are colored."""
    if objSaid.strRefused:
        return objSaid.strRefused, "warn"
    if not objSaid.blnActive:
        return "This account is not activated yet. Ask the owner, or type a product key.", "warn"
    if not objSaid.intOfflineDays:
        return "Activated for good, also without the internet.", "good"
    intDays = objSaid.intOfflineDays
    if not counts(objSaid):
        return f"Not active, because the website was not reached for {intDays} days.", "warn"
    intAgo = int(_days(objSaid, time.time()))
    strLast = "today" if not intAgo else "yesterday" if intAgo == 1 else f"{intAgo} days ago"
    return f"Activated. It needs the website once every {intDays} days, and last reached it {strLast}.", "good"


def _connect_soon(objSaid: StandingSettings, dblNow: float, *, blnOffline: bool) -> str:
    """Says in time that the website has to be reached again, for a sign-in or a key with a limit."""
    strHow = "Turn offline mode off for a moment" if blnOffline else "Connect to the internet"
    if not objSaid.dblAnswered or not objSaid.blnActive or not objSaid.intOfflineDays:
        return ""
    dblLeft = objSaid.intOfflineDays - _days(objSaid, dblNow)
    if dblLeft < 0:
        return f"This app is not activated until it reaches the website again. {strHow}."
    if dblLeft > min(7, objSaid.intOfflineDays / 2):
        return ""
    intLeft = max(1, math.ceil(dblLeft))
    return f"{strHow} within {intLeft} {'day' if intLeft == 1 else 'days'} to keep this app activated."


def notices(objEngine: Engine, dblNow: float | None = None) -> list[str]:
    """What has to be read at the top of the window: words from the website's owner, and a limit that comes near."""
    objOptions, dblNow = objEngine.settings.objRemote, dblNow or time.time()
    lstSaid = [objOptions.objAccount.strWarning, objOptions.objKey.strWarning]
    # A limit of one of them does not matter while the other still counts for good.
    if not any(objSaid.blnActive and not objSaid.intOfflineDays for objSaid in (objOptions.objAccount, objOptions.objKey)):
        lstSaid += [
            _connect_soon(objSaid, dblNow, blnOffline=objOptions.blnOffline)
            for objSaid in (objOptions.objAccount, objOptions.objKey)
        ]
    return list(dict.fromkeys(strWords for strWords in lstSaid if strWords))
