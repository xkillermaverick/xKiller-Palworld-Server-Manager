"""Lets this app put a newer version of itself in place, or the original over a changed copy."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtWidgets import QApplication

from ..core import pieces, text
from ..core import repair as core
from ..core.events import Kind, Level
from ..core.ownfiles import Look
from ..core.parts import updater
from ..core.tasks import Task
from .links import go
from .widgets import Ask, Option

if TYPE_CHECKING:
    from .window import Window

SHOWN = 5  # How many changed files are named.


def files(objOwn: Look) -> str:
    """The names of the changed files, or the first of them."""
    strMore = f" and {len(objOwn.tupChanged) - SHOWN} more" if len(objOwn.tupChanged) > SHOWN else ""
    return f"{', '.join(objOwn.tupChanged[:SHOWN])}{strMore}"


def changed(objOwn: Look) -> str:
    """Says which files of this app are not as they were published. Nothing when all of them are."""
    return f"This copy was changed: {files(objOwn)}." if objOwn.tupChanged else ""


def _get[T](frmWindow: Window, fncGet: Callable[[Task], T], fncReady: Callable[[T], None], strSaid: str) -> None:
    """Downloads a version, and closes the app when it was checked. The server goes on meanwhile."""
    if frmWindow.blnUpdating:
        return
    objTask = Task("Updating the app")
    objTask.objTransfers = frmWindow.objEngine.objTransfers
    # Kept by the window, because a page can be built again before the download ends.
    frmWindow.blnUpdating = True
    frmWindow._refresh()
    frmWindow.say(strSaid)

    def ready(varGot: T) -> None:
        """The download is checked: opens the app again."""
        frmWindow.save_now()
        fncReady(varGot)
        QApplication.quit()

    def ended() -> None:
        """The download ended, well or not."""
        frmWindow.blnUpdating = False
        frmWindow._refresh()

    frmWindow.objBridge.run(lambda: fncGet(objTask), ready, fncEnded=ended)


def install(frmWindow: Window, objRelease: updater.Release) -> None:
    """Puts a newer version in place."""
    objPaths = frmWindow.objEngine.objPaths
    _get(
        frmWindow,
        lambda objTask: updater.fetch(objRelease, objPaths.downloads, objTask),
        lambda pthNew: updater.hand_over(pthNew, objPaths.strProfile),
        f"Downloading version {objRelease.strVersion}.",
    )


class Repair(Ask):
    """Asks if only the changed files are replaced, or the whole app."""

    def __init__(self, frmWindow: Window) -> None:
        """Offers both ways. The small one is chosen."""
        super().__init__(
            frmWindow,
            "Repair the app",
            "The original comes from GitHub, and the app starts again. Your settings and saves stay, and your server keeps "
            "running.",
            "Repair",
        )
        self.blnWhole = False
        strFiles = files(frmWindow.objEngine.objWebsite.objOwn)
        wgtFew = Option(
            "Only the changed files", f"{strFiles}. They are kept in the data folder.", lambda: self._pick(False)
        )
        wgtAll = Option("The whole app", "Installs the newest version again.", lambda: self._pick(True))
        self.dicOptions = {False: wgtFew, True: wgtAll}
        for wgtOption in self.dicOptions.values():
            self.layFields.addWidget(wgtOption)
        self._pick(False)

    def _pick(self, blnWhole: bool) -> None:
        """Marks one of them."""
        self.blnWhole = blnWhole
        for blnOne, wgtOption in self.dicOptions.items():
            wgtOption.chkMark.setChecked(blnOne is blnWhole)


def repair(frmWindow: Window) -> None:
    """Puts the original over a changed or damaged copy. Where the app cannot do that, it opens the download page."""
    if not pieces.can_replace_app():
        go(updater.RELEASES)
        return
    objEngine, blnWhole = frmWindow.objEngine, True
    objPaths = objEngine.objPaths
    if core.can_mend():
        frmAsk = Repair(frmWindow)
        if not frmAsk.exec():
            return
        blnWhole = frmAsk.blnWhole
    if blnWhole:
        _get(
            frmWindow,
            lambda objTask: core.whole(objPaths, objTask),
            lambda pthNew: updater.hand_over(pthNew, objPaths.strProfile),
            "Downloading the original.",
        )
        return

    def mended(intFiles: int) -> None:
        """Every file is the original one now, and counts when the app starts again."""
        strDetail = f"{text.count(intFiles, 'file')} replaced. The changed ones are in {objPaths.pthRoot / 'changed-files'}."
        objEngine.announce_event(Kind.NOTE, "The app was repaired", strDetail, Level.GOOD)
        pieces.restart(objPaths.strProfile)

    _get(frmWindow, lambda objTask: core.mend(objPaths, objTask), mended, "Downloading the original.")
