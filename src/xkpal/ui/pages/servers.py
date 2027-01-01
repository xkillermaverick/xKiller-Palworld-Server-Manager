"""Every server on one page: how each of them is doing, and one job for several of them."""

from __future__ import annotations

import time
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import QBoxLayout, QCheckBox, QFileDialog, QHBoxLayout, QLineEdit, QMenu, QVBoxLayout, QWidget

from ...core import account, commercial, free, sizing, skin, text
from ...core.language import shown
from ...core.linked import moving, neighbours
from ...core.linked.copying import RIGHTS
from ...core.linked.line import Reach
from ...core.linked.turns import BY_ID, JOBS
from ...core.service import setupfile
from .. import branding, theme
from ..allevents import AllEvents
from ..costs import CostsWindow
from ..folds import FeatureForm
from ..links import go
from ..serverlist import (
    ServerLine,
    ask_another,
    ask_copy,
    ask_differences,
    ask_link,
    ask_move,
    ask_name,
    ask_round,
    ask_setup,
    ask_spare,
    ask_which,
)
from ..widgets import EDGE, Ask, Door, Group, Line, Page, Panel, button, clear, label

if TYPE_CHECKING:
    from ...core.parts.servers import Server, Servers
    from ..window import Window

# These have a button of their own. The other jobs are under More.
ON_TOP = ("start", "stop", "restart", "update", "backup")
BESIDE = 800  # The width from which the choice and the buttons fit in one line.


