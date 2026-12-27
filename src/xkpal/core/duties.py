"""Decides who does what when PalDefender and this app could both do the same job.

Two rules keep them from getting in each other's way. The app rests where PalDefender already does the
job, because PalDefender sits inside the game and sees more. And whatever would lock people out, or
show them everything twice, is pointed out together with the change that solves it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field

from .guard import Guard
from .guardlist import INSIDE
from .settings import AppSettings

APP, GUARD, BOTH, NOBODY = "This app", "PalDefender", "Both", "Nobody"
# These addresses are this computer itself, so nobody who plays on another one is covered by them.
HERE = {"127.0.0.1", "::1", "localhost"}


@dataclass(frozen=True, slots=True)
class Duty:
    """One job, who does it now, and what can be changed about that."""

    strId: str
    strTitle: str
    strWho: str
    strText: str
    # The button and what it changes in PalDefender. Without a button there is nothing to choose.
    strAction: str = ""
    dicChanges: Mapping[str, str] = field(default_factory=dict)
    # Something is wrong, so it is shown first and stands out.
    blnWarning: bool = False


def guard_greets(objGuard: Guard | None) -> bool:
    """Says if PalDefender welcomes players, so that the app stays quiet."""
    return objGuard is not None and objGuard.installed and any(map(str.strip, objGuard.value("MOTD")))


def guard_checks_guests(objGuard: Guard | None) -> bool:
    """Says if PalDefender stops strangers at the door, so that the app does not have to remove them."""
    return objGuard is not None and objGuard.installed and bool(objGuard.value("useWhitelist"))


def _greeting(objGuard: Guard, objSettings: AppSettings) -> Duty:
    """Who welcomes players."""
    strWelcome = objSettings.objMessages.strWelcome.strip()
    blnApp = bool(objSettings.dicFeatures.get("messages") and strWelcome)
    if guard_greets(objGuard):
        strText = "Only the player who joins sees it." + (" The greeting under Automation rests." if blnApp else "")
        return Duty("greeting", "Greeting players", GUARD, strText, "Let this app do it" if blnApp else "", {"MOTD": "[]"})
    if blnApp:
        strMotd = json.dumps([strWelcome.replace("{name}", "{PlayerName}")], ensure_ascii=False)
        strText = "Everyone sees the greeting. PalDefender shows it to the new player only."
        return Duty("greeting", "Greeting players", APP, strText, "Let PalDefender do it", {"MOTD": strMotd})
    return Duty("greeting", "Greeting players", NOBODY, "Fill in the welcome messages below to greet players.")


def _guests(objGuard: Guard, objSettings: AppSettings) -> Duty:
    """Who keeps strangers out."""
    strTitle = "Invited players only"
    blnApp = bool(objSettings.dicFeatures.get("guests"))
    if guard_checks_guests(objGuard):
        if not objGuard.guests():
            return Duty(
                "guests",
                strTitle,
                GUARD,
                "The list of invited players is empty, so nobody can join. Add players on the Players page, or turn it off.",
                "Let everyone in",
                {"useWhitelist": "False"},
                blnWarning=True,
            )
        return Duty("guests", strTitle, GUARD, "Strangers are stopped at the door, with the list on the Players page.")
    if blnApp:
        strText = "Strangers are removed just after they join. PalDefender can stop them at the door, with the same list."
        blnReady = bool(objSettings.objGuests.dicAllowed)
        return Duty("guests", strTitle, APP, strText, "Let PalDefender do it" if blnReady else "", {"useWhitelist": "True"})
    return Duty("guests", strTitle, NOBODY, "Everyone with the server password can join.")


def _discord(objGuard: Guard, objSettings: AppSettings) -> Duty | None:
    """Whether Discord would hear about joins twice."""
    objAlerts = objSettings.objNotifications
    blnApp = bool(
        objSettings.dicFeatures.get("notifications")
        and objAlerts.objDiscord.blnEnabled
        and {"player.joined", "player.left"} & set(objAlerts.lstKinds)
    )
    strKey = f"{INSIDE}webhookURL_JoinLeave"
    blnGuard = bool(objGuard.value(strKey)) and bool(objGuard.value("announceConnections"))
    if blnApp and blnGuard:
        return Duty(
            "discord",
            "Joins on Discord",
            BOTH,
            "Discord hears about every join twice.",
            "Leave it to this app",
            {strKey: '""'},
            blnWarning=True,
        )
    return None


def _admins(objGuard: Guard) -> Duty | None:
    """Whether admins could still become admin in the game."""
    if not objGuard.value("useAdminWhitelist") or {strLine.strip() for strLine in objGuard.value("adminIPs")} - HERE - {""}:
        return None
    return Duty(
        "admins",
        "Becoming admin in the game",
        NOBODY,
        "PalDefender only lets admins in from known addresses, and the list has none besides this computer. "
        "Add your admins' addresses under Admins, or turn the check off.",
        "Turn the check off",
        {"useAdminWhitelist": "False"},
        blnWarning=True,
    )


def find(objGuard: Guard, objSettings: AppSettings) -> list[Duty]:
    """Every job both programs could do, with what needs attention first."""
    lstFound = [
        _admins(objGuard),
        _discord(objGuard, objSettings),
        _guests(objGuard, objSettings),
        _greeting(objGuard, objSettings),
    ]
    return sorted((objDuty for objDuty in lstFound if objDuty is not None), key=lambda objDuty: not objDuty.blnWarning)
