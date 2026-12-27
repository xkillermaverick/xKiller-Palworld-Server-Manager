"""Looks at the world before every start, and puts a damaged one right."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from .. import saves
from ..events import Kind, Level
from ..features import BaseRuntime
from ..process import LaunchError

if TYPE_CHECKING:
    from ..tasks import Task

logApp = logging.getLogger(__name__)


class WorldCheck(BaseRuntime):
    """Stands between a damaged world and the server.

    Palworld makes a new world when it cannot open the old one, and everybody starts at level one. So with this on, a
    world that cannot be put right keeps the server off until somebody has looked at it.
    """

    def before_start(self, objTask: Task) -> None:
        """Checks the world in use while the server is off."""
        from ..worlds.savefile import SaveError

        objEngine = self.objEngine
        if objEngine.objLayout is None:
            return
        pthWorld = objEngine.objLayout.worlds / saves.active_world(objEngine.objLayout)
        if not pthWorld.is_dir() or not any(pthWorld.iterdir()):
            return  # A new server makes its world by itself.
        objTask.update("Looking at the world")
        try:
            lstText = objEngine.objWorlds.put_right(objTask, pthWorld)
        except (SaveError, OSError) as excWhy:
            logApp.warning("The world could not be put right", exc_info=True)
            raise LaunchError(
                f"The world is damaged and could not be put right, so the server was not started. {excWhy}"
            ) from excWhy
        if lstText:
            objEngine.announce_event(
                Kind.RESTORED, "The world was damaged and was put right", " ".join(lstText)[:600], Level.WARNING
            )


create = WorldCheck
