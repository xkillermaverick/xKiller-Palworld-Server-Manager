"""Optional parts of the app. A part that is off is never imported and runs nothing."""

from __future__ import annotations

import importlib
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from .engine import Engine

log = logging.getLogger(__name__)


class Runtime(Protocol):
    def start(self) -> None: ...

    def tick(self, now: float) -> None: ...

    def reload(self) -> None: ...

    def stop(self) -> None: ...


class BaseRuntime:
    """Shared do-nothing defaults."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def start(self) -> None:
        return

    def tick(self, now: float) -> None:
        return

    def reload(self) -> None:
        return

    def stop(self) -> None:
        return


@dataclass(frozen=True, slots=True)
class Feature:
    id: str
    title: str
    help: str
    module: str
    recommended: bool = False
    # Needs the server's files or its process, so it cannot work on a server somewhere else.
    here: bool = False


FEATURES: tuple[Feature, ...] = (
    Feature(
        "crash_restart",
        "Restart after a crash",
        "Brings the server back if it closes unexpectedly or stops answering.",
        "crash",
        True,
        here=True,
    ),
    Feature(
        "backups", "Scheduled backups", "Copies your world on a timer and checks every copy.", "backups", True, here=True
    ),
    Feature(
        "scheduled_restart",
        "Scheduled restarts",
        "Restarts at set times, with a countdown in the game.",
        "restart",
        here=True,
    ),
    Feature(
        "server_updates",
        "Palworld updates",
        "Asks Steam for a newer server, then warns players, saves and updates.",
        "updates",
        here=True,
    ),
    Feature("memory_guard", "Memory limit", "Restarts the server when it uses too much memory.", "memory", here=True),
    Feature("save_watch", "Save check", "Tells you if the world stops being saved.", "savewatch", here=True),
    Feature(
        "sleep", "Sleep when empty", "Closes an empty server and wakes it when someone tries to join.", "sleep", here=True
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
        here=True,
    ),
    Feature("guests", "Invited players only", "Removes anyone who is not on your list.", "guests"),
    Feature("player_log", "Player history", "Remembers who has played, and for how long.", "playerlog"),
    Feature("world_map", "Live map", "Shows where players and bases are.", ""),
    Feature("mods", "Mods", "Shows installed mods and switches Workshop mods on or off.", "", here=True),
    Feature("notifications", "Alerts", "Sends messages to Discord, email, ntfy or a web address.", "notify"),
    Feature("discord_bot", "Discord bot", "Lets your Discord server check and control the game server.", "bot"),
    Feature(
        "remote",
        "Remote control",
        "Lets your xKiller Clan account look after this server from the website.",
        "remote",
        here=True,
    ),
    Feature(
        "app_updates",
        "App updates",
        "Looks for a new version when the app opens and once a day. It always asks first.",
        "updater",
    ),
)

BY_ID: Mapping[str, Feature] = {feature.id: feature for feature in FEATURES}


class FeatureHost:
    def __init__(self, engine: Engine) -> None:
        self._engine = engine
        self._running: dict[str, Runtime] = {}

    def get(self, feature_id: str) -> Any | None:
        return self._running.get(feature_id)

    def sync(self) -> None:
        """Start what is on, stop what is off, and tell the rest that settings changed."""
        wanted = self._engine.settings.features
        for feature in FEATURES:
            if not feature.module:
                continue
            running = self._running.get(feature.id)
            on = bool(wanted.get(feature.id)) and not (feature.here and self._engine.distant)
            if on and running is None:
                self._start(feature)
            elif not on and running is not None:
                self._stop(feature.id)
            elif running is not None:
                self._guard(feature.id, running.reload)

    def _start(self, feature: Feature) -> None:
        try:
            module = importlib.import_module(f"{__package__}.parts.{feature.module}")
            runtime: Runtime = module.create(self._engine)
            runtime.start()
        except Exception as error:
            log.exception("Could not start %s", feature.id)
            self._engine.report_problem(f"{feature.title} could not start", str(error))
            return
        self._running[feature.id] = runtime

    def _stop(self, feature_id: str) -> None:
        runtime = self._running.pop(feature_id, None)
        if runtime is not None:
            self._guard(feature_id, runtime.stop)

    def _guard(self, feature_id: str, call: Any, *arguments: Any) -> None:
        try:
            call(*arguments)
        except Exception:
            log.exception("%s failed", feature_id)

    def tick(self, now: float) -> None:
        for feature_id, runtime in list(self._running.items()):
            self._guard(feature_id, runtime.tick, now)

    def stop_all(self) -> None:
        for feature_id in list(self._running):
            self._stop(feature_id)
