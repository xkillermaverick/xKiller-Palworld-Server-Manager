"""Whether this app is activated: by signing in, by a pair code, or by a product key.

Two things follow from it. A product key is a commercial license, which the parts for renting out servers need: that is
decided in ``commercial.py``. And the website's owner can keep any other part for activated apps, which is in ``free.py``.
"""

from __future__ import annotations

import logging
import math
import platform
import time
import uuid
from pathlib import Path
from typing import TYPE_CHECKING

from . import doubt, free, productkey, proof, remote, text, vault, webpicture
from .download import DownloadError
from .events import Kind, Level
from .files import write_atomic
from .layout import MAC, SYSTEM, WINDOWS
from .remote import PairCode, Pass, RemoteError, Standing
from .settings import StandingSettings

if TYPE_CHECKING:
    from .engine import Engine
    from .productkey import ProductKey

logApp = logging.getLogger(__name__)

DAY = 86400
SIGN_IN, KEY = "sign-in", "key"

SIGNED_OUT = "You were signed out on the website."
DISABLED = "This feature is disabled."
MOVED = "This feature is part of the commercial license now."
NOT_FREE = "Commercial license required."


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
    objSaid.strWarning = "" if doubt.words(objStanding.strWarning) else objStanding.strWarning
    objSaid.blnCommercial, objSaid.dblUntil = objStanding.blnCommercial, objStanding.dblUntil
    objSaid.dblAnswered = time.time()
    objSaid.strRefused = ""
    objSaid.lstProof = list(objStanding.tupProof)
    objSaid.strRank, objSaid.intLevel, objSaid.dblSince = objStanding.strRank, objStanding.intLevel, objStanding.dblSince
    objSaid.intFace, objSaid.lstBadges = objStanding.intFace, list(objStanding.tupBadges)


def face(objEngine: Engine) -> Path | None:
    """The picture of whoever is signed in, when it is here."""
    intFace = objEngine.settings.objRemote.objAccount.intFace
    pthFace = objEngine.objPaths.pthRoot / f"face-{intFace}.png"
    return pthFace if intFace and webpicture.usable(pthFace) else None


def _get_face(objEngine: Engine) -> None:
    """Gets the picture when it is another one than the last. One that cannot be had is no reason to bother anybody."""
    intFace = objEngine.settings.objRemote.objAccount.intFace
    pthFace = objEngine.objPaths.pthRoot / f"face-{intFace}.png"
    for pthOld in objEngine.objPaths.pthRoot.glob("face-*.png"):
        if pthOld != pthFace:
            pthOld.unlink(missing_ok=True)
    if not intFace or pthFace.is_file():
        return
    try:
        if bytPicture := remote.look_face(token(objEngine, SIGN_IN)):
            webpicture.keep(bytPicture, pthFace, objEngine)
    except (RemoteError, DownloadError, webpicture.Infected, OSError) as excError:
        logApp.info("The picture of the account was not taken: %s", excError)


def prove(objEngine: Engine) -> None:
    """Reads the sign-in and the key again from what the website signed, when the app starts.

    Whatever else stands in the settings file does not count. Without the website's words nothing is lost: the person
    stays signed in, and the website is asked at once.
    """
    objOptions = objEngine.settings.objRemote
    for objSaid, blnAccount in ((objOptions.objAccount, True), (objOptions.objKey, False)):
        # A signed key lies in a file of its own, which check_key reads.
        if not objSaid.dblAnswered or objSaid.blnSigned:
            continue
        try:
            objStanding, dblAt = remote.proven(objSaid.lstProof, blnAccount=blnAccount)
        except (proof.NotOurs, RemoteError):
            objSaid.blnActive = objSaid.blnCommercial = False
            continue
        dblAnswered, strRefused = objSaid.dblAnswered, objSaid.strRefused
        _note(objSaid, objStanding)
        # The days without the website are counted from its own clock when this one says something unlikely.
        objSaid.dblAnswered, objSaid.strRefused = min(dblAnswered, dblAt + DAY), strRefused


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
    _get_face(objEngine)
    return objStanding


