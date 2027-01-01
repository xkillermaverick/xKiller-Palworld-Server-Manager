"""One place for every new version: the server, its add-ons, this app, Python and the packages the app uses."""

from __future__ import annotations

import functools
import subprocess
from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPlainTextEdit, QVBoxLayout, QWidget

from ... import APP_NAME, __version__, start
from ...core import addons, pieces, runtimes, text
from ...core.hosting import backends, makers
from ...core.language import shown
from ...core.layout import LINUX, WINDOWS
from ...core.paths import is_finished, profiles
from ...core.tasks import Task
from ..closed import Closed
from ..folds import FeatureForm
from ..forms import Form
from ..links import go
from ..olderversions import OlderVersions
from ..renewing import install
from ..widgets import EDGE, Ask, Group, Page, Pane, Panes, Tile, button, label

if TYPE_CHECKING:
    from ..window import Window

TABS = ("In use", "Palworld versions")

_PROGRAM_ICONS = {**dict.fromkeys(makers.DOORS, "globe"), backends.MARIADB: "database"}


class Row(QWidget):
    """One thing that can be updated: what is here, what is new, and the button for it."""

    def __init__(self, strName: str, strIcon: str, strShade: str) -> None:
        """Starts a row without a button. show_for fills it."""
        super().__init__()
        self._fncAction: Callable[[], object] | None = None
        self._fncMore: Callable[[], object] | None = None
        layAcross = QHBoxLayout(self)
        layAcross.setContentsMargins(*EDGE)
        layAcross.setSpacing(14)
        layAcross.addWidget(Tile(strIcon, strShade))
        layWords = QVBoxLayout()
        layWords.setSpacing(1)
        layWords.addWidget(label(strName, "name"))
        self.lblState = label("", "soft")
        layWords.addWidget(self.lblState)
        layAcross.addLayout(layWords, 1)
        self.btnMore = button("", self._more)
        self.btnMore.setAccessibleDescription(shown(strName))
        self.btnMore.hide()
        layAcross.addWidget(self.btnMore)
        self.btnAct = button("", self._act)
        self.btnAct.setAccessibleDescription(shown(strName))
        layAcross.addWidget(self.btnAct)

    def show_for(self, strWords: str, strAction: str = "", fncAction: Callable[[], object] | None = None) -> None:
        """Shows the state, and a button only when there is something to do."""
        strShown = shown(strWords).strip()
        # One short sentence is a value and gets no full stop. Two are read as a text.
        if ". " not in strShown and "。" not in strShown[:-1]:
            strShown = strShown.rstrip(".。")
        self.lblState.setText(strShown)
        self._fncAction = fncAction
        self.btnAct.setVisible(fncAction is not None)
        self.btnAct.setText(shown(strAction))

    def offer_more(self, strAction: str, fncAction: Callable[[], object] | None) -> None:
        """Shows a second button beside the first one, or takes it away."""
        self._fncMore = fncAction
        self.btnMore.setVisible(fncAction is not None)
        self.btnMore.setText(shown(strAction))

    def _more(self) -> None:
        """Does what the second button says."""
        if self._fncMore is not None:
            self._fncMore()

    def _act(self) -> None:
        """Does what the button says."""
        if self._fncAction is not None:
            self._fncAction()


def tell_python(wgtParent: QWidget, strWords: str) -> None:
    """Says that the app went back to its built-in Python, and why."""
    objDialog = Ask(wgtParent, "The built-in Python is used", strWords, "OK")
    objDialog.btnBack.hide()
    objDialog.exec()


