"""The tab about attacks: what is protected, what stands open, what changed, and what the watch looks at."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QWidget

from ..core import text
from ..core.events import Event, Kind
from ..core.language import shown
from ..core.parts.watch import app_programs
from ..core.scanners import virustotal
from ..core.watching import areas, openings
from ..core.watching.areas import AREAS, Area
from ..core.watching.belongings import Belongings, Doubt
from ..core.watching.programs import CHANGED, GONE, NEW, PARTLY, Change, Programs
from .forms import FeatureForm, Lines
from .noticed import Noticed
from .widgets import Empty, Group, Line, Pane, button, label, row

if TYPE_CHECKING:
    from .window import Window

FEATURE = "protection_watch"
_WHAT = {CHANGED: "Changed", NEW: "New", GONE: "Gone"}


class Watching(Pane):
    """What looks like an attack or a break-in. The app only tells, and what happens is up to the user."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the tab."""
        super().__init__()
        self.layColumn.setSpacing(26)
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.pnlDoubts = Group(
            "Was this you?",
            "Neither Steam nor this app did it. If it was you, an admin or a mod, say that it is fine.",
            button("All of it is fine", self._all_fine),
        )
        self.layColumn.addWidget(self.pnlDoubts)
        self.pnlOpen = Group("Open doors", "Settings that make it easier for a stranger to get in.")
        self.layColumn.addWidget(self.pnlOpen)
        self.btnAll = button("Turn everything on", self._protect_all)
        self.pnlAreas = Group(
            "What is protected", "The app tells you when something is odd. It never stops the server.", self.btnAll
        )
        self.layColumn.addWidget(self.pnlAreas)
        self.pnlForm = self._new_form()
        self.layColumn.addWidget(self.pnlForm)
        self.pnlNoticed = Noticed(frmWindow, FEATURE, self._belongs, "Nothing looked like an attack.")
        self.layColumn.addWidget(self.pnlNoticed)
        self._varOpen: object = None
        self._varDoubts: object = None
        self._varAreas: object = None

    @staticmethod
    def _belongs(objEvent: Event) -> bool:
        """Says if an event is about an attack."""
        return objEvent.strKind == Kind.WATCH

    @property
    def objWatch(self) -> Any:
        """The running feature, or None while it is off."""
        return self.objEngine.objFeatures.get(FEATURE)

    @property
    def objPrograms(self) -> Programs:
        """The list of program files, also while the watch is off."""
        return self.objWatch.objPrograms if self.objWatch is not None else Programs(self.objEngine.objPaths.watched)

    @property
    def objAppPrograms(self) -> Programs:
        """The list of this app's own program files, also while the watch is off."""
        return self.objWatch.objAppPrograms if self.objWatch is not None else app_programs(self.objEngine)

    @property
    def objBelongings(self) -> Belongings:
        """What is known about settings, world and backups, also while the watch is off."""
        return self.objWatch.objBelongings if self.objWatch is not None else Belongings(self.objEngine.objPaths.belongings)

    def _new_form(self) -> FeatureForm:
        """The switch of the watch with everything it looks at. It is made again when something else changed a choice."""
        pnlForm = FeatureForm(self.objBridge, FEATURE)
        self._choices(pnlForm)
        pnlForm.setVisible(not self.objEngine.distant)
        return pnlForm

    def _choices(self, pnlForm: FeatureForm) -> None:
        """What the watch looks at."""
        objChoice, pnlInside = self.objEngine.settings.objWatch, pnlForm.pnlInside
        pnlInside.switch(
            "Guessed passwords",
            "Somebody who tries many admin passwords at the REST or RCON port.",
            objChoice,
            "blnGuesses",
        )
        pnlInside.number("Tell me after", "Wrong passwords within 5 minutes.", objChoice, "intWrong", "wrong passwords")
        pnlInside.switch(
            "Strangers at the control ports",
            "Connections from the internet to REST or RCON. Players never use these.",
            objChoice,
            "blnStrangers",
        )
        pnlInside.switch(
            "Floods",
            "Far more traffic than your players send, or one address with very many connections.",
            objChoice,
            "blnFloods",
        )
        pnlInside.switch(
            "Changed program files",
            "Compares the server's programs after each start with how they were before.",
            objChoice,
            "blnPrograms",
        )
        pnlInside.switch(
            "Programs the server starts", "The game itself never starts any. Mods and intruders do.", objChoice, "blnStarted"
        )
        pnlInside.switch("Mods that appear", "Mods in the server's folder that this app did not add.", objChoice, "blnMods")
        pnlInside.switch(
            "Settings and bans",
            "World settings, PalDefender's settings and bans that something else changed.",
            objChoice,
            "blnSettings",
        )
        pnlInside.switch(
            "The world",
            "A save that is gone, damaged or far smaller, characters that disappear, and files that do not belong there.",
            objChoice,
            "blnWorld",
        )
        pnlInside.switch("The backups", "Backups that something else deleted or changed.", objChoice, "blnBackups")
        pnlInside.switch(
            "This app itself",
            "Its program files, settings, kept passwords, and the control site's accounts and plug-ins.",
            objChoice,
            "blnApp",
        )
        pnlInside.switch(
            "Sign-ins from new places",
            "Somebody signs in on the control site with a browser and from a network that are both new.",
            objChoice,
            "blnPlaces",
        )
        wgtKnown = Lines(objChoice.lstKnown, "203.0.113.7 or 203.0.113.0/24", self._know, "Add an address")
        pnlInside.add(
            Line(
                "Known addresses",
                "Your own website, panel or home. They are never called strangers.",
                wgtKnown,
                blnStacked=True,
            )
        )

    def _know(self, lstAddresses: list[str]) -> None:
        """Keeps the list of known addresses."""
        self.objEngine.settings.objWatch.lstKnown = lstAddresses
        self.objBridge.save_soon()

    # Keeping up to date

    def show_news(self) -> None:
        """Shows what changed since the last time."""
        self._show_open(openings.find(self.objEngine))
        self._show_doubts()
        self._show_areas()
        self.pnlNoticed.show_news()

    def _show_open(self, lstFound: list[openings.Opening]) -> None:
        """The settings that let strangers in, each with a button to where it is changed."""
        if lstFound == self._varOpen:
            return
        self._varOpen = lstFound
        self.pnlOpen.empty()
        if not lstFound:
            self.pnlOpen.add(Empty("shield-check", "Nothing stands open."))
        for objOpening in lstFound:
            btnThere = button(objOpening.strButton, lambda objOpening=objOpening: self.frmWindow.open(objOpening.strPage))
            self.pnlOpen.add(Line(objOpening.strTitle, objOpening.strWords, btnThere))

    def _show_areas(self) -> None:
        """Everything that is protected, each part with its state or a way to turn it on."""
        lstNow = [(objArea, objArea.state(self.objEngine), objArea.fncMissing(self.objEngine)) for objArea in AREAS]
        if lstNow == self._varAreas:
            return
        self._varAreas = lstNow
        self.pnlAreas.empty()
        for objArea, enmState, strMissing in lstNow:
            wgtSide: QWidget = label("Protected", "good", blnWrap=False)
            if enmState is areas.State.OFF:
                wgtSide = button("Turn on", lambda objArea=objArea: self._protect([objArea]))
            elif enmState is areas.State.NOT_HERE:
                wgtSide = label("Not needed here", "soft", blnWrap=False)
            self.pnlAreas.add(Line(objArea.strTitle, strMissing or objArea.strWords, wgtSide))
        self.btnAll.setVisible(any(enmState is areas.State.OFF for _objArea, enmState, _strMissing in lstNow))

    def _protect(self, lstAreas: list[Area]) -> None:
        """Turns these parts on."""
        for objArea in lstAreas:
            objArea.turn_on(self.objEngine)
        self.objBridge.save_soon()
        # The switches below still show how it was before.
        pnlOld, self.pnlForm = self.pnlForm, self._new_form()
        self.layColumn.replaceWidget(pnlOld, self.pnlForm)
        pnlOld.deleteLater()
        self._show_areas()

    def _protect_all(self) -> None:
        """Turns on everything that is possible here."""
        self._protect([objArea for objArea in AREAS if objArea.state(self.objEngine) is areas.State.OFF])

    def _show_doubts(self) -> None:
        """What is not what it was: program files, settings, the world, backups, and programs that the server started."""
        objWatch, objKnown = self.objWatch, self.objPrograms.known()
        objLayout = self.objEngine.objLayout
        blnThis = objLayout is not None and not self.objEngine.distant and objKnown.strServer == str(objLayout.pthRoot)
        lstChanges = objKnown.lstChanges if blnThis else []
        lstStarted = list(objWatch.lstStarted) if objWatch is not None else []
        lstApp = self.objAppPrograms.known().lstChanges
        lstDoubts = self.objBelongings.known().lstDoubts
        varNow = (
            [(objChange.strFile, objChange.strPrint) for objChange in lstChanges + lstApp],
            lstStarted,
            [(objDoubt.strKey, objDoubt.dblAt) for objDoubt in lstDoubts],
        )
        self.pnlDoubts.setVisible(any(varNow))
        if varNow == self._varDoubts:
            return
        self._varDoubts = varNow
        self.pnlDoubts.empty()
        for strName in lstStarted:
            wgtButtons = self._buttons(strName, lambda strName=strName: objWatch.allow_start(strName), [])
            self.pnlDoubts.add(
                Line(strName, "The server started this program. The game itself never starts any.", wgtButtons)
            )
        for objDoubt in reversed(lstDoubts):
            self.pnlDoubts.add(self._doubt(objDoubt))
        for objPrograms, lstOwn in ((self.objPrograms, lstChanges), (self.objAppPrograms, lstApp)):
            for objChange in reversed(lstOwn):
                self.pnlDoubts.add(self._changed(objPrograms, objChange))

    def _doubt(self, objDoubt: Doubt) -> Line:
        """One thing about the settings, the world, the backups or the app, with a way to where it is put right."""
        btnThere = button("Show me", lambda: self.frmWindow.open(objDoubt.strPage))
        wgtButtons = self._buttons(objDoubt.strTitle, lambda: self.objBelongings.settle(objDoubt.strKey), [btnThere])
        return Line(objDoubt.strTitle, f"{objDoubt.strWords} {text.when(objDoubt.dblAt)}.", wgtButtons)

    def _changed(self, objPrograms: Programs, objChange: Change) -> Line:
        """One program file that is not what it was."""
        strName = objChange.strFile.rpartition("/")[2]
        wgtButtons = self._buttons(strName, lambda: objPrograms.settle(objChange.strFile), self._look_up(objChange))
        strWords = f"{_WHAT.get(objChange.strWhat, '')} {text.when(objChange.dblAt, blnInside=True)}. {objChange.strFile}"
        return Line(strName, strWords, wgtButtons)

    def _buttons(self, strName: str, fncFine: Callable[[], None], lstMore: list[QWidget]) -> QWidget:
        """What can be done about one line."""
        btnFine = button("It is fine", lambda: self.objBridge.run(fncFine, lambda _: self.show_news()))
        btnFine.setAccessibleDescription(shown(strName))
        wgtButtons = QWidget()
        layButtons: QHBoxLayout = row(*lstMore, btnFine, intSpacing=10)
        layButtons.setContentsMargins(0, 0, 0, 0)
        wgtButtons.setLayout(layButtons)
        return wgtButtons

    @staticmethod
    def _look_up(objChange: Change) -> list[QWidget]:
        """A way to ask VirusTotal about a file. One that is gone or was only read in parts has nothing to ask about."""
        if not objChange.strPrint or objChange.strPrint.startswith(PARTLY):
            return []
        btnOnline = button("More about it", lambda: QDesktopServices.openUrl(QUrl(virustotal.PAGE + objChange.strPrint)))
        btnOnline.setToolTip(shown("Opens its page at VirusTotal."))
        return [btnOnline]

    def _all_fine(self) -> None:
        """Takes everything from the list."""
        objWatch, lstPrograms, objBelongings = self.objWatch, [self.objPrograms, self.objAppPrograms], self.objBelongings

        def work() -> None:
            """Remembers that all of it is fine."""
            for objPrograms in lstPrograms:
                if objPrograms.known().lstChanges:
                    objPrograms.settle()
            if objBelongings.known().lstDoubts:
                objBelongings.settle()
            for strName in list(objWatch.lstStarted) if objWatch is not None else []:
                objWatch.allow_start(strName)

        self.objBridge.run(work, lambda _: self.show_news())