def use_key(objEngine: Engine, strKey: str) -> None:
    """Activates this app with a product key. A signed one is read right here, and the website hears nothing of it.

    It then lies in a file for every server on this computer. Of any other key only the token is kept that the website
    gives for it.
    """
    if productkey.signed_kind(strKey):
        objKey = productkey.read(strKey)
        if objKey.dblUntil and objKey.dblUntil < time.time():
            raise productkey.KeyProblem(f"This product key ended on {text.date(objKey.dblUntil)}.")
        _drop(objEngine, KEY)
        write_atomic(objEngine.objPaths.license, f"{productkey.tidy(strKey)}\n".encode(), blnPrivate=True)
        _note_signed(objEngine, objKey)
    else:
        objPass = remote.activate(strKey, machine(objEngine), _computer())
        _keep(objEngine, KEY, objPass.strToken)
        objStanding = objPass.objStanding
        try:
            # The first answer holds the token, so it cannot be kept as a proof. This one can.
            objStanding = remote.look_key(objPass.strToken)
        except RemoteError as excError:
            logApp.info("The website did not say more about the key: %s", excError)
        objEngine.settings.objRemote.objKey.blnSigned = False
        _note(objEngine.settings.objRemote.objKey, objStanding)
    objEngine.objLicense.settle()
    objEngine.save_settings()


def _note_signed(objEngine: Engine, objKey: ProductKey) -> None:
    """Remembers what a signed key says, in the form of an answer from the website."""
    objSaid = objEngine.settings.objRemote.objKey
    _note(objSaid, Standing(objKey.strOwner, blnActive=True, blnCommercial=True, dblUntil=objKey.dblUntil))
    objSaid.blnSigned = True


def check_key(objEngine: Engine) -> None:
    """Reads the file with the signed key. Another server on this computer may have changed it, or somebody put it there.

    A new version of the app can also know that a key was taken back.
    """
    objSaid = objEngine.settings.objRemote.objKey
    try:
        # Longer than any key, and never all of a large file that got this name by mistake.
        with objEngine.objPaths.license.open(encoding="utf-8", errors="replace") as filKey:
            strKey = filKey.read(2000).strip()
    except OSError:
        strKey = ""
    if not strKey:
        if objSaid.blnSigned:
            objEngine.settings.objRemote.objKey = StandingSettings()
            objEngine.save_settings()
        return
    if has_key(objEngine) and not objSaid.blnSigned:
        return
    try:
        _note_signed(objEngine, productkey.read(strKey))
    except productkey.KeyProblem as excError:
        if objSaid.strRefused != str(excError):
            objEngine.settings.objRemote.objKey = StandingSettings(strRefused=str(excError))
            objEngine.announce_event(Kind.NOTE, "Product key refused", str(excError), Level.WARNING)
    objEngine.save_settings()


def leave(objEngine: Engine, strKind: str) -> bool:
    """Signs out, or takes the product key off this computer. False when the website could not be told."""
    strToken = token(objEngine, strKind)
    if strKind == KEY:
        objEngine.objPaths.license.unlink(missing_ok=True)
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
        for pthFace in objEngine.objPaths.pthRoot.glob("face-*.png"):
            pthFace.unlink(missing_ok=True)
        objEngine.settings.dicFeatures["remote"] = False
        objOptions.strEnded = strEnded
    else:
        objOptions.objKey = StandingSettings(strRefused=strEnded)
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
        if not (strToken := token(objEngine, strKind)) or productkey.signed_kind(strToken):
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
                blnAnswered, objEngine.objWebsite.strProblem = False, str(excError)
            continue
        if strWrong := doubt.words(objStanding.strWarning):
            objEngine.objWebsite.go_dark(strWrong, objStanding.tupProof)
            return False
        _note(objSaid, objStanding)
        if strKind == SIGN_IN:
            objOptions.blnWebsiteCan = objStanding.blnRemote
            _get_face(objEngine)
        objEngine.save_settings()
    return blnAnswered


