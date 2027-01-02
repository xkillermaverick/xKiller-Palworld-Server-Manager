"""Optional parts of the app. A part that is off is never imported and runs nothing."""

from __future__ import annotations

import importlib
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from .engine import Engine

from .whom import asked_by

logApp = logging.getLogger(__name__)


class Runtime(Protocol):
    """What every feature can do. The engine only knows these four."""

    def start(self) -> None:
        """Called when the feature is switched on."""

    def tick(self, dblNow: float) -> None:
        """Called every few seconds with the current time."""

    def reload(self) -> None:
        """Called after the settings changed."""

    def stop(self) -> None:
        """Called when the feature is switched off or the app closes."""


class BaseRuntime:
    """Shared do-nothing defaults."""

    def __init__(self, objEngine: Engine) -> None:
        """Remembers the engine this feature works for."""
        self.objEngine = objEngine

    def start(self) -> None:
        """Does nothing unless a feature needs it."""
        return

    def tick(self, dblNow: float) -> None:
        """Does nothing unless a feature needs it."""
        return

    def reload(self) -> None:
        """Does nothing unless a feature needs it."""
        return

    def stop(self) -> None:
        """Does nothing unless a feature needs it."""
        return


@dataclass(frozen=True, slots=True)
class Feature:
    """One feature the user can switch on, and the module that holds it."""

    strId: str
    strTitle: str
    strHelp: str
    strModule: str
    blnRecommended: bool = False
    # Needs the server's files or its process, so it cannot work on a server somewhere else.
    blnHere: bool = False
    # Made for businesses, so it needs a commercial license.
    blnCommercial: bool = False

    @property
    def strSwitch(self) -> str:
        """The name of this feature in the website's switches. It never changes."""
        return f"{'business' if self.blnCommercial else 'part'}.{self.strId}"


FEATURES: tuple[Feature, ...] = (
    Feature(
        "crash_restart",
        "Restart after a crash",
        "Restarts the server after a crash or freeze.",
        "crash",
        True,
        blnHere=True,
    ),
    Feature(
        "crash_detective",
        "Crash detective",
        "Finds out why the server crashed and what helps.",
        "detective",
        True,
        blnHere=True,
    ),
    Feature(
        "backups", "Scheduled backups", "Copies your world on a timer and checks every copy.", "backups", True, blnHere=True
    ),
    Feature(
        "scheduled_restart",
        "Scheduled restarts",
        "Restarts at set times, with a countdown in the game.",
        "restart",
        blnHere=True,
    ),
    Feature(
        "timetable",
        "Timetable",
        "Updates, restarts, backups, events and more at the times you set.",
        "timetable",
        blnHere=True,
    ),
    Feature(
        "server_updates",
        "Palworld updates",
        "Keeps the server up to date.",
        "updates",
        blnHere=True,
    ),
    Feature("memory_guard", "Memory limit", "Restarts the server when it uses too much memory.", "memory", blnHere=True),
    Feature("save_watch", "Save check", "Tells you if the world stops being saved.", "savewatch", blnHere=True),
    Feature(
        "world_check",
        "World check",
        "Repairs a damaged world before the server starts. If nothing helps, the server stays off.",
        "worldcheck",
        blnHere=True,
    ),
    Feature(
        "sleep", "Sleep when empty", "Closes an empty server and wakes it when someone tries to join.", "sleep", blnHere=True
    ),
    Feature(
        "stay_awake",
        "Keep awake",
        "The screen can still turn off.",
        "awake",
    ),
    Feature(
        "messages",
        "In-game messages",
        "Welcomes players, repeats your announcements and runs commands on a timer.",
        "messages",
    ),
    Feature(
        "theme_days",
        "Theme days",
        "Uses a different preset on the days you choose.",
        "themes",
        blnHere=True,
    ),
    Feature("guests", "Invited players only", "Removes anyone who is not on your list.", "guests"),
    Feature(
        "player_rules",
        "Player rules",
        "Names, words, spam, and impossible levels or speeds.",
        "rules",
    ),
    Feature("player_log", "Player history", "Remembers who has played, and for how long.", "playerlog"),
    Feature("rewards", "Points and shop", "Players collect points for their time here and get things for them.", "rewards"),
    Feature("world_map", "Live map", "Shows where players and bases are.", ""),
    Feature("mods", "Mods", "Add, turn off and remove mods.", "", blnHere=True),
    Feature(
        "mod_store",
        "Find mods",
        "Find, install and update mods.",
        "modstore",
        blnHere=True,
    ),
    Feature(
        "virus_scanner",
        "Virus scanner",
        "Checks every download, upload and mod.",
        "scanner",
    ),
    Feature(
        "protection_watch",
        "Protection watch",
        "Tells you when something touches your server, world or backups.",
        "watch",
        True,
        blnHere=True,
    ),
    Feature(
        "notifications",
        "Alerts",
        "Sends messages to your phone, Discord, Slack, Telegram, email or a web address.",
        "notify",
    ),
    Feature("discord_bot", "Discord bot", "Control the server from Discord.", "bot"),
    Feature("telegram_bot", "Telegram bot", "Control the server from Telegram.", "telegram"),
    Feature(
        "chat_commands",
        "Chat commands",
        "Commands such as !restart 5, for players you allow.",
        "chat",
        blnHere=True,
    ),
    Feature(
        "assistant",
        "Assistant in the game",
        "Players ask in the game's chat, and an AI answers there.",
        "assistant",
    ),
    Feature(
        "remote",
        "Remote control",
        "Control the server from xkillerclan.com.",
        "remote",
        blnHere=True,
    ),
    Feature(
        "site",
        "Your website",
        "A website for your players, with a control panel for you.",
        "site",
    ),
    Feature(
        "websites",
        "Other websites",
        "Runs your own websites on this computer, with PHP and a database when they need it.",
        "websites",
    ),
    Feature(
        "home_name",
        "Dynamic DNS",
        "A name that always leads here, also when your internet address changes.",
        "homename",
    ),
    Feature(
        "servers",
        "Multiple servers",
        "All your servers on one page.",
        "servers",
    ),
    Feature(
        "games",
        "Other games",
        "Servers of more than 300 other games, with settings, console and backups.",
        "games",
    ),
    Feature(
        "customers",
        "Customers",
        "Rent out servers. Each customer only sees their own.",
        "customers",
        blnCommercial=True,
    ),
    Feature(
        "brand",
        "Your brand",
        "Your own logo and name in the app itself and on the loading screens.",
        "brand",
        blnCommercial=True,
    ),
    Feature(
        "app_updates",
        "App updates",
        "Checks once a day. Always asks first.",
        "updater",
    ),
    Feature(
        "addon_updates",
        "Add-on updates",
        "Keeps UE4SS, PalDefender and other add-ons up to date.",
        "addon_updates",
        blnHere=True,
    ),
    Feature(
        "piece_updates",
        "Python and package updates",
        "Keeps the parts this app is built with up to date.",
        "piece_updates",
    ),
)