class ServersPage(Page):
    """The page with every server of the user."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds what always stays. The list itself is made when it is known which servers there are."""
        super().__init__("Servers", "")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self._setPicked: set[str] = set()
        self._dicLines: dict[str, ServerLine] = {}
        self._varShape: Any = None
        self.add(
            FeatureForm(
                self.objBridge,
                "servers",
                lambda _blnOn: self._later(),
                lstPoints=(
                    ("layout-grid", "All of them at a glance"),
                    ("zap", "One click for many"),
                    ("shield", "Shared bans"),
                ),
            )
        )
        self.chkAll = QCheckBox(shown("Select all"))
        self.lblPicked = label("", "soft")
        self.lstTools: list[QWidget] = []
        self.wgtTools = self._tools()
        self.add(self.wgtTools)
        self.pnlRound = Panel()
        self.lblRound, self.lblDoing = label("", "name"), label("", "soft")
        self.btnRound = button("", self._end_round)
        layWords = QVBoxLayout()
        layWords.setSpacing(1)
        layWords.addWidget(self.lblDoing)
        layWords.addWidget(self.lblRound)
        wgtRound = QWidget()
        layRound = QHBoxLayout(wgtRound)
        layRound.setContentsMargins(*EDGE)
        layRound.addLayout(layWords, 1)
        layRound.addWidget(self.btnRound)
        self.pnlRound.add(wgtRound)
        self.add(self.pnlRound)
        wgtList = QWidget()
        self.layList = QVBoxLayout(wgtList)
        self.layList.setContentsMargins(0, 0, 0, 0)
        self.layList.setSpacing(14)
        self.add(wgtList)
        self.pnlMore = Group("More servers")
        self.pnlMore.add(
            Door("plus", "green", "A server on this computer", "Opens in its own window, with its own settings.", self._add)
        )
        self.dorLink = Door(
            "link", "blue", "A server on another computer", "Links this manager to the one that runs there.", self._link
        )
        self.pnlMore.add(self.dorLink)
        self.pnlMore.add(
            Door("file-text", "orange", "Setup file", "Sets up many other computers like this one.", self._setup_file)
        )
        self.dorBans = Door("shield", "red", "Shared bans", "", self._share)
        self.dorGuests = Door("users", "green", "Shared invited players", "", self._share_guests)
        self.pnlMore.add(self.dorBans)
        self.pnlMore.add(self.dorGuests)
        self.dorEvents = Door(
            "clock", "blue", "Events of all servers", "With the alerts of all of them from here.", self._events
        )
        self.pnlMore.add(self.dorEvents)
        self.pnlMore.add(
            Door("gauge", "green", "Costs and earnings", "What each server costs, beside its price.", self._costs)
        )
        self.dorCustomers = Door("crown", "orange", "Customers", "", self._customers)
        self.pnlMore.add(self.dorCustomers)
        self.pnlMore.add(
            Door(
                "gem",
                "pink",
                "Your brand",
                "Your own name, logo and links, in the app and on the control panel.",
                self._brand,
            )
        )
        self.add(self.pnlMore)
        self.pnlRoom = Group("Room left", "How many more servers like this one fit in, while all of them are busy.")
        self.pnlRoom.hide()
        self.add(self.pnlRoom)
        self.finish()
        self.objBridge.sigServers.connect(self._heard)
        self.objBridge.sigSettings.connect(self._heard)
        self.refresh()

    def _tools(self) -> QWidget:
        """The line above the list: pick all, and what can be done with those that are picked."""
        wgtTools = QWidget()
        # The buttons get a line of their own in a narrow window.
        self.layTools = QBoxLayout(QBoxLayout.Direction.LeftToRight, wgtTools)
        self.layTools.setContentsMargins(EDGE[0], 0, EDGE[2], 0)
        self.layTools.setSpacing(8)
        self.chkAll.clicked.connect(self._pick_all)
        layPick, layJobs = QHBoxLayout(), QHBoxLayout()
        layPick.setSpacing(14)
        layPick.addWidget(self.chkAll)
        layPick.addWidget(self.lblPicked, 1)
        layJobs.setSpacing(8)
        self.layTools.addLayout(layPick, 1)
        self.layTools.addLayout(layJobs)
        for strJob in ON_TOP:
            btnJob = button(BY_ID[strJob].strTitle, lambda strJob=strJob: self._begin(strJob, self._picked()))
            self.lstTools.append(btnJob)
        btnMore = button("More")
        btnMore.setAccessibleName(shown("More actions"))
        mnuMore = QMenu(btnMore)
        for objJob in JOBS:
            if objJob.strId not in ON_TOP:
                mnuMore.addAction(shown(objJob.strTitle), lambda strJob=objJob.strId: self._begin(strJob, self._picked()))
        btnMore.setMenu(mnuMore)
        self.lstTools.append(btnMore)
        for btnOne in self.lstTools:
            layJobs.addWidget(btnOne)
            # The line keeps its height when the buttons come and go.
            objRule = btnOne.sizePolicy()
            objRule.setRetainSizeWhenHidden(True)
            btnOne.setSizePolicy(objRule)
        layJobs.addStretch(1)
        return wgtTools

    def resizeEvent(self, evtQt: QResizeEvent) -> None:
        """Puts the buttons under the choice when both do not fit beside each other."""
        super().resizeEvent(evtQt)
        blnWide = self.width() >= BESIDE
        self.layTools.setDirection(QBoxLayout.Direction.LeftToRight if blnWide else QBoxLayout.Direction.TopToBottom)

    # Showing

    @property
    def part(self) -> Servers | None:
        """The part of the app that knows the other servers. None while it is off."""
        return self.objEngine.objFeatures.get("servers")

    def _later(self) -> None:
        """The switch was used. The part itself follows when the settings are saved, and tells the page."""
        self._varShape = None
        self.refresh()

    def _heard(self) -> None:
        """Something about a server is new."""
        if self.isVisible():
            self.refresh()

    def shown(self) -> None:
        """Tries lost connections again as soon as somebody looks."""
        objPart = self.part
        if objPart is not None:
            objPart.look_now()
        self.refresh()

        def look() -> dict[str, int]:
            """Works it out for this computer, and asks the others."""
            dicRoom = {} if self.objEngine.distant else {"This computer": sizing.room_left(self.objEngine)}
            return dicRoom | (objPart.rooms() if objPart is not None else {})

        self.objBridge.run(look, self._show_room)

    def _show_room(self, dicRoom: dict[str, int]) -> None:
        """Shows a line for each computer."""
        self.pnlRoom.empty()
        for strWhere, intMore in dicRoom.items():
            strWords = f"About {intMore}" if intMore else "Full"
            self.pnlRoom.add(Line(strWhere, "", label(strWords, "good" if intMore else "warn", blnWrap=False)))
        self.pnlRoom.setVisible(bool(dicRoom))

    def refresh(self) -> None:
        """Shows every server as it is now. The list is only built again when there are others."""
        objPart = self.part
        lstServers = objPart.everyone() if objPart is not None else []
        self._setPicked &= {objServer.strId for objServer in lstServers}
        self.wgtTools.setVisible(bool(lstServers))
        self.dorLink.setVisible(objPart is not None)
        self.dorBans.setVisible(len(lstServers) > 1)
        self.dorGuests.setVisible(len(lstServers) > 1)
        self.dorEvents.setVisible(len(lstServers) > 1)
        objRenting = self.objEngine.objFeatures.get("customers")
        lstCustomers = objRenting.objBook.everyone() if objRenting is not None else []
        self.dorCustomers.tell(
            f"{text.count(len(lstCustomers), 'customer')}. Managed on your website."
            if lstCustomers
            else "Rent out servers. Each customer only sees their own."
            if commercial.may_use(self.objEngine, "customers")
            else "Rent out servers. Needs a commercial license."
        )
        self._show_round(objPart)
        if objPart is None:
            self._list_windows()
            return
        lstGroups = sorted({objServer.strGroup for objServer in lstServers}, key=str.casefold)
        varShape = [(objServer.strId, objServer.strGroup) for objServer in lstServers]
        if varShape != self._varShape:
            self._varShape = varShape
            self._build(lstServers, lstGroups)
        objRound = objPart.objRound
        dicTurns = {objTurn.strId: objTurn for objTurn in objRound.lstTurns} if objRound is not None else {}
        for objServer in lstServers:
            self._dicLines[objServer.strId].show_server(objServer, dicTurns.get(objServer.strId))
        lstShared = [objServer for objServer in lstServers if objServer.blnShares]
        self.dorBans.tell(
            f"{text.count(len(lstShared), 'server')} share their bans."
            if len(lstShared) > 1
            else "Whoever is banned on one server is banned on the others too."
        )
        lstInviting = [objServer for objServer in lstServers if objServer.blnInvites]
        self.dorGuests.tell(
            f"{text.count(len(lstInviting), 'server')} share them."
            if len(lstInviting) > 1
            else "Whoever is invited to one server can join the others too."
        )
        self._show_picked()

    def _brand(self) -> None:
        """Opens the question for the brand."""
        branding.change(self.frmWindow)

    def _customers(self) -> None:
        """Opens the customers in the browser. What they need is turned on first, when the user agrees."""
        dicFeatures = self.objEngine.settings.dicFeatures
        lstNeeded = [strId for strId in ("servers", "site", "customers") if not self.objEngine.objFeatures.is_on(strId)]
        if lstNeeded:
            blnDisabled = "business.customers" in free.disabled(self.objEngine)
            if not blnDisabled and not commercial.may_use(self.objEngine, "customers"):
                from ..license import NeedsLicense

                if NeedsLicense(self.frmWindow).exec() != NeedsLicense.DialogCode.Accepted:
                    return
            if not self.objEngine.objFeatures.may_use("customers"):
                self.frmWindow.say(account.refusal(self.objEngine, "business.customers") or account.NOT_FREE, "warn")
                return
            # A key was all that was missing, and it brought everything back.
            if all(dicFeatures.get(strId) for strId in lstNeeded):
                lstNeeded = []
        if lstNeeded:
            strText = "This turns on your website, where you and your customers sign in."
            if not Ask.sure(self.frmWindow, "Rent out servers?", strText, "Turn on"):
                return
            dicFeatures.update(dict.fromkeys(lstNeeded, True))
            self.objBridge.attempt(self.objEngine.save_settings)
        self.objBridge.run(self._customers_page, go)

    def _customers_page(self) -> str:
        """Waits until the website is open, which takes a moment when it was just turned on, and gives the address."""
        dblUntil = time.monotonic() + 20
        while time.monotonic() < dblUntil:
            objSite = self.objEngine.objFeatures.get("site")
            if objSite is not None and objSite.objServer is not None and objSite.objServer.open:
                if self.objEngine.objFeatures.get("customers") is not None:
                    return objSite.objHost.own_address("customers")
            elif objSite is not None and objSite.strProblem:
                raise RuntimeError(objSite.strProblem)
            time.sleep(0.2)
        raise RuntimeError("Your website did not open.")

    def _list_windows(self) -> None:
        """While the page is off, it only lists the servers on this computer, so that their windows can be opened."""
        lstNames = neighbours.here()
        varShape = ("off", *lstNames)
        if varShape == self._varShape:
            return
        self._varShape = varShape
        self._clear_list()
        pnlHere = Group("On this computer")
        for strName in lstNames:
            btnOpen = button("Open", lambda strName=strName: self.objBridge.attempt(lambda: neighbours.open_window(strName)))
            btnOpen.setAccessibleName(shown(f"Open {strName or 'the first server'}"))
            blnThis = strName == self.objEngine.objPaths.strProfile
            btnOpen.setEnabled(not blnThis)
            strWhere = f"{strName or 'First server'}, this window" if blnThis else strName or "First server"
            pnlHere.add_row(label(strWhere), btnOpen, blnJoined=False).setStretch(0, 1)
        self.layList.addWidget(pnlHere)

    def _clear_list(self) -> None:
        """Takes the list away."""
        self._dicLines.clear()
        clear(self.layList)

    def _build(self, lstServers: Sequence[Server], lstGroups: Sequence[str]) -> None:
        """Makes a line for every server, those of a group together."""
        self._clear_list()
        strOwn = theme.objSkin.strScene
        lstScenes = [strKey for strKey in skin.SCENES if strKey != strOwn]
        for strGroup in lstGroups:
            lstInside = [objServer for objServer in lstServers if objServer.strGroup == strGroup]
            btnAll = None
            if strGroup:
                lstIds = [objServer.strId for objServer in lstInside]
                btnAll = button("Select these", lambda lstIds=lstIds: self._pick_group(lstIds))
                btnAll.setAccessibleName(shown(f"Select the servers of {strGroup}"))
            strTitle = strGroup or ("No group" if len(lstGroups) > 1 else "")
            pnlGroup = Group(strTitle, "", btnAll)
            for objServer in lstInside:
                # Every server has its own landscape, always the same one, so it is found at a glance.
                strScene = strOwn if objServer.blnThis else lstScenes[sum(objServer.strId.encode()) % len(lstScenes)]
                wgtLine = ServerLine(objServer, strScene, self._pick, self._open, self._menu)
                wgtLine.set_picked(objServer.strId in self._setPicked)
                self._dicLines[objServer.strId] = wgtLine
                pnlGroup.add(wgtLine)
            self.layList.addWidget(pnlGroup)

    def _show_round(self, objPart: Servers | None) -> None:
        """Shows how far a job for several servers is."""
        objRound = objPart.objRound if objPart is not None else None
        self.pnlRound.setVisible(objRound is not None)
        if objRound is None:
            return
        intCount = len(objRound.lstTurns)
        strWho = objRound.lstTurns[0].strName if intCount == 1 else text.count(intCount, "server")
        self.lblDoing.setText(shown(f"{objRound.objJob.strDoing}: {strWho}"))
        self.lblRound.setText(shown(objRound.words))
        self.btnRound.setText(shown("Close" if objRound.over else "Stop after this"))
        self.btnRound.setEnabled(objRound.over or not objRound.blnStopped)

    def _show_picked(self) -> None:
        """Shows how many are picked, and the buttons only when there are some."""
        intPicked = len(self._setPicked)
        self.chkAll.setChecked(bool(intPicked) and intPicked == len(self._dicLines))
        self.lblPicked.setText(shown(f"{intPicked} selected" if intPicked else "Select servers to manage several at once."))
        blnFree = self.part is not None and not self.part.busy
        for btnOne in self.lstTools:
            btnOne.setVisible(bool(intPicked))
            btnOne.setEnabled(blnFree)

    # Picking

    def _pick(self, strId: str, blnOn: bool) -> None:
        """One server was picked, or no longer."""
        if blnOn:
            self._setPicked.add(strId)
        else:
            self._setPicked.discard(strId)
        self._show_picked()

    def _pick_all(self, blnOn: bool) -> None:
        """Picks every server, or none."""
        self._setPicked = set(self._dicLines) if blnOn else set()
        self._mark()

    def _pick_group(self, lstIds: Sequence[str]) -> None:
        """Picks the servers of one group and no others."""
        self._setPicked = set(lstIds)
        self._mark()

    def _mark(self) -> None:
        """Shows the marks as they are."""
        for strId, wgtLine in self._dicLines.items():
            wgtLine.set_picked(strId in self._setPicked)
        self._show_picked()

    def _picked(self) -> list[str]:
        """The picked servers, in the order of the page."""
        return [strId for strId in self._dicLines if strId in self._setPicked]

    # Doing

    def _server(self, strId: str) -> Server | None:
        """One server as it is now."""
        objPart = self.part
        return next((objOne for objOne in objPart.everyone() if objOne.strId == strId), None) if objPart else None

    def _begin(self, strJob: str, lstIds: list[str]) -> None:
        """Asks how, and begins a job for these servers."""
        objPart = self.part
        lstNames = [objServer.strTitle for strId in lstIds if (objServer := self._server(strId))]
        if objPart is None or not lstNames:
            return
        objHow = ask_round(self.frmWindow, BY_ID[strJob], lstNames)
        if objHow is not None:
            # Whoever goes first stands first. The others keep their order.
            lstIds = [lstIds[objHow.intFirst], *lstIds[: objHow.intFirst], *lstIds[objHow.intFirst + 1 :]]
            dicHow = {"blnStop": objHow.blnStop, "intWatch": objHow.intWatch, "blnBack": objHow.blnBack}
            self.objBridge.attempt(lambda: objPart.begin(strJob, lstIds, objHow.dicWith, objHow.intTogether, **dicHow))
            self.refresh()

    def _end_round(self) -> None:
        """Begins no other server, or puts the result away when it is over."""
        if (objPart := self.part) and objPart.objRound is not None:
            if objPart.objRound.over:
                objPart.objRound = None
            else:
                objPart.end_round()
            self.refresh()

    def _open(self, strId: str) -> None:
        """Opens the window of a server, or the site of one elsewhere in the browser."""

        def show(strUrl: str) -> None:
            """Shows a site. A window here has opened by itself."""
            if strUrl:
                go(strUrl)

        if objPart := self.part:
            self.objBridge.run(lambda: objPart.open(strId), show)

    def _menu(self, strId: str, wgtUnder: QWidget) -> None:
        """What can be done with one server, as far as it makes sense now and is allowed."""
        objServer = self._server(strId)
        if objServer is None or self.part is None:
            return
        blnRuns, blnFree = bool(objServer.dicState.get("running")), not self.part.busy
        blnClosed = objServer.enmReach is Reach.CLOSED
        mnuMore = QMenu(self)
        for strJob in ("stop", "restart", "backup", "say") if blnRuns else ("start", "update", "backup"):
            objJob = BY_ID[strJob]
            actJob = mnuMore.addAction(shown(objJob.strTitle), lambda strJob=strJob: self._begin(strJob, [strId]))
            # A window here that is closed is opened first, and it always lets its own user do everything.
            actJob.setEnabled(blnFree and (blnClosed or objServer.may(objJob.strRight)))
        mnuMore.addSeparator()
        mnuMore.addAction(shown("Name and group"), lambda: self._rename(strId))
        actCopy = mnuMore.addAction(shown("Copy to other servers"), lambda: self._copy(strId))
        actCopy.setEnabled(objServer.enmReach is Reach.HERE and len(self._dicLines) > 1)
        actMove = mnuMore.addAction(shown("Move the world"), lambda: self._move(strId))
        actSpare = mnuMore.addAction(shown("Spare server"), lambda: self._spare(strId))
        actSpare.setEnabled(len(self._dicLines) > 1)
        actMove.setEnabled(blnFree and objServer.enmReach is Reach.HERE and len(self._dicLines) > 1)
        if not objServer.blnHere:
            mnuMore.addSeparator()
            mnuMore.addAction(shown("Unlink"), lambda: self._unlink(strId))
        mnuMore.aboutToHide.connect(mnuMore.deleteLater)
        mnuMore.popup(wgtUnder.mapToGlobal(wgtUnder.rect().bottomLeft()))

    def _rename(self, strId: str) -> None:
        """Another name on this page, and a group."""
        objPart, objServer = self.part, self._server(strId)
        if objPart is None or objServer is None:
            return
        lstGroups = sorted({objOne.strGroup for objOne in objPart.everyone() if objOne.strGroup}, key=str.casefold)
        varNew = ask_name(self.frmWindow, objServer, lstGroups)
        if varNew is not None:
            self.objBridge.attempt(lambda: objPart.rename(strId, *varNew))

    def _copy(self, strId: str) -> None:
        """Copies the settings or the mods of one server. What would change is shown first."""
        objPart, objServer = self.part, self._server(strId)
        if objPart is None or objServer is None:
            return
        lstOthers = [objOne for objOne in objPart.everyone() if objOne.strId != strId]
        setNeeded = frozenset(RIGHTS.values())
        lstCan = [objOne for objOne in lstOthers if objOne.enmReach is Reach.HERE and setNeeded & objOne.setRights]
        tupWanted = ask_copy(self.frmWindow, objServer, lstCan)
        if tupWanted is None:
            return
        lstTo, setParts = tupWanted
        dicNames = {objOne.strId: objOne.strTitle for objOne in lstOthers}

        def compared(dicFound: dict[str, Any]) -> None:
            """Shows what is different and copies it when that is right."""
            lstChanged = [strOne for strOne in lstTo if dicFound[strOne]]
            if not lstChanged:
                self.frmWindow.say("It is the same there already.", "good")
            elif ask_differences(self.frmWindow, {dicNames[strOne]: dicFound[strOne] for strOne in lstChanged}):
                self.objBridge.run(lambda: objPart.copy(strId, lstChanged, setParts), self.frmWindow.say)

        self.objBridge.run(lambda: {strOne: objPart.differences(strId, strOne, setParts) for strOne in lstTo}, compared)

    def _can_take(self, strId: str) -> list[Server]:
        """The other servers that a world can be brought to."""
        return [
            objOne
            for objOne in (self.part.everyone() if self.part else ())
            if objOne.strId != strId and objOne.enmReach is Reach.HERE and objOne.setRights >= moving.RIGHTS
        ]

    def _spare(self, strId: str) -> None:
        """Which server keeps a copy of this one."""
        objPart, objServer = self.part, self._server(strId)
        if objPart is None or objServer is None:
            return
        tupWanted = ask_spare(self.frmWindow, objServer, self._can_take(strId), objPart.objBook.spare_of(strId))
        if tupWanted is not None:
            self.objBridge.attempt(lambda: objPart.set_spare(strId, tupWanted[0]))

    def _move(self, strId: str) -> None:
        """Moves the world of one server to another one."""
        objPart, objServer = self.part, self._server(strId)
        if objPart is None or objServer is None:
            return
        if (tupWanted := ask_move(self.frmWindow, objServer, self._can_take(strId))) is not None:
            self.objBridge.attempt(lambda: objPart.move(strId, *tupWanted))

    def _add(self) -> None:
        """One more server on this computer."""
        tupWanted = ask_another(self.frmWindow)
        if tupWanted is None:
            return
        strName, strFolder = tupWanted
        if strFolder:
            self.objBridge.attempt(lambda: self.objEngine.make_another(strName, Path(strFolder)))
            return
        if objPart := self.part:
            self.objBridge.run(lambda: objPart.add(strName))
            return
        if strClean := neighbours.add(strName):
            self.objBridge.attempt(lambda: neighbours.open_window(strClean))
            self.refresh()
        else:
            self.frmWindow.say("Use letters and numbers in the name.", "bad")

    def _setup_file(self) -> None:
        """Writes a file that sets up other computers without a window."""
        if self.objEngine.objWorld is None:
            self.frmWindow.say("Install a server here first.", "warn")
            return
        dicWanted = ask_setup(self.frmWindow, str(self.objEngine.settings.objSite.intPort))
        if dicWanted is None:
            return
        strFile, _ = QFileDialog.getSaveFileName(self.frmWindow, shown("Setup file"), "outpost-setup.json", "JSON (*.json)")
        if strFile:
            dicFile = setupfile.written(self.objEngine, **dicWanted)
            self.objBridge.run(lambda: setupfile.save(dicFile, Path(strFile)), lambda _varNone: self._file_saved())

    def _file_saved(self) -> None:
        """Says what to do with it on the other computers."""
        strText = "On each computer, install the app and run it once with these words and the place of the file."
        objDialog = Ask(self.frmWindow, "The setup file is saved", strText, "Done")
        objDialog.btnBack.hide()
        txtWords = QLineEdit("--setup outpost-setup.json --at-boot on")
        txtWords.setReadOnly(True)
        txtWords.setAccessibleName(shown("Words for the start"))
        objDialog.layFields.addWidget(txtWords)
        objDialog.exec()

    def _link(self) -> None:
        """Links a manager on another computer."""
        if objPart := self.part:
            ask_link(self.frmWindow, objPart)

    def _share(self) -> None:
        """Which servers share their bans."""
        objPart = self.part
        if objPart is None:
            return
        lstServers = objPart.everyone()
        lstShared = ask_which(
            self.frmWindow,
            "Shared bans",
            "A ban on one counts on all. The bans they have are combined.",
            "Save",
            lstServers,
            {objServer.strId for objServer in lstServers if objServer.blnShares},
        )
        if lstShared is None:
            return
        for objServer in lstServers:
            if (blnOn := objServer.strId in lstShared) != objServer.blnShares:
                self.objBridge.attempt(lambda strId=objServer.strId, blnOn=blnOn: objPart.share(strId, blnOn))
        self.refresh()

    def _events(self) -> None:
        """What happened on all of them."""
        if self.part is not None:
            AllEvents(self.frmWindow, self.part).exec()

    def _costs(self) -> None:
        """What they cost and earn."""
        if self.part is not None:
            CostsWindow(self.frmWindow, self.part).exec()

    def _share_guests(self) -> None:
        """Which servers share their invited players."""
        objPart = self.part
        if objPart is None:
            return
        lstServers = objPart.everyone()
        lstShared = ask_which(
            self.frmWindow,
            "Shared invited players",
            "The lists they have are combined. Each server still decides if only invited players may join.",
            "Save",
            lstServers,
            {objServer.strId for objServer in lstServers if objServer.blnInvites},
        )
        for objServer in lstServers if lstShared is not None else ():
            if (blnOn := objServer.strId in (lstShared or ())) != objServer.blnInvites:
                self.objBridge.attempt(lambda strId=objServer.strId, blnOn=blnOn: objPart.share_guests(strId, blnOn))
        self.refresh()

    def _unlink(self, strId: str) -> None:
        """Ends the link to a manager elsewhere."""
        objPart, objServer = self.part, self._server(strId)
        if objPart is None or objServer is None:
            return
        if Ask.sure(
            self.frmWindow,
            f"Unlink {objServer.strTitle}?",
            "Its server keeps running.",
            "Unlink",
            blnDanger=True,
        ):
            self.objBridge.run(lambda: objPart.unlink(strId), strSaid=f"{objServer.strTitle} is no longer linked.")


create = ServersPage