class Updates(Page):
    """The page with every version that is in use."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Updates")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.pnlOlder: OlderVersions | None = None
        self.wgtNoTrial: Closed | None = None
        self._objTask: Task | None = None
        if self.objEngine.distant:
            wgtPane = Pane()
            self._in_use(wgtPane)
            self.layBody.addWidget(wgtPane, 1)
        else:
            self.wgtTabs = self.add_tabs(TABS)
            self.layBody.addWidget(Panes(self.wgtTabs, (self._in_use, self._older)), 1)
            self.wgtTabs.sigChosen.connect(lambda _intIndex: self.refresh())

    def show_detail(self, strName: str) -> None:
        """Opens the tab with this name."""
        if not self.objEngine.distant:
            self.wgtTabs.pick(TABS.index(strName) if strName in TABS else 0)

    def _older(self, wgtPane: Pane) -> None:
        """The tab with older versions of the server."""
        self.pnlOlder = OlderVersions(self.frmWindow)
        wgtPane.layColumn.addWidget(self.pnlOlder)

    def _in_use(self, wgtPane: Pane) -> None:
        """The tab with every version in use, and when to look for new ones."""
        wgtPane.layColumn.setSpacing(26)
        self.btnCheck = button("Check now", self._check)
        pnlAll = Group("Versions", wgtSide=self.btnCheck)
        blnHere = not self.objEngine.distant
        if blnHere:
            self.wgtServer = Row("Palworld server", "server", "orange")
            pnlAll.add(self.wgtServer)
            self.dicAddons = {
                objAddon.strId: Row(objAddon.strName, "shield" if objAddon is addons.PALDEFENDER else "puzzle", "teal")
                for objAddon in addons.ALL
            }
            for wgtItem in self.dicAddons.values():
                pnlAll.add(wgtItem)
            self.wgtMods = Row("Mods", "puzzle", "pink")
            pnlAll.add(self.wgtMods)
            self.objBridge.sigMods.connect(self._show_mods)
        # Microsoft's parts for the server exist on Windows only.
        self.dicRuntimes = {
            objRuntime: Row(objRuntime.strName, "app-window", "indigo") for objRuntime in runtimes.ALL if WINDOWS and blnHere
        }
        for wgtItem in self.dicRuntimes.values():
            pnlAll.add(wgtItem)
        # What gives the websites their addresses on the internet, their PHP and their database.
        self.dicPrograms = {
            objProgram: Row(objProgram.strName, _PROGRAM_ICONS.get(objProgram, "code"), "green")
            for objProgram in backends.ALL
            if blnHere
        }
        for wgtItem in self.dicPrograms.values():
            pnlAll.add(wgtItem)
        self.wgtApp = Row(APP_NAME, "house", "blue")
        self.wgtPython = Row("Python", "square-terminal", "yellow")
        self.wgtPieces = Row("Packages", "package", "purple")
        for wgtItem in (self.wgtApp, self.wgtPython, self.wgtPieces):
            pnlAll.add(wgtItem)
        wgtPane.layColumn.addWidget(pnlAll)
        # Close together, so what is off reads as one short list.
        self.layChoices = QVBoxLayout()
        self.layChoices.setSpacing(10)
        wgtPane.layColumn.addLayout(self.layChoices)
        if blnHere:
            self._server_choices()
            self._choices("addon_updates").switch(
                "Install automatically",
                "Only when nobody is playing.",
                self.objEngine.settings.objAddonUpdate,
                "blnInstall",
            )
        self._choices("app_updates")
        pnlPieces = self._choices("piece_updates")
        pnlPieces.switch(
            "Update packages automatically",
            "They are used from the next time the app opens.",
            self.objEngine.settings.objPieceUpdate,
            "blnInstall",
        )
        if is_finished():
            pnlPieces.choice(
                "Python",
                "Automatic uses a newer one from this computer. It is always tested first.",
                self.objEngine.settings.objPieceUpdate,
                "strPython",
                [("newest", "Automatic"), ("computer", "Installed on this computer"), ("own", "Built-in")],
                self._choose_python,
            )

    def _choices(self, strFeatureId: str) -> Form:
        """Starts the group of one kind of update, with its switch."""
        pnlForm = FeatureForm(self.objBridge, strFeatureId, self._again)
        self.layChoices.addWidget(pnlForm)
        return pnlForm.pnlInside

    def _server_choices(self) -> None:
        """When to look for a new version of the server, and what to do with it."""
        pnlForm, objOptions = self._choices("server_updates"), self.objEngine.settings.objServerUpdate
        pnlForm.switch(
            "Install automatically",
            "Off means you are asked first.",
            objOptions,
            "blnInstall",
        )
        pnlForm.switch(
            "Check before each start",
            "A new version is installed right before the server starts.",
            objOptions,
            "blnAtStart",
        )
        if self.objEngine.can_try:
            pnlForm.switch(
                "Test first",
                "On a copy, with your world and mods. A version that fails is not installed.",
                objOptions,
                "blnTryFirst",
            )
            self.wgtNoTrial = Closed(self.objBridge, "tool.trial")
            pnlForm.add(self.wgtNoTrial, blnJoined=True)
        if self.objEngine.objPaths.strProfile or profiles():
            pnlForm.switch(
                "Download once for every server here",
                "The others copy it from the first one, and Steam checks it.",
                objOptions,
                "blnFromHere",
            )
        pnlForm.number("Check every", "", objOptions, "dblCheckHours", "hours")
        pnlForm.number("Warn players", "", objOptions, "intWarnMinutes", "minutes before", strZero="No warning")
        pnlForm.switch(
            "Update PalDefender too",
            "A new Palworld usually needs a new PalDefender.",
            objOptions,
            "blnGuardToo",
        )

    def _again(self, _blnOn: bool) -> None:
        """A kind of update was turned on or off."""
        self.refresh()

    # What the rows say

    def refresh(self) -> None:
        """Brings every row up to date."""
        if self.pnlOlder is not None and self.wgtTabs.current == 1:
            self.pnlOlder.refresh()
            return
        if not self.objEngine.distant:
            self._show_server()
            self._show_addons()
            self._show_mods()
            self._show_runtimes()
            self._show_programs()
        if self.wgtNoTrial is not None:
            self.wgtNoTrial.refresh()
        self._show_app()
        self._show_python()
        self._show_pieces()

    @staticmethod
    def _checked(objRuntime) -> str:
        """Says that there is nothing newer, and when that was looked up. The switches below show what is off."""
        if objRuntime is None:
            return ""
        if objRuntime.dblCheckedAt:
            return f"This is the newest one. Checked {text.when(objRuntime.dblCheckedAt)}."
        return getattr(objRuntime, "strProblem", "") or "Not checked yet."

    def _show_server(self) -> None:
        """Shows the build of the server."""
        objLayout, objUpdates = self.objEngine.objLayout, self.objEngine.objFeatures.get("server_updates")
        self.wgtServer.offer_more("", None)
        strBuild = objLayout.installed_build() if objLayout is not None and objLayout.installed else ""
        if objLayout is None or not objLayout.installed:
            self.wgtServer.show_for("Not installed.", "Server setup", lambda: self.frmWindow.open("server"))
            return
        objInfo = self.frmWindow.objLatest.objInfo
        lstKnown = [f"Version {objInfo.strVersion.lstrip('v')}"] if objInfo else []
        lstKnown += [f"build {strBuild}" if lstKnown else f"Build {strBuild}"] if strBuild else []
        strHave = f"{', '.join(lstKnown)}." if lstKnown else "Its version shows here when the server runs."
        if objUpdates is not None and objUpdates.available and self.objEngine.settings.objServerUpdate.blnStay:
            self.wgtServer.show_for(
                f"{strHave} Build {objUpdates.available} is out. You stay on this one.",
                "Change",
                lambda: self.show_detail(TABS[1]),
            )
        elif objUpdates is not None and objUpdates.available:
            strNew, objVerdict = (
                f"{strHave} Build {objUpdates.available} is out.",
                self.objEngine.verdict_on(objUpdates.available),
            )
            if objVerdict is None:
                self.wgtServer.show_for(strNew, "Update", self._update_server)
            elif objVerdict.blnGood:
                self.wgtServer.show_for(f"{strNew} It passed the test.", "Update", self._update_server)
            else:
                self.wgtServer.show_for(f"{strNew} {objVerdict.words}", "Update anyway", self._update_anyway)
            blnOffer = objVerdict is None and self.objEngine.can_try and not self.objEngine.busy
            self.wgtServer.offer_more("Test", self._test if blnOffer else None)
        else:
            self.wgtServer.show_for(f"{strHave} {self._checked(objUpdates)}")

    def _show_addons(self) -> None:
        """Shows the add-ons that are installed, and leaves the others out."""
        objUpdates = self.objEngine.objFeatures.get("addon_updates")
        dicNewer = {objAddon.strId: strNewest for objAddon, strNewest in objUpdates.newer()} if objUpdates else {}
        for objAddon in addons.ALL:
            wgtItem = self.dicAddons[objAddon.strId]
            strHave = self.objEngine.objAddons.version(objAddon, self.objEngine.objLayout)
            wgtItem.setVisible(bool(strHave))
            strFailed = self.objEngine.objAddons.failed_version(objAddon)
            if objAddon.strId in dicNewer:
                strWords = f"Version {strHave}. Version {dicNewer[objAddon.strId]} is out."
                wgtItem.show_for(strWords, "Update", lambda objAddon=objAddon: self._update_addon(objAddon))
            elif strFailed:
                wgtItem.show_for(f"Version {strHave}. The server did not run with {strFailed}, so it stays on this one.")
            else:
                wgtItem.show_for(f"Version {strHave}. {self._checked(objUpdates)}")

    def _show_mods(self) -> None:
        """Shows how many mods came from a website and which of them have a newer version."""
        objStore = self.objEngine.objFeatures.get("mod_store")
        intKept = len(objStore.kept()) if objStore is not None else 0
        self.wgtMods.setVisible(bool(intKept))
        if objStore is None or not intKept:
            return
        strHave = f"{text.count(intKept, 'mod')} from a website."
        lstNewer = objStore.newer()
        if lstNewer:
            strNew = ", ".join(f"{objKept.strName} {objFile.strVersion}".strip() for objKept, objFile in lstNewer)
            self.wgtMods.show_for(f"{strHave} New: {strNew}.", "Show", lambda: self.frmWindow.open("mods:Installed"))
        elif objStore.dblCheckedAt and not objStore.strProblem:
            self.wgtMods.show_for(f"{strHave} Nothing newer. Checked {text.when(objStore.dblCheckedAt)}.")
        else:
            self.wgtMods.show_for(f"{strHave} {objStore.strProblem or 'Not checked yet.'}")

    def _show_runtimes(self) -> None:
        """Shows Microsoft's parts for the server. The one that is not really needed shows only while it is missing."""
        objUpdates, objLayout = self.objEngine.objFeatures.get("piece_updates"), self.objEngine.objLayout
        for objRuntime, wgtItem in self.dicRuntimes.items():
            tupHave, blnMissing = runtimes.version_here(objRuntime), runtimes.missing(objRuntime, objLayout)
            tupNewest = objUpdates.tupVisual if objUpdates is not None and objRuntime is runtimes.VISUAL else ()
            fncAdd = functools.partial(self._add_runtime, objRuntime)
            wgtItem.setVisible(blnMissing or objRuntime is runtimes.VISUAL)
            if not tupHave:
                blnNeeded = objRuntime is runtimes.VISUAL
                strWhy = "The server cannot start without it." if blnNeeded else "Palworld uses it to report a crash."
                wgtItem.show_for(f"Not installed. {strWhy}", "Install", fncAdd)
            elif blnMissing:
                wgtItem.show_for(f"Version {runtimes.said(tupHave)}. The server needs a newer one.", "Update", fncAdd)
            elif tupNewest > tupHave:
                strWords = f"Version {runtimes.said(tupHave)}. Version {runtimes.said(tupNewest)} is out."
                wgtItem.show_for(strWords, "Update", fncAdd)
            else:
                wgtItem.show_for(f"Version {runtimes.said(tupHave)}. {self._checked(objUpdates)}")

    def _part_of(self, objProgram: makers.Program):
        """The feature that looks after a program: the control panel or the other websites, when it is on."""
        objSite, objOthers = (self.objEngine.objFeatures.get(strOne) for strOne in ("site", "websites"))
        return (objSite or objOthers) if objProgram in makers.DOORS else objOthers

    def _show_programs(self) -> None:
        """Shows the programs behind the websites, once they are installed."""
        objUpdates = self.objEngine.objFeatures.get("piece_updates")
        for objProgram, wgtItem in self.dicPrograms.items():
            objPart = self._part_of(objProgram)
            strHave = objPart.objKit.version(objProgram) if objPart is not None else ""
            wgtItem.setVisible(bool(strHave))
            if not strHave:
                continue
            strNewest = objPart.objKit.newer(objProgram)
            blnSpare = objProgram not in makers.DOORS and not objPart.in_use(objProgram)
            fncRemove = functools.partial(self._remove_program, objProgram)
            wgtItem.offer_more("Remove", fncRemove if blnSpare and self._objTask is None else None)
            if self._objTask is not None:
                wgtItem.show_for(f"Version {strHave}. {self._objTask.strDetail if strNewest else ''}")
            elif strNewest:
                fncUpdate = functools.partial(self._update_program, objProgram)
                wgtItem.show_for(f"Version {strHave}. Version {strNewest} is out.", "Update", fncUpdate)
            elif (strGone := objPart.objKit.dicGone.get(objProgram.strId)) and objProgram is backends.MARIADB:
                # Only the database has one line to go to. The app copies everything before that.
                fncUpdate = functools.partial(self._update_program, objProgram, "")
                wgtItem.show_for(f"Version {strHave}. {strGone}", "Update", fncUpdate)
            elif strGone:
                strPlace = "remote:Address" if self.objEngine.objFeatures.get("site") else "remote:Other websites"
                wgtItem.show_for(
                    f"Version {strHave}. {strGone}", "Choose", lambda strPlace=strPlace: self.frmWindow.open(strPlace)
                )
            elif blnSpare:
                wgtItem.show_for(f"Version {strHave}. No website uses it.")
            else:
                wgtItem.show_for(f"Version {strHave}. {self._checked(objUpdates)}")

    def _show_app(self) -> None:
        """Shows the version of this app."""
        objUpdates, strHave = self.objEngine.objFeatures.get("app_updates"), f"Version {__version__}."
        if objUpdates is not None and objUpdates.objRelease is not None:
            objRelease = objUpdates.objRelease
            self.wgtApp.show_for(
                f"{strHave} Version {objRelease.strVersion} is out.", "What's new", lambda: self._offer(objRelease)
            )
            self.wgtApp.btnAct.setEnabled(not self.frmWindow.blnUpdating)
        else:
            self.wgtApp.show_for(f"{strHave} {self._checked(objUpdates)}")

    def _show_python(self) -> None:
        """Shows the version of Python, and helps with a newer one where that is possible."""
        import platform

        strHave = f"Version {platform.python_version()}."
        objUpdates = self.objEngine.objFeatures.get("piece_updates")
        if is_finished():
            self.wgtPython.show_for(f"{strHave} {self._about_python()}")
        elif objUpdates is not None and objUpdates.strPython:
            strNewest = objUpdates.strPython
            strWords = f"{strHave} Version {strNewest} is out."
            if pieces.python_command(strNewest):
                self.wgtPython.show_for(strWords, "Update", lambda: self._update_python(strNewest))
            elif LINUX:
                self.wgtPython.show_for(f"{strWords} Your Linux brings it with its own updates.")
            else:
                self.wgtPython.show_for(strWords, "Get", lambda: go(pieces.PYTHON_PAGE))
        else:
            self.wgtPython.show_for(f"{strHave} {self._checked(objUpdates)}")

    @staticmethod
    def _about_python() -> str:
        """Where the Python of the finished program comes from, and why a newer one is not used."""
        if start.other_in_use():
            return "It is from this computer, and passed the test."
        objOther = start.read_other()
        if objOther is not None and objOther.strWhy:
            return f"It is part of this app. Version {objOther.strVersion} on this computer had an error."
        return "It is part of this app."

    def _choose_python(self, _strHow: str) -> None:
        """Tests the chosen Python right away, and says how that went."""

        def told(tupSaid: tuple[bool, str]) -> None:
            """A good end is said in passing. A bad one waits until it was read."""
            blnGood, strWords = tupSaid
            if blnGood and strWords:
                self.frmWindow.say(strWords, "good")
            elif strWords:
                tell_python(self.frmWindow, strWords)
            self.refresh()

        if objUpdates := self.objEngine.objFeatures.get("piece_updates"):
            self.objBridge.run(objUpdates.try_python, told)

    def _show_pieces(self) -> None:
        """Shows the packages the app asks for, how many more those need, and what is new. Pointing at it lists all."""
        objUpdates = self.objEngine.objFeatures.get("piece_updates")
        lstPieces = (objUpdates.lstPieces if objUpdates else []) or pieces.installed()
        lstMain = [f"{objPiece.strName} {objPiece.strHave}" for objPiece in lstPieces if objPiece.blnMain]
        intMore = len(lstPieces) - len(lstMain)
        strAll = ", ".join(lstMain) + (f" and {intMore} more" if intMore else "")
        self.wgtPieces.setToolTip(shown("\n".join(f"{objPiece.strName} {objPiece.strHave}" for objPiece in lstPieces)))
        lstNewer = objUpdates.newer if objUpdates else []
        if objUpdates is not None and objUpdates.strBusy:
            self.wgtPieces.show_for(f"{objUpdates.strBusy}.")
        elif pieces.waiting():
            strWords = "Newer packages were tried out and are ready. They are used from the next start on."
            self.wgtPieces.show_for(strWords, "Restart app", self._restart)
        elif lstNewer:
            strNew = ", ".join(f"{objPiece.strName} {objPiece.strNewest}" for objPiece in lstNewer)
            if pieces.refused(lstNewer):
                self.wgtPieces.show_for(f"{strAll}. The app did not work with {strNew}, so it waits for the next version.")
            elif not pieces.can_prepare():
                strLine = "python -m pip install --upgrade --editable ."
                self.wgtPieces.show_for(
                    f"{strAll}. New: {strNew}. You set this copy up by hand, so update it with: {strLine}",
                    "Copy command",
                    lambda: QGuiApplication.clipboard().setText(strLine),
                )
            else:
                self.wgtPieces.show_for(f"{strAll}. New: {strNew}.", "Update", self._update_pieces)
        else:
            self.wgtPieces.show_for(f"{strAll}. {self._checked(objUpdates)}")

    # What the buttons do

    def _check(self) -> None:
        """Looks for new versions of everything that is turned on."""
        dicChecks = {
            strId: getattr(objRuntime, "check_now", None) or objRuntime.check
            for strId in ("server_updates", "addon_updates", "mod_store", "app_updates", "piece_updates")
            if (objRuntime := self.objEngine.objFeatures.get(strId)) is not None
        }
        if not dicChecks:
            self.frmWindow.say("Turn on at least one update below first.")
            return
        self.btnCheck.setEnabled(False)
        self.btnCheck.setText(shown("Checking"))

        def work() -> None:
            """Asks everyone, one after the other. The website also says what is free, and if this install may go on."""
            self.objEngine.objWebsite.ask_now()
            for fncCheck in dicChecks.values():
                fncCheck()

        def ended() -> None:
            """Every answer is in."""
            self.btnCheck.setEnabled(True)
            self.btnCheck.setText(shown("Check now"))
            self.refresh()

        self.objBridge.run(work, fncEnded=ended)

    def _update_server(self) -> None:
        """Installs the new server, after asking when people are playing."""
        intOnline = self.frmWindow.objLatest.here
        intMinutes = self.objEngine.settings.objServerUpdate.intWarnMinutes
        if intOnline and not Ask.sure(
            self.frmWindow,
            "Update the server now?",
            f"{text.count(intOnline, 'player')} online. They get a warning {text.count(intMinutes, 'minute')} before it stops.",
            "Update",
        ):
            return
        self.objBridge.attempt(lambda: self.objEngine.install_server(intSeconds=intMinutes * 60 if intOnline else 0))

    def _test(self) -> None:
        """Tries the new version on a copy."""
        self.objBridge.attempt(self.objEngine.try_update)

    def _update_anyway(self) -> None:
        """Installs a version that failed its test."""
        blnRunning = self.frmWindow.objLatest.running
        if Ask.sure(
            self.frmWindow,
            "Update anyway?",
            "The world is backed up first.",
            "Update anyway",
        ):
            self.objBridge.attempt(lambda: self.objEngine.install_server(intSeconds=60 if blnRunning else 0, blnTry=False))

    def _update_addon(self, objAddon: addons.Addon) -> None:
        """Installs the new version of an add-on, after asking when the server has to restart."""
        blnRestart = objAddon is not addons.SAVE_TOOLS and self.frmWindow.objLatest.running
        if blnRestart and not Ask.sure(
            self.frmWindow,
            f"Update {objAddon.strName}?",
            "The server restarts for it.",
            "Update",
        ):
            return
        self.objBridge.attempt(lambda: self.objEngine.install_addon(objAddon))

    def _add_runtime(self, objRuntime: runtimes.Runtime) -> None:
        """Installs one of Microsoft's parts, after asking when the server has to restart."""
        blnRestart = self.frmWindow.objLatest.running
        if blnRestart and not Ask.sure(
            self.frmWindow, f"Update {objRuntime.strName}?", "The server restarts for it.", "Update"
        ):
            return
        self.objBridge.attempt(lambda: self.objEngine.add_runtime(objRuntime, intSeconds=60 if blnRestart else 0))

    def _update_program(self, objProgram: makers.Program, strLine: str | None = None) -> None:
        """Gets the newest version of one of these programs. What uses it is away for a few seconds."""
        objPart = self._part_of(objProgram)
        if objPart is None or self._objTask is not None:
            return
        objTask = self._objTask = Task("Updating")

        def ended() -> None:
            """Shows the new version."""
            self._objTask = None
            self.refresh()

        self.refresh()
        self.objBridge.run(lambda: objPart.update_program(objProgram, objTask, strLine), fncEnded=ended)

    def _remove_program(self, objProgram: makers.Program) -> None:
        """Takes a program away that no website uses any more. The databases stay in their own folder."""
        objPart = self._part_of(objProgram)
        if objPart is not None:
            self.objBridge.run(lambda: objPart.remove_program(objProgram), fncEnded=self.refresh)

    def _update_pieces(self) -> None:
        """Gets the newest packages ready."""
        objUpdates = self.objEngine.objFeatures.get("piece_updates")
        if objUpdates is not None:
            objUpdates.strBusy = "Downloading"
            self.refresh()
            self.objBridge.run(objUpdates.get_ready, fncEnded=self.refresh)

    def _update_python(self, strVersion: str) -> None:
        """Lets the system's own installer bring a newer Python."""
        lstCommand = pieces.python_command(strVersion)
        if not Ask.sure(
            self.frmWindow,
            f"Get Python {strVersion}?",
            "The app closes for a few minutes. Your server keeps running.",
            "Close and update",
        ):
            return
        self.frmWindow.save_now()
        subprocess.Popen(lstCommand, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0), close_fds=True)
        if "Launcher.cmd" in " ".join(lstCommand):
            QApplication.quit()

    def _restart(self) -> None:
        """Closes the app and opens it again with the new packages."""
        self.frmWindow.save_now()
        pieces.restart(self.objEngine.objPaths.strProfile)
        QApplication.quit()

    # A new version of this app

    def _offer(self, objRelease) -> None:
        """Shows the notes of a new version and asks before anything is installed."""
        from ...core.parts import updater

        blnItself = updater.can_self_install(objRelease)
        frmDialog = Ask(
            self.frmWindow,
            f"Version {objRelease.strVersion} is out",
            "Your server keeps running while the app updates." if blnItself else "Get it from the download page.",
            "Update" if blnItself else "Open download page",
        )
        txtNotes = QPlainTextEdit(objRelease.strNotes or "No notes were written for this version.")
        txtNotes.setReadOnly(True)
        txtNotes.setMinimumSize(520, 260)
        txtNotes.setAccessibleName(shown("What's new"))
        frmDialog.layFields.addWidget(txtNotes)
        frmDialog.btnBack.setText(shown("Not now"))
        if not frmDialog.exec():
            return
        if not blnItself:
            go(updater.RELEASES)
            return
        install(self.frmWindow, objRelease)


create = Updates