BY_ID: Mapping[str, Feature] = {objFeature.strId: objFeature for objFeature in FEATURES}


class FeatureHost:
    """Loads the features that are on and leaves the others out of memory."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts with nothing loaded."""
        self._objEngine = objEngine
        self._dicRunning: dict[str, Runtime] = {}

    def is_on(self, strFeatureId: str) -> bool:
        """Says if the user wants a feature and may use it now."""
        return bool(self._objEngine.settings.dicFeatures.get(strFeatureId)) and self.may_use(strFeatureId)

    def may_use(self, strFeatureId: str) -> bool:
        """Says if a feature works here once it is turned on. What is not free for everybody needs a license."""
        from . import account, commercial

        if self._objEngine.objUsage.blocked:
            return False
        objFeature = BY_ID[strFeatureId]
        if objFeature.blnCommercial:
            return commercial.may_use(self._objEngine, strFeatureId)
        return account.works(self._objEngine, objFeature.strSwitch)

    def get(self, strFeatureId: str) -> Any | None:
        """A running feature, or None when it is off."""
        return self._dicRunning.get(strFeatureId)

    def sync(self) -> None:
        """Start what is on, stop what is off, and tell the rest that settings changed."""
        for objFeature in FEATURES:
            if not objFeature.strModule:
                continue
            objRunning = self._dicRunning.get(objFeature.strId)
            blnOn = self.is_on(objFeature.strId) and not (objFeature.blnHere and self._objEngine.distant)
            if blnOn and objRunning is None:
                self._start(objFeature)
            elif not blnOn and objRunning is not None:
                self._stop(objFeature.strId)
            elif objRunning is not None:
                self._guard(objFeature.strId, objRunning.reload)

    def _start(self, objFeature: Feature) -> None:
        """Loads and starts a feature. A failure is reported and leaves the rest running."""
        try:
            objModule = importlib.import_module(f"{__package__}.parts.{objFeature.strModule}")
            objRuntime: Runtime = objModule.create(self._objEngine)
            objRuntime.start()
        except Exception as excError:
            logApp.exception("Could not start %s", objFeature.strId)
            self._objEngine.report_problem(f"{objFeature.strTitle} could not start", str(excError))
            return
        self._dicRunning[objFeature.strId] = objRuntime

    def _stop(self, strFeatureId: str) -> None:
        """Stops a feature and lets go of it."""
        objRuntime = self._dicRunning.pop(strFeatureId, None)
        if objRuntime is not None:
            self._guard(strFeatureId, objRuntime.stop)

    def _guard(self, strFeatureId: str, objCall: Any, *tupArguments: Any) -> None:
        """Calls a feature so that its mistake cannot stop the engine."""
        try:
            objCall(*tupArguments)
        except Exception:
            logApp.exception("%s failed", strFeatureId)

    def tick(self, dblNow: float) -> None:
        """Gives every running feature its turn."""
        for strFeatureId, objRuntime in list(self._dicRunning.items()):
            with asked_by(BY_ID[strFeatureId].strTitle):
                self._guard(strFeatureId, objRuntime.tick, dblNow)

    def stop_all(self) -> None:
        """Stops every feature."""
        for strFeatureId in list(self._dicRunning):
            self._stop(strFeatureId)