# Whether it counts


def _days(objSaid: StandingSettings, dblNow: float) -> float:
    """How many days ago the website answered. A clock that was turned back counts as far too long."""
    dblDays = (dblNow - objSaid.dblAnswered) / DAY
    return math.inf if dblDays < -1 else max(0.0, dblDays)


def counts(objSaid: StandingSettings, dblNow: float | None = None) -> bool:
    """Says if a sign-in or a key activates the app now.

    Without a limit it counts for good, also offline for years. Only its last day or a clear answer from the website
    ends it.
    """
    dblNow = dblNow or time.time()
    if not objSaid.dblAnswered or not objSaid.blnActive or 0 < objSaid.dblUntil < dblNow:
        return False
    return not objSaid.intOfflineDays or _days(objSaid, dblNow) <= objSaid.intOfflineDays


def activated(objEngine: Engine) -> bool:
    """One of the ways is enough. While the website looks hacked, nobody loses a license because it cannot be asked."""
    objOptions = objEngine.settings.objRemote
    dblNow = doubt.hacked_at(objOptions) or None
    return counts(objOptions.objAccount, dblNow) or counts(objOptions.objKey, dblNow)


def works(objEngine: Engine, strName: str) -> bool:
    """Says if one of the parts with a switch on the website can be used now."""
    return strName not in free.disabled(objEngine) and (free.is_free(objEngine, strName) or activated(objEngine))


def refusal(objEngine: Engine, strName: str) -> str:
    """Why a part does not work now, with the website's own words where they help. Empty when it works."""
    if works(objEngine, strName):
        return ""
    if strName in free.disabled(objEngine):
        return f"{DISABLED} {free.why(objEngine, strName)}".rstrip()
    return f"{MOVED} {free.why(objEngine, strName)}".rstrip() if just_moved(objEngine, strName) else NOT_FREE


def just_moved(objEngine: Engine, strName: str) -> bool:
    """Says if a part moved to the commercial license, and nobody here has closed the message about it yet."""
    return strName in objEngine.settings.objRemote.lstMoved and strName not in free.disabled(objEngine)


def close_moved(objEngine: Engine, strName: str) -> None:
    """Somebody has read that it moved. From now on it only says what is required."""
    objRemote = objEngine.settings.objRemote
    objRemote.lstMoved = [strOne for strOne in objRemote.lstMoved if strOne != strName]
    objEngine.save_settings()


def describe(objSaid: StandingSettings) -> tuple[str, str]:
    """If this sign-in or key activates the app, in words, and how those words are colored."""
    if objSaid.strRefused:
        return objSaid.strRefused, "warn"
    if not objSaid.blnActive:
        return "This account is not activated yet. Ask the owner.", "warn"
    if 0 < objSaid.dblUntil < time.time():
        return f"Ended on {text.date(objSaid.dblUntil)}.", "warn"
    if objSaid.blnCommercial and not objSaid.intOfflineDays:
        return f"Subscription until {text.date(objSaid.dblUntil)}." if objSaid.dblUntil else "Perpetual license.", "good"
    if not objSaid.intOfflineDays:
        if objSaid.dblUntil:
            return f"Active until {text.date(objSaid.dblUntil)}, also offline.", "good"
        return "Activated permanently, also offline.", "good"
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
    if objEngine.objWebsite.hacked:
        return [objEngine.objWebsite.hacked]
    lstSaid = [objOptions.objAccount.strWarning, objOptions.objKey.strWarning]
    # A limit of one of them does not matter while the other still counts for good.
    if not any(objSaid.blnActive and not objSaid.intOfflineDays for objSaid in (objOptions.objAccount, objOptions.objKey)):
        lstSaid += [
            _connect_soon(objSaid, dblNow, blnOffline=objOptions.blnOffline)
            for objSaid in (objOptions.objAccount, objOptions.objKey)
        ]
    return list(dict.fromkeys(strWords for strWords in lstSaid if strWords))
