"""The same steps for a server that runs somewhere else and is steered through its host."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

from .. import ways
from ..events import Kind, Level
from ..process import LaunchError
from ..rest import RestError, WrongPassword
from ..tasks import Task
from .jobs import Jobs
from .states import State

if TYPE_CHECKING:
    pass

logApp = logging.getLogger(__name__)


class Distant(Jobs):
    """The same steps for a server that runs somewhere else and is steered through its host."""

    def _update_distant(self, intSeconds: int) -> Task:
        """Lets the panel on the other computer update the server there."""

        def work(objTask: Task) -> None:
            """The job itself: stop, let the panel update it, and start it again if it was running."""
            if self.objHelper is None:
                self._need()
            assert self.objHelper is not None
            blnWasRunning = self._blnWasRunning
            if blnWasRunning:
                self._bring_down_distant(objTask, intSeconds, "Server updating")
            objTask.update(f"{self.objHelper.strTitle} updates the server", blnCanCancel=True)
            if not self.objHelper.update():
                raise LaunchError(
                    f"{self.objHelper.strTitle} updates the server when it starts, so there is no separate update."
                )
            objTask.sleep(5)
            while self.objHelper.phase() is ways.Phase.WORKING:
                objTask.sleep(3)
            self.announce_event(Kind.UPDATED, "Server updated", f"By {self.objHelper.strTitle}", Level.GOOD)
            if blnWasRunning:
                self._bring_up_distant(objTask, "Server started")

        return self._begin("Updating the server", State.INSTALLING, work)

    def _bring_up_distant(self, objTask: Task, strTitle: str) -> None:
        """Lets the panel on the other computer start the server, and waits until it answers."""
        self._check_hold()
        if self.objHelper is None:
            raise LaunchError(
                "This server runs on another computer. To start it from here, connect AMP or a panel on Server setup."
            )
        if strProblem := self.objHelper.problem():
            raise LaunchError(strProblem)
        objTask.update(f"Asking {self.objHelper.strTitle} to start the server", blnCanCancel=False)
        self._blnExpectExit = True
        self.objHelper.start()
        objTask.update("Waiting for the server to answer", blnCanCancel=True)
        dblEnd = time.monotonic() + 240
        while True:
            objTask.sleep(2)
            try:
                self.client(dblTimeout=3).metrics()
                break
            except WrongPassword:
                raise
            except RestError as excError:
                if time.monotonic() > dblEnd:
                    raise LaunchError(
                        f"{self.objHelper.strTitle} started it, but the server does not answer yet."
                    ) from excError
        self._blnWasRunning, self._blnExpectExit = True, False
        self.announce_event(Kind.STARTED, strTitle, f"By {self.objHelper.strTitle}", Level.GOOD)

    def _bring_down_distant(self, objTask: Task, intSeconds: int, strMessage: str) -> None:
        """The same for a server on another computer, which can only be asked."""
        objClient = self.client(dblTimeout=10)
        objClient.metrics()
        self._count_down(objTask, objClient, intSeconds, strMessage)
        objTask.update("Saving the world", blnCanCancel=False)
        objClient.save()
        objTask.update("Waiting for the server to close", blnCanCancel=False)
        self._blnExpectExit = True
        # The panel would start the server again after a normal shutdown, so it is asked to stop it.
        if self.objHelper is not None:
            self.objHelper.stop()
        else:
            objClient.shutdown(1, self.told(strMessage))
        for _ in range(self.settings.objServer.intStopTimeout):
            objTask.sleep(1)
            try:
                self.client(dblTimeout=2).metrics()
            except RestError:
                return
        raise RestError("The server was asked to close, but it is still answering.")
