"""Who is playing, who may join, who may not, and who has been here."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from ...core import text
from ...core.engine import Link
from ..forms import Choice, FeatureForm
from ..widgets import Ask, Page, Picked, Table, Tabs, button, label

if TYPE_CHECKING:
    from ..window import Window

LENGTHS = ((0, "Until I remove it"), (1, "1 hour"), (24, "1 day"), (72, "3 days"), (168, "1 week"), (720, "30 days"))


class Pane(QWidget):
    """What belongs to one tab."""

    def __init__(self) -> None:
        """Starts empty."""
        super().__init__()
        self.layColumn = QVBoxLayout(self)
        self.layColumn.setContentsMargins(0, 0, 0, 0)
        self.layColumn.setSpacing(12)


class Players(Page):
    """The page with everyone who plays, may play or may not."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Players")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.wgtTabs = Tabs(["Playing now", "Invited", "Banned", "History"])
        self.add(self.wgtTabs)
        self.wgtPanes = QStackedWidget()
        self.add(self.wgtPanes)
        self.wgtTabs.sigChosen.connect(self._switch)
        for fncBuild in (self._now, self._invited, self._banned, self._history):
            wgtPane = Pane()
            fncBuild(wgtPane)
            wgtPane.layColumn.addStretch(1)
            self.wgtPanes.addWidget(wgtPane)
        self.finish()

    def _now(self, wgtPane: Pane) -> None:
        """The players who are here now."""
        self.tblOnline = Table(
            [
                ("Name", lambda objPlayer: objPlayer.strName, lambda objPlayer: objPlayer.strName.lower()),
                ("Level", lambda objPlayer: objPlayer.intLevel or "Joining", lambda objPlayer: objPlayer.intLevel),
                ("Ping", lambda objPlayer: f"{objPlayer.dblPing:.0f} ms", lambda objPlayer: objPlayer.dblPing),
                ("Buildings", lambda objPlayer: f"{objPlayer.intBuildings:,}", lambda objPlayer: objPlayer.intBuildings),
                ("Player ID", lambda objPlayer: objPlayer.strUserId, None),
            ],
            "",
            strIcon="users",
            intHeight=440,
            strName="Players online",
        )
        wgtPane.layColumn.addWidget(self.tblOnline)
        lstActions = [
            button("Kick", self._kick),
            button("Ban", self._ban, "danger"),
            button("Invite", self._invite_online),
            button("Copy ID", lambda: self._copy(self.tblOnline.current.strUserId)),
        ]
        wgtPane.layColumn.addWidget(Picked(self.tblOnline, "Choose a player to kick, ban or invite them.", *lstActions))

    def _invited(self, wgtPane: Pane) -> None:
        """The players who may join."""
        pnlForm = FeatureForm(self.objBridge, "guests", lambda _blnOn: self.refresh())
        objGuests = self.objEngine.settings.objGuests
        self.tblGuests = Table(
            [("Name", lambda tupGuest: tupGuest[1] or "No name", None), ("Player ID", lambda tupGuest: tupGuest[0], None)],
            "Nobody is invited yet, so everyone would be removed. Invite people from Playing now, or add an ID.",
            strIcon="users",
            intHeight=280,
            strName="Invited players",
        )
        pnlForm.pnlInside.add(self.tblGuests)
        pnlForm.pnlInside.add(
            Picked(
                self.tblGuests,
                "Choose a player to take them off the list.",
                button("Remove", self._uninvite),
                lstAlways=[button("Add by ID", self._invite_id)],
            ),
            blnJoined=True,
        )
        pnlForm.pnlInside.text(
            "Message", "Shown to anyone who is removed.", objGuests, "strMessage", blnWide=True, intLimit=200
        )
        wgtPane.layColumn.addWidget(pnlForm)

    def _banned(self, wgtPane: Pane) -> None:
        """The players who may not join."""
        self.tblBans = Table(
            [
                ("Player ID", lambda tupBan: tupBan[0], None),
                ("Ends", lambda tupBan: text.when(tupBan[1]) if tupBan[1] else "When you remove it", None),
            ],
            "Nobody is banned.",
            strIcon="users",
            strName="Banned players",
        )
        wgtPane.layColumn.addWidget(self.tblBans)
        self.btnUnban = button("Remove ban", self._unban)
        self.btnBanId = button("Ban by ID", lambda: self._ask_ban("", ""), "danger")
        wgtPane.layColumn.addWidget(
            Picked(self.tblBans, "Choose a ban to remove it.", self.btnUnban, lstAlways=[self.btnBanId])
        )
        wgtPane.layColumn.addWidget(
            label("Bans with an end are lifted while the app is open and the server is running.", "soft")
        )

    def _history(self, wgtPane: Pane) -> None:
        """Everyone who was ever here."""
        pnlForm = FeatureForm(self.objBridge, "player_log", lambda _blnOn: self.refresh())
        self.tblPast = Table(
            [
                ("Name", lambda objVisitor: objVisitor.strName, lambda objVisitor: objVisitor.strName.lower()),
                (
                    "Last seen",
                    lambda objVisitor: text.when(objVisitor.dblLastSeen),
                    lambda objVisitor: objVisitor.dblLastSeen,
                ),
                (
                    "Played",
                    lambda objVisitor: text.duration(objVisitor.dblSeconds, blnShort=True),
                    lambda objVisitor: objVisitor.dblSeconds,
                ),
                ("Visits", lambda objVisitor: objVisitor.intVisits, lambda objVisitor: objVisitor.intVisits),
                ("Level", lambda objVisitor: objVisitor.intLevel, lambda objVisitor: objVisitor.intLevel),
                ("Player ID", lambda objVisitor: objVisitor.strUserId, None),
            ],
            "Nobody has played since this was turned on.",
            strIcon="users",
            intHeight=420,
            strName="Player history",
        )
        pnlForm.pnlInside.add(self.tblPast)
        lstActions = [
            button("Invite", lambda: self._invite(self.tblPast.current.strUserId, self.tblPast.current.strName)),
            button("Ban", lambda: self._ask_ban(self.tblPast.current.strUserId, self.tblPast.current.strName), "danger"),
            button("Copy ID", lambda: self._copy(self.tblPast.current.strUserId)),
        ]
        pnlForm.pnlInside.add(Picked(self.tblPast, "Choose a player to invite or ban them.", *lstActions), blnJoined=True)
        wgtPane.layColumn.addWidget(pnlForm)

    # Showing

    def shown(self) -> None:
        """The page is seen: the engine keeps the player list up to date."""
        self.objEngine.watch_players("page", True)

    def hidden(self) -> None:
        """The page is hidden: the player list is no longer needed for it."""
        self.objEngine.watch_players("page", False)

    def _switch(self, intIndex: int) -> None:
        """Opens another tab."""
        self.wgtPanes.setCurrentIndex(intIndex)
        self.refresh()

    def refresh(self) -> None:
        """Fills the tab that is open."""
        objNow = self.frmWindow.objLatest
        lstPlayers = list(objNow.tupPlayers or ())
        self.wgtTabs.rename(0, f"Playing now ({len(lstPlayers)})" if lstPlayers else "Playing now")
        match self.wgtTabs.current:
            case 0:
                self.tblOnline.fill(lstPlayers)
                if objNow.enmLink is Link.READY:
                    self.tblOnline.wgtEmpty.setText("Nobody is playing.")
                elif objNow.running:
                    self.tblOnline.wgtEmpty.setText("The server is not answering yet.")
                else:
                    self.tblOnline.wgtEmpty.setText("The server is not running.")
            case 1:
                self.tblGuests.fill(
                    sorted(self.objEngine.settings.objGuests.dicAllowed.items(), key=lambda varItem: varItem[1].lower())
                )
            case 2:
                dicEnds = self.objEngine.settings.dicTimedBans
                lstKnown = [strLine.split(",")[0].strip() for strLine in self.objEngine.banned()]
                self.tblBans.fill(
                    [(strUserId, dicEnds.get(strUserId, 0.0)) for strUserId in dict.fromkeys([*lstKnown, *dicEnds])]
                )
                blnReady = objNow.enmLink is Link.READY
                self.btnBanId.setEnabled(blnReady)
                self.btnUnban.setEnabled(blnReady)
            case 3:
                objRuntime = self.objEngine.objFeatures.get("player_log")
                self.tblPast.fill(
                    sorted(objRuntime.dicVisitors.values(), key=lambda objVisitor: -objVisitor.dblLastSeen)
                    if objRuntime
                    else []
                )

    # Doing

    def _copy(self, strWords: str) -> None:
        """Copies a player's ID."""
        QGuiApplication.clipboard().setText(strWords)
        self.frmWindow.say(f"Copied {strWords}.")

    def _kick(self) -> None:
        """Kicks the chosen player, after asking for a reason."""
        objPlayer = self.tblOnline.current
        strReason = Ask.words(
            self.frmWindow,
            f"Kick {objPlayer.strName}?",
            "They can join again right away.",
            "Kick",
            strHint="Reason, shown to them",
        )
        if strReason is not None:
            self.objBridge.run(lambda: self.objEngine.kick(objPlayer, strReason), strSaid=f"{objPlayer.strName} was kicked.")

    def _ban(self) -> None:
        """Bans the chosen player."""
        self._ask_ban(self.tblOnline.current.strUserId, self.tblOnline.current.strName)

    def _ask_ban(self, strUserId: str, strName: str) -> None:
        """Asks whom to ban, why and for how long."""
        from PySide6.QtWidgets import QLineEdit

        strTitle = f"Ban {strName}?" if strName else "Ban a player"
        frmDialog = Ask(
            self.frmWindow, strTitle, "They are removed and cannot join while the ban lasts.", "Ban", blnDanger=True
        )
        txtWho = QLineEdit(strUserId)
        txtWho.setPlaceholderText("steam_76561198000000000")
        txtWho.setAccessibleName("Player ID")
        if not strUserId:
            frmDialog.layFields.addWidget(label("Player ID", "name"))
            frmDialog.layFields.addWidget(txtWho)
        cboLength = Choice()
        cboLength.setAccessibleName("How long")
        for intHours, strWords in LENGTHS:
            cboLength.addItem(strWords, intHours)
        txtReason = QLineEdit()
        txtReason.setMaxLength(200)
        txtReason.setAccessibleName("Reason")
        for strWords, wgtField in (("How long", cboLength), ("Reason, shown to them", txtReason)):
            frmDialog.layFields.addWidget(label(strWords, "name"))
            frmDialog.layFields.addWidget(wgtField)
        if frmDialog.exec() and (strTarget := txtWho.text().strip()):
            intHours, strWhy = cboLength.currentData(), txtReason.text().strip()
            self.objBridge.run(
                lambda: self.objEngine.ban_id(strTarget, strWhy, intHours, strName=strName), lambda _: self.refresh()
            )

    def _unban(self) -> None:
        """Removes the chosen ban."""
        strUserId = self.tblBans.current[0]
        self.objBridge.run(
            lambda: self.objEngine.unban(strUserId), lambda _: self.refresh(), strSaid=f"{strUserId} can join again."
        )

    def _invite(self, strUserId: str, strName: str) -> None:
        """Puts a player on the list of guests."""
        self.objEngine.settings.objGuests.dicAllowed[strUserId] = strName
        self.objBridge.save_soon()
        self.frmWindow.say(f"{strName or strUserId} is invited.", "good")
        self.refresh()

    def _invite_online(self) -> None:
        """Puts the chosen player on the list of guests."""
        self._invite(self.tblOnline.current.strUserId, self.tblOnline.current.strName)

    def _invite_id(self) -> None:
        """Asks for an ID and puts it on the list of guests."""
        strUserId = Ask.words(
            self.frmWindow,
            "Invite a player",
            "Players can find their ID in the game's menu.",
            "Invite",
            strHint="steam_76561198000000000",
        )
        if strUserId:
            self._invite(strUserId, "")

    def _uninvite(self) -> None:
        """Takes the chosen player off the list of guests."""
        self.objEngine.settings.objGuests.dicAllowed.pop(self.tblGuests.current[0], None)
        self.objBridge.save_soon()
        self.refresh()


create = Players
