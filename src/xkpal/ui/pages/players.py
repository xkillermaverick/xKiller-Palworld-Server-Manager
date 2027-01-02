"""Who is playing, who may join, who may not, and who has been here."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFileDialog

from ...core import text
from ...core.engine import Link
from ...core.language import Name, shown
from ...core.parts.playerlog import save_as
from .. import giving
from ..folds import FeatureForm
from ..forms import Choice
from ..playercards import Daily, Habits, PlayerCard, at
from ..rewards import RewardsTab
from ..widgets import Ask, Line, Page, Pane, Panel, Panes, Picked, Table, button, label, row

if TYPE_CHECKING:
    from ...core.parts.playerlog import PlayerLog
    from ..window import Window

LENGTHS = ((0, "Permanent"), (1, "1 hour"), (24, "1 day"), (72, "3 days"), (168, "1 week"), (720, "30 days"))


class Players(Page):
    """The page with everyone who plays, may play or may not."""

    def __init__(self, frmWindow: Window) -> None:
        """Builds the page."""
        super().__init__("Players")
        self.frmWindow, self.objEngine, self.objBridge = frmWindow, frmWindow.objEngine, frmWindow.objBridge
        self.wgtTabs = self.add_tabs(["Playing now", "Invited", "Banned", "History", "Points and shop"])
        self.add(Panes(self.wgtTabs, (self._now, self._invited, self._banned, self._history, self._rewards)))
        self.wgtTabs.sigChosen.connect(lambda _intIndex: self.refresh())
        self.finish()

    def _now(self, wgtPane: Pane) -> None:
        """The players who are here now."""
        self.tblOnline = Table(
            [
                ("Name", lambda objPlayer: Name(objPlayer.strName), lambda objPlayer: objPlayer.strName.lower()),
                ("Level", lambda objPlayer: objPlayer.intLevel or "Joining", lambda objPlayer: objPlayer.intLevel),
                ("Ping", lambda objPlayer: f"{objPlayer.dblPing:.0f} ms", lambda objPlayer: objPlayer.dblPing),
                ("Buildings", lambda objPlayer: f"{objPlayer.intBuildings:,}", lambda objPlayer: objPlayer.intBuildings),
                ("Player ID", lambda objPlayer: objPlayer.strUserId, None),
            ],
            "",
            strIcon="users",
            intHeight=440,
            strName="Players online",
            fncFace=lambda objPlayer: (objPlayer.strName, objPlayer.strUserId),
        )
        wgtPane.layColumn.addWidget(self.tblOnline)
        self.btnGive, self.btnTeleport = button("Give", self._give), button("Teleport", self._teleport)
        lstActions = [
            self.btnGive,
            self.btnTeleport,
            button("Kick", self._kick),
            button("Ban", self._ban, "danger"),
            button("Invite", self._invite_online),
            button("Copy ID", lambda: self._copy(self.tblOnline.current.strUserId)),
        ]
        self.pnlOnline = PlayerCard(
            self.tblOnline, "Choose a player to give them something, or to kick, ban or invite them.", lstActions
        )
        self.tblOnline.sigPicked.connect(self._show_online)
        wgtPane.layColumn.addWidget(self.pnlOnline)
        self.btnGiveAll = button("Give everybody something", self._give_all)
        wgtPane.layColumn.addLayout(row(1, self.btnGiveAll))

    def _invited(self, wgtPane: Pane) -> None:
        """The players who may join."""
        pnlForm = FeatureForm(self.objBridge, "guests", lambda _blnOn: self.refresh())
        objGuests = self.objEngine.settings.objGuests
        self.tblGuests = Table(
            [
                ("Name", lambda tupGuest: Name(tupGuest[1]) or "No name", None),
                ("Player ID", lambda tupGuest: tupGuest[0], None),
            ],
            "Nobody is invited yet, so everybody can join.",
            strIcon="users",
            intHeight=280,
            strName="Invited players",
            fncFace=lambda tupGuest: (tupGuest[1] or "?", tupGuest[0]),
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
        pnlBans = Panel()
        pnlBans.add(self.tblBans)
        wgtPane.layColumn.addWidget(pnlBans)
        self.btnUnban = button("Unban", self._unban)
        self.btnBanId = button("Ban by ID", lambda: self._ask_ban("", ""), "danger")
        pnlBans.add(Picked(self.tblBans, "Choose a ban to remove it.", self.btnUnban, lstAlways=[self.btnBanId]))

    def _history(self, wgtPane: Pane) -> None:
        """Everyone who was ever here."""
        pnlForm = FeatureForm(self.objBridge, "player_log", lambda _blnOn: self.refresh())
        self.tblPast = Table(
            [
                ("Name", lambda objVisitor: Name(objVisitor.strName), lambda objVisitor: objVisitor.strName.lower()),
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
            fncFace=lambda objVisitor: (objVisitor.strName, objVisitor.strUserId),
        )
        pnlForm.pnlInside.add(self.tblPast)
        self.btnSave = button("Export", self._save_past)
        pnlForm.pnlInside.add_row(1, self.btnSave)
        lstActions = [
            button("Invite", lambda: self._invite(self.tblPast.current.strUserId, self.tblPast.current.strName)),
            button("Ban", lambda: self._ask_ban(self.tblPast.current.strUserId, self.tblPast.current.strName), "danger"),
            button("Copy ID", lambda: self._copy(self.tblPast.current.strUserId)),
        ]
        self.btnClear = button("Remove buildings", self._clear)
        lstActions.insert(2, self.btnClear)
        wgtPane.layColumn.addWidget(pnlForm)
        self.pnlPast = PlayerCard(self.tblPast, "Choose a player to invite or ban them.", lstActions)
        self.tblPast.sigPicked.connect(self._show_past)
        wgtPane.layColumn.addWidget(self.pnlPast)
        self.pnlHabits = Habits(self.frmWindow, self._restart_at)
        wgtPane.layColumn.addWidget(self.pnlHabits)
        self.pnlDaily = Daily()
        wgtPane.layColumn.addWidget(self.pnlDaily)

    def _rewards(self, wgtPane: Pane) -> None:
        """The points of the players, and what they get for them."""
        self.objRewards = RewardsTab(self.frmWindow, wgtPane)

    # Showing

    def shown(self) -> None:
        """The page is seen: the engine keeps the player list up to date."""
        self.objEngine.watch_players("page", True)

    def hidden(self) -> None:
        """The page is hidden: the player list is no longer needed for it."""
        self.objEngine.watch_players("page", False)

    def refresh(self) -> None:
        """Fills the tab that is open."""
        objNow = self.frmWindow.objLatest
        lstPlayers = list(objNow.tupPlayers or ())
        self.wgtTabs.rename(0, f"Playing now ({len(lstPlayers)})" if lstPlayers else "Playing now")
        match self.wgtTabs.current:
            case 0:
                self.tblOnline.fill(lstPlayers)
                # PalDefender stands beside the server, so a server somewhere else gives from its own computer.
                self.btnGive.setVisible(not self.objEngine.distant)
                self.btnGiveAll.setVisible(len(lstPlayers) > 1 and not self.objEngine.distant)
                self.btnTeleport.setVisible(len(lstPlayers) > 1 and self.objEngine.can_bring)
                if objNow.enmLink is Link.READY:
                    self.tblOnline.wgtEmpty.setText(shown("Nobody is playing."))
                elif objNow.running:
                    self.tblOnline.wgtEmpty.setText(shown("The server is not answering yet."))
                else:
                    self.tblOnline.wgtEmpty.setText(shown("The server is not running."))
            case 1:
                self.tblGuests.fill(
                    sorted(self.objEngine.settings.objGuests.dicAllowed.items(), key=lambda varItem: varItem[1].lower())
                )
            case 2:
                dicEnds = self.objEngine.settings.dicTimedBans
                lstKnown = self.objEngine.banned()
                self.tblBans.fill(
                    [(strUserId, dicEnds.get(strUserId, 0.0)) for strUserId in dict.fromkeys([*lstKnown, *dicEnds])]
                )
                blnReady = objNow.enmLink is Link.READY
                self.btnBanId.setEnabled(blnReady)
                self.btnUnban.setEnabled(blnReady)
            case 3:
                objLog = self._log
                self.tblPast.fill(
                    sorted(objLog.dicVisitors.values(), key=lambda objVisitor: -objVisitor.dblLastSeen) if objLog else []
                )
                self.btnSave.setEnabled(bool(objLog and objLog.dicVisitors))
                self.btnClear.setVisible(self.objEngine.can_clear)
                self.pnlHabits.refresh(objLog)
                self.pnlDaily.refresh(objLog)
            case 4:
                self.objRewards.refresh()

    @property
    def _log(self) -> PlayerLog | None:
        """What is remembered about players, while that is turned on."""
        return self.objEngine.objFeatures.get("player_log")

    def _show_online(self) -> None:
        """Shows the chosen player who is here now."""
        objPlayer, objLog = self.tblOnline.current, self._log
        strUserId = objPlayer.strUserId if objPlayer else ""
        objVisitor = objLog.dicVisitors.get(strUserId) if objLog else None
        self.pnlOnline.show_player(objPlayer, objVisitor, objLog.dicOnline.get(strUserId) if objLog else None)

    def _show_past(self) -> None:
        """Shows the chosen player of the history."""
        self.pnlPast.show_player(None, self.tblPast.current, None)

    # Doing

    def _save_past(self) -> None:
        """Keeps everyone who was ever here as a file for a spreadsheet."""
        strPath, _ = QFileDialog.getSaveFileName(
            self.frmWindow, shown("Export players"), "Palworld players.csv", "Table (*.csv)"
        )
        if strPath and self._log:
            lstVisitors = sorted(self._log.dicVisitors.values(), key=lambda objVisitor: -objVisitor.dblLastSeen)
            self.objBridge.run(lambda: save_as(lstVisitors, Path(strPath)), strSaid="Players saved.")

    def _restart_at(self, intHour: int) -> None:
        """Lets the server restart in its quiet hour, every day."""
        objRestart = self.objEngine.settings.objRestart
        objRestart.strMode, objRestart.lstTimes = "daily", [f"{intHour:02}:00"]
        self.objEngine.settings.dicFeatures["scheduled_restart"] = True
        self.objBridge.save_soon()
        self.pnlHabits.refresh(self._log)
        self.frmWindow.say(f"The server restarts every day at {at(intHour)}.")

    def _copy(self, strWords: str) -> None:
        """Copies a player's ID."""
        QGuiApplication.clipboard().setText(strWords)
        self.frmWindow.say(f"Copied {strWords}.")

    def _give(self) -> None:
        """Gives the chosen player something."""
        giving.ask(self.frmWindow, [(self.tblOnline.current.strUserId, self.tblOnline.current.strName)])

    def _teleport(self) -> None:
        """Puts the chosen player beside another one."""
        objPlayer = self.tblOnline.current
        cboTo = Choice()
        for objOther in self.frmWindow.objLatest.tupPlayers or ():
            if objOther.strUserId != objPlayer.strUserId:
                cboTo.addItem(objOther.strName, objOther)
        cboTo.setAccessibleName(shown("To"))
        frmDialog = Ask(self.frmWindow, f"Teleport {objPlayer.strName}", "", "Teleport")
        frmDialog.layFields.addWidget(Line("To", "", cboTo))
        if frmDialog.exec() and (objThere := cboTo.currentData()):
            strSaid = f"{objPlayer.strName} was sent to {objThere.strName}."
            self.objBridge.run(lambda: self.objEngine.bring(objPlayer.strUserId, objThere.strUserId), strSaid=strSaid)

    def _clear(self) -> None:
        """Removes everything the chosen player built, after asking."""
        objPast = self.tblPast.current
        strText = "The world is backed up first. Only a backup brings it back."
        if Ask.sure(self.frmWindow, f"Remove everything {objPast.strName} built?", strText, "Remove", blnDanger=True):
            self.objBridge.attempt(lambda: self.objEngine.clear_buildings(objPast.strUserId, objPast.strName))

    def _give_all(self) -> None:
        """Gives everybody something who plays now."""
        lstWho = [(objOne.strUserId, objOne.strName) for objOne in self.frmWindow.objLatest.tupPlayers or ()]
        if lstWho:
            giving.ask(self.frmWindow, lstWho)
        else:
            self.frmWindow.say("Nobody is playing right now.")

    def _kick(self) -> None:
        """Kicks the chosen player, after asking for a reason."""
        objPlayer = self.tblOnline.current
        strReason = Ask.words(
            self.frmWindow,
            f"Kick {objPlayer.strName}?",
            "They can join again right away.",
            "Kick",
            strHint="Reason shown to the player",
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
        txtWho.setPlaceholderText(shown("steam_76561198000000000"))
        txtWho.setAccessibleName(shown("Player ID"))
        if not strUserId:
            frmDialog.layFields.addWidget(label("Player ID", "name"))
            frmDialog.layFields.addWidget(txtWho)
        cboLength = Choice()
        cboLength.setAccessibleName(shown("Duration"))
        for intHours, strWords in LENGTHS:
            cboLength.addItem(shown(strWords), intHours)
        txtReason = QLineEdit()
        txtReason.setMaxLength(200)
        txtReason.setAccessibleName(shown("Reason"))
        for strWords, wgtField in (("Duration", cboLength), ("Reason shown to the player", txtReason)):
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
        self.objBridge.run(
            lambda: self.objEngine.invite(strUserId, strName),
            lambda _: self.refresh(),
            strSaid=f"{strName or strUserId} is invited.",
        )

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
        strUserId = self.tblGuests.current[0]
        self.objBridge.run(lambda: self.objEngine.uninvite(strUserId), lambda _: self.refresh())


create = Players
