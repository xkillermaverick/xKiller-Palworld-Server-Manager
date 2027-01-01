"""Adds, updates and removes mods and the tools other people made."""

from __future__ import annotations

import contextlib
import logging
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from .. import mods, text
from ..addons import LOADERS, SAVE_TOOLS, Addon
from ..download import DownloadError, download
from ..events import Kind, Level
from ..modstore import ArrivalChanged
from ..modstore.archive import ENDINGS
from ..modstore.goods import ModFile
from ..modstore.keeper import Kept, Lacking, Origin
from ..modstore.shown import Shown, gather
from ..process import LaunchError
from ..tasks import Task
from .states import SettingsChanged
from .trying import Trying

if TYPE_CHECKING:
    pass

logApp = logging.getLogger(__name__)


class ModJobs(Trying):
    """Adds, updates and removes mods and the tools other people made."""

    def _undo_addons(self) -> bool:
        """Goes back to the add-ons from before, when the server does not run with the new ones. Says if it did."""
        if not self._blnTrial or self.objLayout is None:
            return False
        self._blnTrial = False
        lstSaid = []
        for objAddon in self.objAddons.on_trial():
            try:
                strVersion = self.objAddons.go_back(objAddon, self.objLayout)
            except (OSError, ValueError) as excError:
                self.report_problem(f"{objAddon.strName} could not be restored", str(excError))
                continue
            strWords = f"version {strVersion} was restored" if strVersion else "it was taken out again"
            lstSaid.append(f"{objAddon.strName}: {strWords}")
        if not lstSaid:
            return False
        self.announce_event(
            Kind.NOTE,
            "The server did not run with a new add-on",
            f"{', '.join(lstSaid)}. The server starts again without the new version.",
            Level.WARNING,
        )
        self.objBus.publish(SettingsChanged())
        return True

    def install_addon(self, *tupAddons: Addon) -> Task:
        """Downloads and installs add-ons, in the order they are given. A running server restarts once to load them."""
        strNames = " and ".join(objAddon.strName for objAddon in tupAddons)
        return self._begin(f"Installing {strNames}", None, lambda objTask: self._put_addons(objTask, tupAddons))

    def _put_addons(self, objTask: Task, tupAddons: tuple[Addon, ...], fncAlso: Callable[[], object] | None = None) -> None:
        """Installs add-ons inside a job. ``fncAlso`` is done in the same pause, so that one restart is enough for both."""
        dicVersions: dict[Addon, str] = {}

        def put(objAddon: Addon, objPause: contextlib.AbstractContextManager[None] | None = None) -> None:
            """Installs one of them."""
            objLayout = None if objAddon is SAVE_TOOLS else self._need()[0]
            dicVersions[objAddon] = self.objAddons.install(objAddon, objLayout, objTask, objPause)

        if tupAddons == (SAVE_TOOLS,):
            put(SAVE_TOOLS)
        else:
            self._need()
            strNames = " and ".join(objAddon.strName for objAddon in tupAddons)
            objPause = self._pause(objTask, f"Server restarting for {strNames}", blnStartAnyway=True)
            self._blnTrial = True
            if len(tupAddons) == 1 and fncAlso is None:
                put(tupAddons[0], objPause)
            else:
                with objPause:
                    for objAddon in tupAddons:
                        put(objAddon)
                    if fncAlso is not None:
                        fncAlso()
        for objAddon, strVersion in dicVersions.items():
            if self.objAddons.version(objAddon, self.objLayout) != strVersion:
                raise LaunchError(f"The server does not run with {objAddon.strName} {strVersion}, so it was undone.")
            self.announce_event(Kind.UPDATED, f"{objAddon.strName} {strVersion} installed", "", Level.GOOD)
        self.objBus.publish(SettingsChanged())

    def add_mod(self, pthFile: Path, objFrom: Origin | None = None, *, strReplaces: str = "") -> str:
        """Puts a mod from a file in the server, or a new version in the place of the old one. Says what happened.

        New files do not disturb a server that runs, so only a new version stops it for a moment. That is
        only possible inside a job, which is what renew_mod is for.
        """
        if self.fncCheckOwn is not None:
            self.fncCheckOwn(pthFile)
        return self._put_mod(pthFile, objFrom or Origin(pthFile.stem), strReplaces)

    def _put_mod(
        self,
        pthFile: Path,
        objFrom: Origin,
        strReplaces: str = "",
        objPause: contextlib.AbstractContextManager[None] | None = None,
    ) -> str:
        """Hands the file to the keeper of mods and tells everybody what was added."""
        objKept = self.objMods.put(
            self._need()[0],
            pthFile,
            objFrom,
            strReplaces=strReplaces,
            objPause=objPause,
            blnRunning=self.objSnapshot.running,
        )
        strName = f"{objKept.strName} {objKept.strVersion}".strip()
        strWhen = "It loads at the next restart." if objPause is None else ""
        if objKept.lstSpared:
            strKept = ", ".join(PurePosixPath(strFile).name for strFile in objKept.lstSpared)
            strWhen = f"Your own changes in {strKept} were kept. {strWhen}".strip()
        strTitle = f"Updated {strName}" if objKept.dicBefore else f"Added {strName}"
        self.announce_event(Kind.UPDATED if objKept.dicBefore else Kind.NOTE, strTitle, strWhen, Level.GOOD)
        self.objBus.publish(SettingsChanged())
        self.objBus.publish(ArrivalChanged())
        return f"{strTitle}. {strWhen}".strip()

    def _mod_arrived(self, pthFile: Path) -> None:
        """Puts a downloaded mod in the server, where it loads at the next start."""
        if self.objLayout is None:
            raise DownloadError("There is no server to put the mod in. The file is kept.")
        try:
            self._put_mod(pthFile, Origin(pthFile.stem))
        except ValueError as excError:
            raise DownloadError(f"{excError} The file is kept.") from excError

    def fetch_mod(
        self, objFile: ModFile, objFrom: Origin, *, strReplaces: str = "", tupNeeds: tuple[Addon, ...] = ()
    ) -> Task:
        """Downloads a mod and puts it in the server, together with the loaders it needs."""

        def work(objTask: Task) -> None:
            """The job itself."""
            self._need()
            strEnding = PurePosixPath(urlsplit(objFile.strAddress).path).suffix.lower()
            with tempfile.TemporaryDirectory(prefix="xkpal-") as strTemporary:
                pthFile = download(
                    objFile.strAddress,
                    Path(strTemporary) / f"mod{strEnding if strEnding in ENDINGS else '.zip'}",
                    objTask,
                    intSize=objFile.intSize,
                    intLimit=2 * 1024**3,
                    strName=objFrom.strName,
                )
                self._renew(pthFile, objFrom, strReplaces, objTask, tupNeeds)

        return self._begin(f"Getting {objFrom.strName}", None, work)

    def renew_mod(
        self, pthFile: Path, objFrom: Origin, strReplaces: str, tupNeeds: tuple[Addon, ...] = (), *, blnOurs: bool = False
    ) -> Task:
        """Puts a file that is on this computer already in the server, or in the place of the old version.

        ``blnOurs`` is for a file that only lies there for this. It is deleted afterwards, with the folder around it.
        """

        def work(objTask: Task) -> None:
            """The job itself."""
            try:
                if self.fncCheckOwn is not None:
                    self.fncCheckOwn(pthFile)
                self._renew(pthFile, objFrom, strReplaces, objTask, tupNeeds)
            finally:
                if blnOurs:
                    shutil.rmtree(pthFile.parent, ignore_errors=True)

        strDoing = "Updating" if strReplaces else "Installing"
        return self._begin(f"{strDoing} {objFrom.strName}", None, work)

    def _renew(
        self, pthFile: Path, objFrom: Origin, strReplaces: str, objTask: Task, tupNeeds: tuple[Addon, ...] = ()
    ) -> None:
        """Puts a mod in place inside a job. For a new version, or with a new loader, the server restarts once."""
        if tupNeeds and not strReplaces:
            self._put_addons(objTask, tupNeeds, lambda: self._put_mod(pthFile, objFrom))
            return
        if strReplaces:
            self._try_mod(pthFile, objFrom, strReplaces, objTask)
        objTask.update(f"Installing {objFrom.strName}", blnCanCancel=False)
        objPause = None
        if strReplaces and self._uses_files():
            objPause = self._pause(objTask, f"Server restarting to update {objFrom.strName}", blnStartAnyway=True)
        try:
            self._put_mod(pthFile, objFrom, strReplaces, objPause)
        except Lacking as excLacking:
            # Its page did not tell that it needs a loader. That one comes along now, unless somebody would be thrown out.
            lstNeeds = [objAddon for objAddon in LOADERS if objAddon.strId in excLacking.tupNeeds]
            objMetrics = self.objSnapshot.objMetrics
            blnFits = all(objAddon.fits(self._need()[0].blnWindows) for objAddon in lstNeeds)
            if strReplaces or not blnFits or (self._uses_files() and objMetrics is not None and objMetrics.intPlayers):
                raise
            self._put_addons(objTask, tuple(lstNeeds), lambda: self._put_mod(pthFile, objFrom))

    def shown_mods(self) -> list[Shown]:
        """The mods as people think of them: everything that came in one file is one mod."""
        objLayout = self._need()[0]
        return gather(objLayout, mods.list_mods(objLayout), self.objMods)

    def undo_mod(self, objKept: Kept) -> Task:
        """Puts the version from before the last update of a mod back."""

        def work(objTask: Task) -> None:
            """The job itself."""
            with self._pause(objTask, f"Server restarting without the update of {objKept.strName}", blnStartAnyway=True):
                objBack = self.objMods.go_back(self._need()[0], objKept)
            self.announce_event(Kind.NOTE, f"{objBack.strName} {objBack.strVersion} was restored".replace("  ", " "))
            self.objBus.publish(SettingsChanged())

        return self._begin(f"Going back to the older {objKept.strName}", None, work)

    def switch_mod(self, objShown: Shown, blnOn: bool) -> None:
        """Turns everything that belongs to one mod on or off."""
        for objMod in objShown.tupMods:
            if objMod.can_switch and objMod.blnEnabled != blnOn:
                mods.switch(self._need()[0], objMod, blnOn)

    def keep_set(self, strName: str) -> None:
        """Remembers which mods are on now, under a name."""
        lstOn = [objShown.strMark for objShown in self.shown_mods() if objShown.can_switch and objShown.on]
        self.settings.objModStore.dicSets[strName] = lstOn
        self.save_settings()

    def use_set(self, strName: str) -> str:
        """Turns on what is in a set, and everything else off. Says how many were switched and what is not there."""
        if self._uses_files():
            raise ValueError("Stop the server first. It is using its mods.")
        setWanted, intMany = set(self.settings.objModStore.dicSets[strName]), 0
        for objShown in self.shown_mods():
            blnOn = objShown.strMark in setWanted
            setWanted.discard(objShown.strMark)
            if objShown.can_switch and objShown.on != blnOn:
                self.switch_mod(objShown, blnOn)
                intMany += 1
        strMany, intGone = text.count(intMany, "mod"), len(setWanted)
        self.announce_event(Kind.NOTE, f"Mods: {strName}", f"{strMany} switched.")
        return f"{strMany} switched. Not installed any more: {intGone}." if intGone else f"{strMany} switched."

    def remove_mod(self, objMod: mods.Mod) -> str:
        """Takes a mod out of the server, with everything that came with it. Returns the name of what went."""
        if self._uses_files():
            raise ValueError("Stop the server first. It is using its mods.")
        return self._take_out(objMod)

    def uninstall_mod(self, objMod: mods.Mod) -> Task:
        """Takes a mod out as a job. A running server restarts without it."""
        objKept = self.objMods.holder(self._need()[0], objMod.pthLocation)
        strName = objKept.strName if objKept is not None else objMod.strName

        def work(objTask: Task) -> None:
            """The job itself."""
            with self._pause(objTask, f"Server restarting without {strName}", blnStartAnyway=True):
                self._take_out(objMod)

        return self._begin(f"Uninstalling {strName}", None, work)

    def _take_out(self, objMod: mods.Mod) -> str:
        """Deletes the files of a mod that nothing uses now."""
        objLayout = self._need()[0]
        objKept = self.objMods.holder(objLayout, objMod.pthLocation)
        if objKept is not None:
            self.objMods.take_out(objLayout, objKept)
        else:
            mods.remove(objLayout, objMod)
        strName = objKept.strName if objKept is not None else objMod.strName
        self.announce_event(Kind.NOTE, f"{strName} was removed")
        self.objBus.publish(SettingsChanged())
        self.objBus.publish(ArrivalChanged())
        return strName

    def remove_addon(self, objAddon: Addon) -> Task:
        """Takes an add-on out again. A running server restarts without it."""

        def work(objTask: Task) -> None:
            """The job itself."""
            if objAddon is SAVE_TOOLS:
                self.objAddons.remove(objAddon, None)
            else:
                with self._pause(objTask, f"Server restarting without {objAddon.strName}", blnStartAnyway=True):
                    self.objAddons.remove(objAddon, self.objLayout)
            self.announce_event(Kind.NOTE, f"{objAddon.strName} removed", "Its settings and logs were left in place.")
            self.objBus.publish(SettingsChanged())

        return self._begin(f"Removing {objAddon.strName}", None, work)
