"""The window for one server of another game: its console, its settings, its backups, and how it is looked after."""

from __future__ import annotations

from collections.abc import Sequence
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QMenu, QPlainTextEdit, QStackedWidget, QVBoxLayout, QWidget

from ..core import text
from ..core.catalog import Setting
from ..core.games import fence, form, houserules, rounds, sapp
from ..core.games.asking import Player
from ..core.games.console import fresh
from ..core.games.server import OFF, ON, GameServer
from ..core.language import Name, shown
from ..core.layout import WINDOWS
from ..core.schedule import parse_time
from ..core.tasks import Task
from ..core.websites import copies
from . import owngame
from .forms import Form, Lines
from .gamemaps import GameMaps
from .gamemods import GameMods
from .gameranking import GameRanking
from .links import show_place
from .settings_page import SettingsPage
from .widgets import Ask, Group, Icon, Line, Page, Tabs, button, label, set_role

if TYPE_CHECKING:
    from ..core.games.ladder import Standing
    from .window import Window

WARD = (("stop", "Stop it at once"), ("tell", "Only tell me"), ("", "Nothing"))
CHEATERS = (("tell", "Only tell me"), ("kick", "Kick"), ("ban", "Ban when it is certain"), ("", "Nothing"))
_WHY = {copies.BY_HAND: "Manual", copies.BEFORE: "Before a restore", "": "Scheduled"}


def tabs(objServer: GameServer) -> tuple[str, ...]:
    """The tabs of its window."""
    lstMore = ["Maps"] if rounds.possible(objServer.objGame.strId) else []
    lstMore += ["Mods"] if objServer.mods.possible else []
    return ("Console", "Settings", *lstMore, "Ranking", "Rules", "Backups", "Details")


def about(objServer: GameServer) -> tuple[str, str]:
    """How a server is doing, in one line, and how good that is."""
    if objServer.objTask is not None and objServer.strState != ON:
        strDoing = objServer.objTask.strDetail or objServer.objTask.strName
        dblPercent = objServer.objTask.dblPercent
        return shown(strDoing) + (f" {dblPercent:.0f} %" if dblPercent is not None else ""), "soft"
    if objServer.strProblem:
        return shown(objServer.strProblem), "warn"
    lstParts = [shown(objServer.state if objServer.there or objServer.strState != OFF else "Not installed")]
    if objServer.strState == ON:
        lstParts.append(shown(f"{objServer.players} of {objServer.most} players"))
    if objServer.port:
        lstParts.append(shown(f"Port {objServer.port}"))
    return " · ".join(lstParts), "soft"


def doing(objOne: Player, objHis: Standing | None = None) -> str:
    """The team, the points and the ping of somebody, as far as the game tells them, and what else is known."""
    lstParts = [shown(objOne.strTeam)]
    if objOne.intPoints is not None:
        lstParts.append(shown(text.count(objOne.intPoints, "point")))
    if objOne.intPing is not None:
        lstParts.append(shown(f"{objOne.intPing} ms"))
    lstParts.extend(shown(strOne) for strOne in (objHis.known if objHis else ()))
    return " · ".join(filter(None, lstParts))


class GameSettings(SettingsPage):
    """Every setting of the game."""

    def __init__(self, frmWindow: Window, objServer: GameServer) -> None:
        """Reads them from the files of the game."""
        super().__init__(frmWindow, "", "", form.groups(objServer.objGame))
        self.objServer = objServer
        self.build_list()
        self.read()

    def load(self) -> tuple[Sequence[Setting], dict[str, str]]:
        """What there is, and how it is now."""
        dicNow, strTrouble = self.objServer.form()
        if strTrouble:
            self.frmWindow.say(strTrouble, "warn")
        return form.settings(self.objServer.objGame, dicNow, self.objServer.objOwn.dicChosen)

    def store(self, dicChanges: dict[str, str]) -> bool:
        """Writes them into the files of the game. It reads them when it starts."""
        if strWhy := self.objServer.change(form.changes(self.objServer.objGame, self.lstAll, dicChanges)):
            raise ValueError(strWhy)
        return not self.objServer.objRunner.running


