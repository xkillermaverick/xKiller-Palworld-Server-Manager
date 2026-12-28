"""The player for a video behind the window. It is fetched when the first video is chosen, and renewed together with Qt."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Signal

from ...core import extras
from ...core.skin import FILMS
from ...core.tasks import Task
from .. import theme
from ..widgets import Ask

if TYPE_CHECKING:
    from ..window import Window


class Player(QObject):
    """Knows if videos can be played here, and gets what is missing."""

    # It is being fetched, or it no longer is.
    sigWorking = Signal(bool)

    def __init__(self, frmWindow: Window) -> None:
        """Looks at nothing yet: most people never use a video."""
        super().__init__(frmWindow)
        self._frmWindow = frmWindow
        self._pthTools = frmWindow.objEngine.objPaths.tools
        self.blnWorking = False

    @property
    def ready(self) -> bool:
        """Says if a video can be played now."""
        return extras.use(extras.VIDEO, self._pthTools)

    def begin(self) -> None:
        """Readies the player before the window opens, if a video belongs to the look. After an update of Qt it is fetched anew."""
        pthFile = theme.objSkin.pthFile
        blnFilm = theme.objSkin.strKind == "file" and pthFile is not None and pthFile.suffix.lower() in FILMS
        if blnFilm and not self.ready and extras.wanted_before(extras.VIDEO, self._pthTools):
            self._fetch(self._frmWindow.objStage.again)

    def offer(self, fncThen: Callable[[], None]) -> None:
        """Goes on when a video can be played. Otherwise asks if the player may be fetched first."""
        if self.ready:
            fncThen()
        elif not self.blnWorking and Ask.sure(
            self._frmWindow, "Get the video player?", "Videos need it. It comes from pypi.org, once.", "Download"
        ):
            self._fetch(fncThen)

    def _fetch(self, fncThen: Callable[[], None]) -> None:
        """Gets it in the background. The page with the transfers shows how far it is."""
        objTask = Task("Video player")
        objTask.objTransfers = self._frmWindow.objEngine.objTransfers
        self.blnWorking = True
        self.sigWorking.emit(True)

        def ended() -> None:
            """It is there, or it did not work."""
            self.blnWorking = False
            self.sigWorking.emit(False)

        def done(_varNothing: object) -> None:
            """Goes on with what the player was needed for."""
            strWhy = extras.problem(extras.VIDEO) if self.ready else "it was not found"
            if strWhy:
                self._frmWindow.say(f"The video player does not work here: {strWhy}.", "bad")
            else:
                fncThen()

        self._frmWindow.objBridge.run(lambda: extras.get(extras.VIDEO, self._pthTools, objTask), done, fncEnded=ended)
