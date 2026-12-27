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

    @property
    def strSwitch(self) -> str:
        """The name of this feature in the website's switches. It never changes."""
        return f"part.{self.strId}"


FEATURES: tuple[Feature, ...] = (
    Feature(
        "crash_restart",
        "Restart after a crash",
        "Brings the server back if it closes unexpectedly or stops answering.",
        "crash",
        True,
        blnHere=True,
    ),
    Feature(
        "crash_detective",
        "Crash detective",
        "Finds out why the server crashed, from what Palworld and this computer wrote down, and says what helps.",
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
        "server_updates",
        "Palworld updates",
        "Asks Steam for a newer server, then warns players, saves and updates.",
        "updates",
        blnHere=True,
    ),
    Feature("memory_guard", "Memory limit", "Restarts the server when it uses too much memory.", "memory", blnHere=True),
    Feature("save_watch", "Save check", "Tells you if the world stops being saved.", "savewatch", blnHere=True),
    Feature(
        "world_check",
        "World check at every start",
        "Opens the world before the server starts. A damaged one is repaired, or brought back from the newest good copy.",
        "worldcheck",
        blnHere=True,
    ),
    Feature(
        "sleep", "Sleep when empty", "Closes an empty server and wakes it when someone tries to join.", "sleep", blnHere=True
    ),
    Feature(
        "stay_awake",
        "Keep this computer awake",
        "Stops it from going to sleep by itself while it looks after a server. The screen can still turn off.",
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
        "Uses a different preset on the days you choose, then puts yours back.",
        "themes",
        blnHere=True,
    ),
    Feature("guests", "Invited players only", "Removes anyone who is not on your list.", "guests"),
    Feature(
        "player_rules",
        "Player rules",
        "Notices names and words you do not want, too many messages, and levels or speeds the game does not have.",
        "rules",
    ),
    Feature("player_log", "Player history", "Remembers who has played, and for how long.", "playerlog"),
    Feature("world_map", "Live map", "Shows where players and bases are.", ""),
    Feature("mods", "Mods", "Shows installed mods, and adds them, turns them off or takes them out.", "", blnHere=True),
    Feature(
        "mod_store",
        "Find mods",
        "Looks for mods on the websites you choose, puts them in the right folder and tells you about new versions.",
        "modstore",
        blnHere=True,
    ),
    Feature(
        "virus_scanner",
        "Virus scanner",
        "Looks at every download, upload and mod before it is used, and at the server folder when you want.",
        "scanner",
    ),
    Feature(
        "protection_watch",
        "Protection watch",
        "Tells you when a stranger, a mod or another program touches your server, world, settings or backups. It only tells.",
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
    Feature("discord_bot", "Discord bot", "Lets your Discord server check and control the game server.", "bot"),
    Feature("telegram_bot", "Telegram bot", "Lets people you allow check and control the server from Telegram.", "telegram"),
    Feature(
        "chat_commands",
        "Commands in the game's chat",
        "Players you allow type commands such as !restart 5 while they play. No mod is needed.",
        "chat",
        blnHere=True,
    ),
    Feature(
        "remote",
        "Remote control",
        "Lets your xKiller Clan account look after this server from the website.",
        "remote",
        blnHere=True,
    ),
    Feature(
        "site",
        "Control site",
        "Opens a website of your own on this computer, so people you invite can look after the server from a browser.",
        "site",
    ),
    Feature(
        "servers",
        "Several servers",
        "Shows every server on one page, also those that other managers look after, and does one job for all of them.",
        "servers",
    ),
    Feature(
        "app_updates",
        "App updates",
        "Looks for a new version when the app opens and once a day. It always asks first.",
        "updater",
    ),
    Feature(
        "addon_updates",
        "Add-on updates",
        "Looks once a day for new versions of the add-ons you installed. The old version is kept, "
        "and comes back by itself when the server does not run with the new one.",
        "addon_updates",
        blnHere=True,
    ),
    Feature(
        "piece_updates",
        "Python and package updates",
        "Looks once a day for newer versions of Python and of the packages this app is built with. "
        "They are tried out beside the ones in use before anything changes.",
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
        """Says if the user wants a feature and may use it now. By default nobody is limited, activated or not."""
        from . import account

        objEngine = self._objEngine
        blnWanted = bool(objEngine.settings.dicFeatures.get(strFeatureId))
        return blnWanted and account.works(objEngine, BY_ID[strFeatureId].strSwitch)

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