class GameWindow(Ask):
    """Everything about one server."""

    def __init__(self, frmWindow: Window, objServer: GameServer, intTab: int = 0) -> None:
        """Opens with one of the tabs."""
        super().__init__(frmWindow, objServer.objOwn.strName, "", "Done")
        self.frmWindow, self.objBridge, self.objServer = frmWindow, frmWindow.objBridge, objServer
        self.btnBack.hide()
        self.setMinimumSize(900, 660)
        self._lstSeen: list[str] = []
        self._tupNames: tuple[str, ...] = ()
        self.lblState = label("", "soft")
        self.btnStart = button("Start", self._power, "primary")
        self.btnPower = button("Stop", self._power)
        self.btnAgain = button("Restart", lambda: self._begin(self.objServer.restart()))
        self.btnAnyway = button("Start anyway", lambda: self._begin(self.objServer.anyway()))
        layHead = QHBoxLayout()
        layHead.setSpacing(8)
        layHead.addWidget(self.lblState, 1)
        self.btnBelongs = button("It belongs to the server", self._belongs)
        for btnOne in (self.btnBelongs, self.btnAnyway, self.btnAgain, self.btnPower, self.btnStart):
            btnOne.setAutoDefault(False)
            layHead.addWidget(btnOne)
        self.layFields.addLayout(layHead)
        self.wgtTabs = Tabs(tabs(objServer))
        self.layFields.addWidget(self.wgtTabs)
        self.layFields.addSpacing(6)
        self.wgtStack = QStackedWidget()
        self.pnlMods = GameMods(frmWindow, objServer, self._begin)
        self.pnlRanking = GameRanking(frmWindow, objServer)
        dicPages = {
            "Console": self._console(),
            "Settings": GameSettings(frmWindow, objServer),
            **({"Maps": GameMaps(frmWindow, objServer)} if "Maps" in tabs(objServer) else {}),
            "Mods": self.pnlMods,
            "Ranking": self.pnlRanking,
            "Rules": self._house(),
            "Backups": self._backups(),
            "Details": self._details(),
        }
        for strTab in tabs(objServer):
            self.wgtStack.addWidget(dicPages[strTab])
        self.layFields.addWidget(self.wgtStack, 1)
        self.layBody.setStretch(self.layBody.indexOf(self.lblProblem) - 1, 1)
        self.wgtTabs.sigChosen.connect(self._open)
        self._tmrLook = QTimer(self, interval=1000)
        self._tmrLook.timeout.connect(self.refresh)
        self._tmrLook.start()
        self.wgtTabs.pick(intTab)
        self._open(intTab)
        self.refresh()

    def fit(self) -> None:
        """It keeps its size, whatever tab is open."""
        sizRoom = self.frmWindow.size()
        self.resize(max(900, min(1060, sizRoom.width() - 80)), max(660, min(820, sizRoom.height() - 60)))

    def accept(self) -> None:
        """Changes that are not saved are not lost without a word."""
        pnlSettings = self.wgtStack.widget(1)
        if pnlSettings.unsaved and not Ask.sure(
            self, "Close without saving?", "The changed settings are not saved.", "Close", blnDanger=True
        ):
            self.wgtTabs.pick(1)
            self._open(1)
            return
        super().accept()

    def reject(self) -> None:
        """Escape does the same."""
        self.accept()

    def _open(self, intTab: int) -> None:
        """Shows a tab, with what is new on it."""
        self.wgtStack.setCurrentIndex(intTab)
        wgtNow = self.wgtStack.currentWidget()
        match tabs(self.objServer)[intTab]:
            case "Settings" if not wgtNow.unsaved and "Maps" in tabs(self.objServer):
                # The tab with the maps changes some of them too.
                wgtNow.read()
            case "Maps":
                wgtNow.show_maps()
            case "Mods":
                self.pnlMods.show_mods()
            case "Ranking":
                self.pnlRanking.show_ranking()
            case "Backups":
                self._show_copies()

    # At the top

    def refresh(self) -> None:
        """How it is doing, what it said, and who plays."""
        strAbout, strRole = about(self.objServer)
        self.lblState.setText(strAbout)
        set_role(self.lblState, strRole)
        blnBusy, blnOn = self.objServer.objTask is not None, self.objServer.objRunner.running
        self.btnPower.setText(shown("Cancel" if blnBusy else "Stop"))
        self.btnPower.setVisible(blnBusy or blnOn)
        self.btnStart.setVisible(not blnBusy and not blnOn)
        self.btnPower.setEnabled(not blnBusy or self.objServer.objTask.blnCanCancel)
        self.btnAgain.setVisible(blnOn and not blnBusy)
        self.btnAnyway.setVisible(self.objServer.blnHurt and not blnBusy)
        self.btnBelongs.setVisible(bool(self.objServer.strStrange))
        self.txtLine.setEnabled(blnOn)
        self.btnSend.setEnabled(blnOn)
        self._read()
        self._show_players()

    def _power(self) -> None:
        """Starts it, stops it, or stops what is being done."""
        if self.objServer.objTask is not None:
            self.objServer.objTask.cancel()
        else:
            self._begin(self.objServer.want(not self.objServer.objRunner.running))

    def _fence(self, blnOn: bool) -> None:
        """Says at once what the sandbox lacks, and not at the next start."""
        if blnOn and (strWhy := self.objServer.no_fence()):
            self.chkFence.setChecked(False)
            self.frmWindow.say(strWhy, "warn")

    def _belongs(self) -> None:
        """What looked like a stranger is known here."""
        self.objServer.belongs()
        self.refresh()

    def _begin(self, blnBegun: bool) -> None:
        """Shows that something began, or says why not."""
        if not blnBegun:
            self.frmWindow.say("Something else is still being done. Try again in a moment.", "warn")
        self.refresh()

    # The console

    def _console(self) -> QWidget:
        """What it says, a line to type, and the players."""
        wgtPane = QWidget()
        layPane = QHBoxLayout(wgtPane)
        layPane.setContentsMargins(0, 0, 0, 0)
        layPane.setSpacing(12)
        layLeft = QVBoxLayout()
        layLeft.setSpacing(10)
        self.txtLog = QPlainTextEdit()
        self.txtLog.setObjectName("log")
        self.txtLog.setReadOnly(True)
        self.txtLog.setMaximumBlockCount(3000)
        self.txtLog.setAccessibleName(shown("Server log"))
        self.txtLog.setPlaceholderText(shown("What the server prints appears here while it runs."))
        layLeft.addWidget(self.txtLog, 1)
        layTyped = QHBoxLayout()
        layTyped.setSpacing(8)
        self.txtLine = QLineEdit()
        self.txtLine.setPlaceholderText(shown("Command"))
        self.txtLine.setAccessibleName(shown("Command"))
        self.txtLine.setMaxLength(1000)
        self.txtLine.returnPressed.connect(self._send)
        self.btnSend = button("Run", self._send)
        self.btnSend.setAutoDefault(False)
        layTyped.addWidget(self.txtLine, 1)
        layTyped.addWidget(self.btnSend)
        layLeft.addLayout(layTyped)
        # A command with a place for a name only gets typed, and somebody fills in who.
        tupActions = self.objServer.objGame.actions
        layDo = QHBoxLayout()
        layDo.setSpacing(8)
        for strName, strLine in tupActions[:3]:
            btnOne = button(strName, lambda strLine=strLine: self._act(strLine))
            btnOne.setAutoDefault(False)
            layDo.addWidget(btnOne)
        if tupActions[3:]:
            btnMore = button("More")
            btnMore.setAutoDefault(False)
            mnuMore = QMenu(btnMore)
            for strName, strLine in tupActions[3:]:
                mnuMore.addAction(shown(strName), lambda strLine=strLine: self._act(strLine))
            btnMore.setMenu(mnuMore)
            layDo.addWidget(btnMore)
        layDo.addStretch(1)
        if tupActions:
            layLeft.addLayout(layDo)
        layPane.addLayout(layLeft, 1)
        self.pnlPlayers = Group("Players")
        pnlBeside = Page("")
        pnlBeside.setFixedWidth(290)
        pnlBeside.add(self.pnlPlayers)
        self.pnlBanned = Group("Banned")
        pnlBeside.add(self.pnlBanned)
        pnlBeside.finish()
        layPane.addWidget(pnlBeside)
        return wgtPane

    def _read(self) -> None:
        """Adds what is new, and follows the end unless somebody scrolled back."""
        lstNow = list(self.objServer.lstLines)
        if lstNow == self._lstSeen:
            return
        lstNew = fresh(self._lstSeen, lstNow)
        if len(lstNew) == len(lstNow):
            self.txtLog.clear()
        self._lstSeen = lstNow
        barBar = self.txtLog.verticalScrollBar()
        blnFollow = barBar.value() >= barBar.maximum() - 4
        self.txtLog.appendPlainText("\n".join(lstNew))
        if blnFollow:
            self.txtLog.moveCursor(QTextCursor.MoveOperation.End)
            barBar.setValue(barBar.maximum())

    def _show_players(self) -> None:
        """Who is there, with what can be done about somebody."""
        tupNames = (str(self.objServer.players), *self.objServer.names)
        if tupNames != self._tupNames:
            self._tupNames = tupNames
            self._list_players()
            self._list_banned()
        objNow = self.objServer.objNow
        for objOne in objNow.lstHere if objNow else ():
            if (wgtLine := self._dicLines.get(objOne.strName)) is not None:
                strDoing = doing(objOne, self.objServer.objLadder.of(objOne.strName))
                wgtLine.lblHelp.setText(strDoing)
                wgtLine.lblHelp.setVisible(bool(strDoing))

    def _list_players(self) -> None:
        """Draws the list again."""
        self.pnlPlayers.empty()
        self._dicLines: dict[str, Line] = {}
        for strName in self.objServer.names:
            wgtButtons = QWidget()
            layButtons = QHBoxLayout(wgtButtons)
            layButtons.setContentsMargins(0, 0, 0, 0)
            layButtons.setSpacing(6)
            for strWhat, strTitle in (("kick", "Kick"), ("ban", "Ban")):
                if self.objServer.objGame.text(strWhat):
                    btnOne = button(strTitle, lambda strWhat=strWhat, strName=strName: self._remove(strWhat, strName))
                    btnOne.setAutoDefault(False)
                    btnOne.setAccessibleDescription(strName)
                    layButtons.addWidget(btnOne)
            self._dicLines[strName] = self.pnlPlayers.add(Line(Name(strName), "", wgtButtons))
        if not self.objServer.names:
            strNone = "Nobody is playing." if not self.objServer.players else "The game does not say who plays."
            self.pnlPlayers.add(label(strNone, "soft"))

    def _list_banned(self) -> None:
        """Whom the app banned here, with the way back."""
        lstBanned = self.objServer.banned[:50]
        self.pnlBanned.empty()
        self.pnlBanned.setVisible(bool(lstBanned))
        for strName, dblAt, strWhy in lstBanned:
            btnOne = button("Unban", lambda strName=strName: self._ban("unban", strName))
            btnOne.setAutoDefault(False)
            btnOne.setAccessibleDescription(strName)
            btnOne.setEnabled(bool(self.objServer.objGame.text("unban")))
            strAbout = " · ".join(filter(None, (shown(text.when(dblAt)), strWhy)))
            self.pnlBanned.add(Line(Name(strName), Name(strAbout), btnOne))

    def _ban(self, strWhat: str, strName: str, strWhy: str = "") -> None:
        """Bans somebody or lets them back in, and draws the list again."""
        self.objBridge.run(lambda: self.objServer.act(strWhat, strName, strWhy), lambda _varSaid: self._list_banned())

    def _remove(self, strWhat: str, strName: str) -> None:
        """Kicks or bans somebody, after asking."""
        if strWhat == "ban":
            strWhy = Ask.words(self, f"Ban {strName}?", "", "Ban", strHint="Why, for your own list", blnDanger=True)
            if strWhy is not None:
                self._ban(strWhat, strName, strWhy)
        elif Ask.sure(self, f"Kick {strName}?", "", "Kick", blnDanger=True):
            self.objBridge.run(lambda: self.objServer.act(strWhat, strName))

    def _act(self, strLine: str) -> None:
        """One of the game's own buttons."""
        if "{0}" in strLine:
            self.txtLine.setText(strLine.replace("{0}", ""))
            self.txtLine.setFocus()
            self.txtLine.setCursorPosition(strLine.index("{0}"))
        else:
            self.objBridge.run(lambda: self.objServer.tell(strLine))

    def _send(self) -> None:
        """Sends what was typed."""
        if strLine := self.txtLine.text().strip():
            self.txtLine.clear()
            self.objBridge.run(lambda: self.objServer.tell(strLine), lambda _strSaid: self._read())

    # Backups

    def _backups(self) -> QWidget:
        """What there is, and one more."""
        pnlInside = Page("")
        self.pnlCopies = Group("")
        pnlInside.add(self.pnlCopies)
        pnlInside.finish()
        return pnlInside

    def _show_copies(self) -> None:
        """Draws the list again."""
        self.pnlCopies.empty()
        lstAll = copies.all_in(self.objServer.kept)
        for objCopy in lstAll:
            wgtButtons = QWidget()
            layButtons = QHBoxLayout(wgtButtons)
            layButtons.setContentsMargins(0, 0, 0, 0)
            layButtons.setSpacing(8)
            strWhen = text.when(objCopy.dblMadeAt)
            for strTitle, fncDo in (("Restore", self._restore), ("Delete", self._delete)):
                btnOne = button(strTitle, lambda fncDo=fncDo, objCopy=objCopy: fncDo(objCopy))
                btnOne.setAutoDefault(False)
                btnOne.setAccessibleDescription(shown(strWhen))
                layButtons.addWidget(btnOne)
            strAbout = f"{shown(_WHY.get(objCopy.strWhy, 'Manual'))} · {text.size(objCopy.intSize)}"
            self.pnlCopies.add(Line(strWhen, strAbout, wgtButtons, wgtLead=Icon("archive", "soft", 18)))
        if not lstAll:
            self.pnlCopies.add(label("No backups yet.", "soft"))
        btnMake = button("Back up now", self._copy, "primary")
        btnFolder = button("Open folder", lambda: show_place(self.objServer.kept))
        btnFolder.setEnabled(bool(lstAll))
        for btnOne in (btnMake, btnFolder):
            btnOne.setAutoDefault(False)
        self.pnlCopies.add_row(btnMake, btnFolder, 1, blnJoined=not lstAll)

    def _job(self, strTitle: str, fncDo, strSaid: str) -> None:
        """Does something with the backups, and shows the list again at its end."""

        def work(objTask) -> None:
            """The slow part. The last words come through the bridge, because this is another thread."""
            fncDo(objTask)
            self.objBridge.sigNotice.emit(strSaid, "good")

        self._begin(self.objServer.begin(strTitle, work))
        tmrEnd = QTimer(self, interval=500)

        def look() -> None:
            """Waits for the end."""
            if self.objServer.objTask is None:
                tmrEnd.stop()
                self._show_copies()

        tmrEnd.timeout.connect(look)
        tmrEnd.start()

    def _copy(self) -> None:
        """Makes one more."""
        self._job("Backing up", self.objServer.copy_now, "Backup finished")

    def _restore(self, objCopy: copies.Copy) -> None:
        """Goes back to one, after asking."""
        strText = "The world is backed up first. A running server stops for that and starts again."
        if Ask.sure(self, f"Go back to {text.when(objCopy.dblMadeAt)}?", strText, "Restore"):
            self._job("Restoring a backup", lambda objTask: self.objServer.put_back(objCopy, objTask), "Restored")

    def _delete(self, objCopy: copies.Copy) -> None:
        """Deletes one, after asking."""
        if Ask.sure(self, f"Delete the backup from {text.when(objCopy.dblMadeAt)}?", "", "Delete", blnDanger=True):
            self.objBridge.attempt(objCopy.pthFile.unlink)
            self._show_copies()

    # Details

    def _details(self) -> QWidget:
        """How the app looks after it. Every change is saved at once."""
        pnlInside, objOwn, objGame = Page(""), self.objServer.objOwn, self.objServer.objGame
        frmRows = Form(self.objBridge)
        frmRows.text("Name", "", objOwn, "strName", objGame.strName, intLimit=60)
        frmRows.switch("Restart after a crash", "", objOwn, "blnAgain")
        if objGame.installs:
            frmRows.switch("Update before each start", "", objOwn, "blnUpdate")
        txtAt = frmRows.text("Daily restart", "Players are told before.", objOwn, "strRestartAt", "05:00", intLimit=5)
        txtAt.editingFinished.connect(self._replan)
        if self.objServer.objEngine.settings.objRemote.objAccount.strAccount:
            frmRows.switch(
                "Show on xkillerclan.com", "With its ranking. You can control it there too.", objOwn, "blnWebsite"
            )
        self._rows(frmRows, houserules.CARES)
        frmRows.number("Hours between backups", "", objOwn, "intCopyHours", strZero="Never")
        frmRows.number("Backups to keep", "Your own always stay.", objOwn, "intKeep")
        pnlInside.add(frmRows)
        frmMore = Form(self.objBridge, "More")
        frmMore.add(Line("Folder", Name(objOwn.strFolder), button("Open", lambda: show_place(objOwn.strFolder))))
        if objOwn.dicOwn:
            frmMore.add(Line("Program", Name(objGame.program), button("Change", self._explain)))
        frmMore.folder("World", self._about_world(), str(self.objServer.worlds or ""), self._world, "Choose")
        frmMore.number("Memory limit", "It restarts when it uses more.", objOwn, "intMemory", "GB", strZero="None")
        frmMore.number("Processor cores", "", objOwn, "intCores", strZero="All")
        if fence.possible():
            self.chkFence = frmMore.switch("Sandbox", fence.HELP, objOwn, "blnSandbox", self._fence)
        frmMore.choice("If it opens a command line", "Only somebody who got in does that.", objOwn, "strWard", WARD)
        frmMore.choice("If somebody cheats", self._about_signs(), objOwn, "strCheaters", CHEATERS)
        wgtTrusted = Lines(objOwn.lstTrusted, "Name", self._trust, "Add name")
        frmMore.add(Line("Never suspect", "Your own team, for example.", wgtTrusted, blnStacked=True))
        frmMore.text("More words for its start", "", objOwn, "strMore", blnWide=True, intLimit=2000)
        self._helper(frmMore)
        if objGame.number("shop"):
            wgtItems = Lines(objOwn.lstItems, "3625223587", self._items, "Add mod")
            strHelp = "The number in the address of each mod. A collection works too, and brings what is added to it later."
            frmMore.add(Line("Workshop mods", strHelp, wgtItems, blnStacked=True))
        if objGame.steam and not objGame.elsewhere:
            strHelp = "Such as public-test. A password goes behind it, after a space. Empty is the usual one."
            self.txtBranch = frmMore.text("Version at Steam", strHelp, objOwn, "strBranch", "public", intLimit=130)
            self.btnBranch = button("Look at Steam", self._versions)
            frmMore.add_row(self.btnBranch, 1)
        if objGame.steam or objGame.needs_account:
            self.txtAccount = frmMore.text(
                "Steam account",
                "Steam gives this server only to people who own the game."
                if objGame.needs_account
                else "Only for games and mods that need one.",
                objOwn,
                "strAccount",
                intLimit=64,
            )
            frmMore.add_row(button("Sign in to Steam", self._sign_in), 1)
        pnlInside.add(frmMore)
        if self.objServer.objEngine.settings.dicFeatures.get("discord_bot"):
            pnlInside.add(self._channel())
        pnlInside.finish()
        return pnlInside

    def _versions(self) -> None:
        """Shows every version that Steam has, to choose one."""
        objServer = self.objServer

        def look() -> list[str]:
            """Asks Steam, which takes some seconds."""
            with objServer.objPart.lckSteam:
                return objServer.objEngine.steamcmd.versions(Task("Looking at Steam"), objServer.objGame.steam)

        def show(lstNames: list[str]) -> None:
            """The usual one comes first."""
            mnuAll = QMenu(self.btnBranch)
            for strName in ["", *lstNames]:
                mnuAll.addAction(strName or shown("The usual one"), lambda strName=strName: self._branch(strName))
            mnuAll.popup(self.btnBranch.mapToGlobal(self.btnBranch.rect().bottomLeft()))

        self.btnBranch.setEnabled(False)
        self.objBridge.run(look, show, fncEnded=lambda: self.btnBranch.setEnabled(True))

    def _branch(self, strName: str) -> None:
        """Takes one. It comes with the next update."""
        self.txtBranch.setText(strName)
        self.objServer.objOwn.strBranch = strName
        self.objBridge.save_soon()

    def _explain(self) -> None:
        """Changes what is known about a game that is not on the list."""
        objPart, objServer = self.objServer.objPart, self.objServer
        if (dicOwn := owngame.ask(self.frmWindow, objServer.objOwn.dicOwn)) and self.objBridge.attempt(
            lambda: objPart.explain(objServer, dicOwn)
        ):
            # This window is about the server as it was before.
            self.accept()

    def _helper(self, frmMore: Form) -> None:
        """A program of the host's own beside the server."""
        objOwn = self.objServer.objOwn
        strHelp = "It starts and ends with the server, like one that brings computer players. Only take one you trust."
        frmMore.file("Add-on program", strHelp, objOwn, "strHelper", "Programs (*.exe)" if WINDOWS else "")
        strWords = "{process}, {port}, {folder} and {players} are filled in."
        frmMore.text(
            "Words for the add-on", Name(shown(strWords)), objOwn, "strHelperWords", "{process} {players}", blnWide=True
        )
        frmMore.number("Computer players", "The add-on gets this number as {players}.", objOwn, "intHelperPlayers")

    def _house(self) -> QWidget:
        """Who may play here and how, and what the app says to them."""
        pnlInside = Page("")
        pnlInside.add(self._manners())
        pnlInside.add(self._rules(houserules.RANKS))
        if self.objServer.objGame.strId in sapp.GAMES:
            frmHear = Form(self.objBridge)
            strHelp = "With a small script for SAPP. Then !rank and the assistant work too. It counts from the next start."
            frmHear.switch("Hear the chat", strHelp, self.objServer.objOwn, "blnHearSapp")
            pnlInside.add(frmHear)
        if self.objServer.objGame.text("say"):
            if self.objServer.hears:
                pnlInside.add(self._rules(houserules.ASSISTANT))
            pnlInside.add(self._sayings())
        pnlInside.finish()
        return pnlInside

    def _rules(self, strGroup: str) -> Form:
        """The rules of one group."""
        frmRules = Form(self.objBridge, strGroup)
        self._rows(frmRules, [objRule for objRule in houserules.RULES if objRule.strGroup == strGroup])
        return frmRules

    def _rows(self, frmRules: Form, lstRules: Sequence[houserules.Rule]) -> None:
        """A row for each."""
        objOwn = self.objServer.objOwn
        for objRule in lstRules:
            if objRule.tupChoices:
                frmRules.choice(objRule.strTitle, objRule.strHelp, objOwn, objRule.strName, objRule.tupChoices)
            else:
                strUnit, strZero = objRule.strUnit, objRule.strZero
                frmRules.number(objRule.strTitle, objRule.strHelp, objOwn, objRule.strName, strUnit, strZero=strZero)

    def _manners(self) -> QWidget:
        """The house rules for those who play."""
        objOwn, frmRules = self.objServer.objOwn, self._rules(houserules.PLAYERS)
        wgtWatched = Lines(objOwn.lstWatched, "Name", self._watch, "Add name")
        frmRules.add(Line("Tell me when they join", "", wgtWatched, blnStacked=True))
        return frmRules

    def _sayings(self) -> QWidget:
        """What the app says in the game, in the host's own words."""
        frmWords = Form(self.objBridge, houserules.MESSAGES, "The app fills in what stands in braces.")
        for objSaying in houserules.SAYINGS:
            strHint = houserules.usual(objSaying, shown(objSaying.strUsual))
            txtOwn = QLineEdit(self.objServer.objOwn.dicSayings.get(objSaying.strId, ""))
            txtOwn.setPlaceholderText(strHint)
            txtOwn.setMaxLength(houserules.LONGEST)
            txtOwn.editingFinished.connect(partial(self._say_so, objSaying.strId, txtOwn))
            frmWords.add(Line(objSaying.strTitle, "", txtOwn, blnStacked=True))
        frmWords.add(label(Name(houserules.EVERYWHERE), "soft"))
        return frmWords

    def _say_so(self, strId: str, txtOwn: QLineEdit) -> None:
        """Keeps one of them."""
        if houserules.change(self.objServer.objOwn, {f"say.{strId}": txtOwn.text()}):
            self.objBridge.save_soon()

    def _watch(self, lstNames: list[str]) -> None:
        """Takes the names of those whose coming is told."""
        self.objServer.objOwn.lstWatched = lstNames[:200]
        self.objBridge.save_soon()

    def _channel(self) -> QWidget:
        """A channel on Discord only for this server."""
        objOwn = self.objServer.objOwn
        frmChannel = Form(self.objBridge, "On Discord")
        frmChannel.text("Channel", "The ID of a channel only for this server.", objOwn, "strChannel", intLimit=20)
        frmChannel.switch("What happens", "Started, stopped, crashed, and who comes and goes.", objOwn, "blnChannelNews")
        if self.objServer.objGame.says("chat"):
            frmChannel.switch("The chat of the game", "", objOwn, "blnChannelChat")
        if self.objServer.objGame.text("say"):
            frmChannel.switch(
                "Also from Discord into the game",
                "Turn on Message Content Intent under Bot on the Discord developer page first.",
                objOwn,
                "blnChannelBack",
            )
        return frmChannel

    def _about_signs(self) -> str:
        """Where the rules for that are from."""
        blnRules = self.objServer.objEngine.objWebsite.objSigns is not None
        return "What its log and its anti-cheat say." if blnRules else "The rules for that come from xkillerclan.com."

    def _trust(self, lstNames: list[str]) -> None:
        """Takes the names of those who are left alone."""
        self.objServer.objOwn.lstTrusted = lstNames[:200]
        self.objBridge.save_soon()

    def _about_world(self) -> str:
        """What the folder is good for."""
        return "What the backups hold." if self.objServer.worlds else "The app finds it once the server has run."

    def _replan(self) -> None:
        """Takes a new time, or takes one back that is none."""
        objOwn = self.objServer.objOwn
        if objOwn.strRestartAt and parse_time(objOwn.strRestartAt) is None:
            objOwn.strRestartAt = ""
            self.frmWindow.say("Type a time such as 05:00.", "warn")
        self.objServer.replan()

    def _world(self, strFolder: str) -> None:
        """Takes the folder with the worlds. It has to be inside of the one of the server."""
        pthWorld = Path(strFolder)
        if not pthWorld.is_relative_to(self.objServer.root):
            self.frmWindow.say("Choose a folder inside of this one.", "warn")
            return
        self.objServer.objOwn.strWorld = pthWorld.relative_to(self.objServer.root).as_posix()
        self.objBridge.save_soon()

    def _items(self, lstItems: list[str]) -> None:
        """Takes the numbers out of whatever was pasted, such as a whole address."""
        lstNumbers = [strOne.rpartition("id=")[2].partition("&")[0].strip() for strOne in lstItems]
        self.objServer.objOwn.lstItems = list(dict.fromkeys(strOne for strOne in lstNumbers if strOne.isdecimal()))[:200]
        self.objBridge.save_soon()

    def _sign_in(self) -> None:
        """Opens Steam's own tool, where the password is typed. This app never sees it."""
        strAccount = self.txtAccount.text().strip()
        if not strAccount:
            self.frmWindow.say("Type the name of the account first.", "warn")
            return
        self.objBridge.attempt(lambda: self.objServer.objEngine.sign_in_to_steam(strAccount))


def show(frmWindow: Window, objServer: GameServer, intTab: int = 0) -> None:
    """Opens the window for a server."""
    GameWindow(frmWindow, objServer, intTab).exec()
